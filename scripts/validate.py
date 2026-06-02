"""
validate.py - 标注结果规则校验

执行 Layer 1 规则校验（脚本可自动化部分）：
- 长度检查 (100 ≤ 字数 ≤ 400)
- 类别要素覆盖检查
- 专业术语使用检查
- 基础结构检查（观测场景、特征描述等）

不进行Layer 2/3（这些需要AI视觉判断）。
"""
import json
import re
import argparse
from pathlib import Path

# 通用关键词词典
# 注意: 颜色/特征关键词使用复合词, 避免"白"匹配"白跑"等假阳性
SCENE_KEYWORDS = ["露头", "标本", "薄片", "剖面", "手标本", "图像", "画面", "图中", "镜头"]
COLOR_KEYWORDS = ["白色", "灰色", "黑色", "红色", "黄色", "褐色", "棕色", "绿色", "蓝色", "紫色",
                  "粉色", "橙色", "青色", "银色", "锡白", "暗色", "浅色", "深色", "亮色",
                  "土黄", "黄褐", "灰绿", "灰白", "红褐", "黑褐", "黄绿", "蓝灰",
                  "色调", "色泽", "色", "颜色", "新鲜面", "风化面"]
STRUCTURE_KEYWORDS = ["结构", "构造", "颗粒", "粒度", "粒径", "晶体", "晶形", "结晶",
                       "集合体", "致密", "块状", "层状", "条带", "斑状", "玻璃质", "粒状",
                       "纤维", "放射状", "胶结", "基质", "碎屑", "分选", "磨圆"]
# 注意: 故意不包含"构造"以避免与STRUCTURE_KEYWORDS双计
GENESIS_KEYWORDS = ["成因", "形成", "产生", "来源", "演化", "沉积", "风化", "变质",
                     "岩浆", "热液", "侵入", "喷出", "侵蚀", "搬运", "堆积"]


def check_length(text: str) -> dict:
    """检查字数（不含空白）"""
    clean_len = len(re.sub(r'\s+', '', text))
    return {
        "check": "length",
        "passed": 100 <= clean_len <= 400,
        "detail": f"字数: {clean_len} (要求100-400)",
        "actual": clean_len
    }


def check_required_keyword(text: str, keywords: list, check_name: str) -> dict:
    """检查必含关键词"""
    found = [k for k in keywords if k in text]
    return {
        "check": check_name,
        "passed": len(found) > 0,
        "detail": f"命中: {found if found else '无'}",
        "found": found
    }


def load_category_points(category_name: str) -> list:
    """加载类别的标注要点（优先从映射表）"""
    skill_root = Path(__file__).parent.parent
    mapping = json.loads((skill_root / 'data' / 'category_mapping.json').read_text(encoding='utf-8'))
    categories = json.loads((skill_root / 'data' / 'categories.json').read_text(encoding='utf-8'))

    # 1) 查找映射表
    for key, info in mapping.items():
        if not isinstance(info, dict):
            continue
        if key == category_name:
            return info.get('custom_extras', [])

    # 2) 查找categories.json
    for c in categories:
        if c['name'] == category_name:
            return c.get('points', [])

    # 3) 都没找到，返回通用岩矿石要点
    for c in categories:
        if c['name'] == "岩矿石":
            return c.get('points', [])

    return []


def extract_keywords_from_points(points: list) -> list:
    """从标注要点中提取关键术语（用于校验）"""
    keywords = []
    skip_chars = set(['（', '）', '：', ':', '；', '。', '/', '\\', '、', '，'])
    noise_words = {'包括', '以及', '或者', '和', '与', '或', '等特征', '等构造', '等关键',
                   '地质', '环境', '背景', '条件', '过程', '方式', '情况', '判读', '判别',
                   '记录', '观察', '描述', '说明', '标注', '刻画', '识别', '依据'}

    for p in points:
        # 跳过括号里的解释说明
        clean = re.sub(r'（[^）]*）', '', p)
        # 关键：只取冒号后的内容（避免把"形成背景"当成关键词）
        if '：' in clean:
            clean = clean.split('：', 1)[1]
        elif ':' in clean:
            clean = clean.split(':', 1)[1]
        # 按标点分割
        segments = re.split(r'[，。；、（）/\\]+', clean)
        for seg in segments:
            seg = seg.strip()
            if not seg or len(seg) > 6 or len(seg) < 2:
                continue
            if any(s in seg for s in skip_chars):
                continue
            if seg in noise_words or seg.startswith('等'):
                continue
            keywords.append(seg)

    # 去重保序
    seen = set()
    unique = []
    for k in keywords:
        if k not in seen:
            seen.add(k)
            unique.append(k)
    return unique


def validate_annotation(text: str, category: str) -> dict:
    """对一条标注执行所有规则校验"""
    results = []

    # 长度
    results.append(check_length(text))

    # 基础三要素
    results.append(check_required_keyword(text, SCENE_KEYWORDS, "scene_or_object"))
    results.append(check_required_keyword(text, COLOR_KEYWORDS, "color_description"))
    results.append(check_required_keyword(text, STRUCTURE_KEYWORDS, "structure_description"))
    results.append(check_required_keyword(text, GENESIS_KEYWORDS, "genesis_or_significance"))

    # 类别特定要素（从映射表/categories.json提取）
    points = load_category_points(category)
    if points:
        keywords = extract_keywords_from_points(points)
        # 取前8个关键词作为必含项
        if keywords:
            top_keywords = keywords[:8]
            # 子串匹配：关键词出现在text中即视为命中
            found = [k for k in top_keywords if k in text]
            coverage = len(found) / len(top_keywords) * 100
            results.append({
                "check": f"category_specific({category})",
                "passed": coverage >= 25,  # 至少覆盖25%（子串匹配已放宽）
                "detail": f"覆盖 {len(found)}/{len(top_keywords)} = {coverage:.0f}%",
                "missing": [k for k in top_keywords if k not in text]
            })

    # 汇总
    failed_checks = [r for r in results if not r['passed']]
    overall_passed = len(failed_checks) == 0

    return {
        "overall_passed": overall_passed,
        "checks": results,
        "summary": f"通过 {len(results) - len(failed_checks)}/{len(results)} 项检查"
                + (f"; 失败项: {[r['check'] for r in failed_checks]}" if failed_checks else "")
    }


def main():
    parser = argparse.ArgumentParser(description="校验标注文本")
    parser.add_argument("--text", help="要校验的文本")
    parser.add_argument("--category", required=True, help="类别名")
    parser.add_argument("--file", help="包含标注文本的文件（每行一条）")
    args = parser.parse_args()

    if args.text:
        result = validate_annotation(args.text, args.category)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.file:
        for i, line in enumerate(Path(args.file).read_text(encoding='utf-8').splitlines(), 1):
            if not line.strip():
                continue
            result = validate_annotation(line.strip(), args.category)
            status = "[OK]" if result['overall_passed'] else "[X]"
            print(f"{status} Line {i}: {result['summary']}")
    else:
        parser.error("需要 --text 或 --file 参数")


if __name__ == '__main__':
    main()
