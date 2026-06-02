"""
score.py - 标注打分脚本 (10分制)

用法:
  python score.py --text "..." --category "..."

评分维度:
  - 字数 (1分)
  - 6大原则覆盖 (6分, 各1分)
  - AI化检测 (1分)
  - 臆断检测 (1分)
  - 整体质量 (1分, 由Claude判断)

返回: (score, details, suggestions)
"""
import json
import re
import argparse
from pathlib import Path



# 6大原则关键词
PRINCIPLES = {
    "1.基本信息(场景)": ["手标本", "露头", "薄片", "剖面", "画面", "图中", "标本", "晶簇", "景观"],
    "2.观测对象(实体)": ["岩石", "矿石", "矿物", "沉积", "地貌", "晶体", "玻璃", "陨石", "构造", "层", "矿"],
    "3.关键特征": ["颜色", "色调", "结构", "构造", "颗粒", "晶体", "集合体", "形态", "块状",
                  "玻璃质", "粒状", "基质", "条带", "纹层", "韵律", "光泽"],
    "4.成因解释": ["成因", "形成", "来源", "演化", "沉积", "风化", "变质", "热液", "岩浆",
                  "蒸发", "撞击", "喷出", "侵入", "蚀变", "成煤", "成岩"],
    "5.特征要素(比例尺)": ["比例尺", "硬币", "刻度", "地质锤", "标尺", "刻度尺", "Ruler"],
    "6.环境特征": ["背景", "环境", "伴生", "周围", "气候", "干旱", "蒸发", "地理位置"]
}

# 常见开头模板
COMMON_OPENINGS = [
    "该照片为", "该岩石为", "该手标本", "该露头",
    "图中", "画面呈现", "画面展示", "画面显示",
    "此为", "该矿物", "该标本", "该样本"
]

# 臆断词
HEDGE_WORDS = ["可能", "或许", "也许", "大概", "估计", "推测", "猜测"]


def clean_text(text):
    """去除空白, 用于字数统计"""
    return re.sub(r"\s+", "", text)


def score_annotation(text, category, ai_opening_check=True):
    """
    打分: 返回 (score, details_list, suggestions_list)
    score: 0-10
    details: 各项详细
    suggestions: 改进建议
    """
    score = 0
    details = []
    suggestions = []
    
    if not text:
        return 0, ["[X] 文本为空"], ["请先生成标注内容"]
    
    # ===== 1. 字数 (1分) =====
    clean_len = len(clean_text(text))
    if 100 <= clean_len <= 250:
        score += 1
        details.append(f"[OK] 字数 {clean_len}字 (100-250范围)")
    elif 80 <= clean_len < 100:
        score += 0.5
        details.append(f"[WARN] 字数 {clean_len}字 (80-99, 略短)")
        suggestions.append(f"建议补充到100字以上")
    elif clean_len > 250 and clean_len <= 350:
        score += 0.5
        details.append(f"[WARN] 字数 {clean_len}字 (251-350, 略长)")
        suggestions.append(f"建议精简到250字内")
    else:
        details.append(f"[X] 字数 {clean_len}字 ({"<80" if clean_len < 80 else ">350"})")
        suggestions.append(f"字数需调整到100-250范围")
    
    # ===== 2-7. 6大原则 (6分) =====
    for pname, words in PRINCIPLES.items():
        hits = [w for w in words if w in text]
        if hits:
            score += 1
            details.append(f"[OK] {pname}: 命中 {hits[:3]}")
        else:
            details.append(f"[X] {pname}: 未提及")
            suggestions.append(f"补充{pname}相关描述 (如: {words[0]})")
    
    # ===== 8. AI化检测 (1分) =====
    # 注: "AI化"主要指: 1) 冗长无意义的引导词 ("画面呈现的是"等非专业表达)
    #                    2) 整篇都是叙述性段落而非精炼的短句堆叠
    # 标准示例使用"该照片为"/"该岩石为"是OK的, 不应被扣分
    if ai_opening_check:
        # 检查开头是否包含"啰嗦"引导词 (标准示例中不存在的)
        verbose_openings = [
            "画面呈现的是", "画面展示的是", "画面中显示的是",
            "图中展示的是", "图中显示的是",
            "这是", "这是", "这张", "这个"
        ]
        is_verbose = any(text.startswith(o) for o in verbose_openings)
        if is_verbose:
            details.append(f"[X] 开头冗长, 类似AI叙述风格")
            suggestions.append(f"改用标准示例风格: '该照片为'/'该岩石为'/'该手标本'/'地质露头中的'等简洁开头")
        else:
            details.append(f"[OK] 开头简洁, 符合标准示例风格")
            score += 1
    else:
        score += 1
    
    # ===== 9. 臆断检测 (1分) =====
    hedges_found = [w for w in HEDGE_WORDS if w in text]
    if not hedges_found:
        score += 1
        details.append(f"[OK] 无臆断用词")
    else:
        # 1个臆断词扣0.5, 多个扣到0
        if len(hedges_found) == 1:
            score += 0.5
            details.append(f"[WARN] 含1个臆断词: {hedges_found}")
            suggestions.append(f"尽量去除'{hedges_found[0]}'等模糊用语, 改为肯定描述")
        else:
            details.append(f"[X] 含{len(hedges_found)}个臆断词: {hedges_found}")
            suggestions.append(f"去除所有{','.join(hedges_found)}等臆断词")
    
    # ===== 10. 整体质量分 (1分) - 由Claude主观判断, 这里不评 =====
    # 默认不加分, 由Claude根据具体内容判断是否加1分
    
    return round(score, 1), details, suggestions


def main():
    parser = argparse.ArgumentParser(description="标注打分")
    parser.add_argument("--text", required=True, help="标注文本")
    parser.add_argument("--category", required=True, help="类别名")
    args = parser.parse_args()
    
    score, details, suggestions = score_annotation(args.text, args.category)

    print()
    print("========== 评分结果 ==========")
    print(f"总分: {score}/10")
    print()
    print("各项详情:")
    for d in details:
        print(f"  {d}")
    if suggestions:
        print()
        print("改进建议:")
        for s in suggestions:
            print(f"  - {s}")
    else:
        print()
        print("[OK] 无需改进")
    print()
    print("========== END ==========")


if __name__ == "__main__":
    main()
