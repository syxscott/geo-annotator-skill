# 地质图像标注 Skill (geo-annotator)

一个 Claude Code Skill，用于辅助地质/地貌图像的专业化标注工作。适用于地质数据集整理、科研图片归档、教学样本库建设、地质填图成果整理等场景。

## 功能

- 扫描输入文件夹，发现图片和识别类别
- 调用 Claude 多模态能力生成专业标注
- 三层校验（规则+自我审视+类别一致性）
- 失败自动重试（最多3次）
- 断点续传
- 一键导出符合要求的 Excel

## 目录结构

```
geo-annotator-skill/
├── SKILL.md                       # Claude 操作手册（核心）
├── README.md                      # 本文件
├── data/
│   ├── categories.json            # 53 类标注要点（从 xlsx 解析）
│   ├── category_mapping.json      # 新类别→已有类别映射
│   └── ...
└── scripts/
    ├── discover.py                # 图像发现
    ├── progress.py                # 进度管理
    ├── validate.py                # 规则校验
    └── export_excel.py            # Excel 导出
```

## 安装

```bash
# 1. 安装依赖
pip install openpyxl

# 2. 把整个文件夹放到 Claude Code skills 目录
#    Windows: %USERPROFILE%\.claude\skills\geo-annotator\
#    或直接放在工作目录里
```

## 使用方法

### 命令行方式（脚本单独使用）

```bash
# 发现图片
python scripts/discover.py "D:/data/我的地质数据集" --output "D:/data/我的地质数据集/.geo-discover.json"

# 查看进度
python scripts/progress.py "D:/data/我的地质数据集" --status

# 校验单条标注
python scripts/validate.py --text "..." --category "冲击岩"

# 重置进度
python scripts/progress.py "D:/data/我的地质数据集" --reset

# 导出 Excel
python scripts/export_excel.py "D:/data/我的地质数据集"
```

### Claude Code 方式（推荐）

在 Claude Code 中说：
- "开始标注 <目录名>"
- "继续地质图像标注"
- "查看标注进度"
- "导出标注结果"

Claude 会按照 SKILL.md 自动执行整个流程。

## Excel 输出格式

按专业规范输出：**一类两列**。

```
地质图像标注_<目录名>_20260601_203000.xlsx
├── Sheet: 冲击岩
│   ├── 图片名 | 标注内容 | 建议新类别/失败原因
│   ├── Impactite=0031 | <标注> |
│   └── ...
├── Sheet: 盐矿
└── ...
```

- ✅ 成功：浅绿背景
- ❌ 失败：浅红背景 + 失败原因（内容列留空）
- ⏸️ 未处理：标"[未处理]"

## 进度文件

每次标注结果实时写入 `<输入目录>/.geo-progress.json`。

支持断点续传：再次运行会自动跳过已完成的图片。

## 新类别支持

A+B 方案：
- 优先匹配 `category_mapping.json` 已有映射
- 没匹配则用 `categories.json` 中完全相同的类
- 都没有则用"岩矿石"通用模板
- AI 自行判断具体类型

## 常见问题

**Q: 标注太短/太长？**
A: Skill 内已强制 100-250 字，超出会被脚本和自我审视拦截。

**Q: 失败太多？**
A: 用 `progress.py --status` 查看原因，必要时 `progress.py --reset` 重置。

**Q: 如何分享给团队成员？**
A: 把 `geo-annotator-skill` 整个文件夹发给团队成员，他们放到自己的 Claude Code skills 目录即可。

