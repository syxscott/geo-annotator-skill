---
name: geo-annotator
description: 地质图像标注助手 - 自动识别地质/地貌图片并生成符合专业规范的标注内容。支持53个标准类别+自定义新类别，每张图经过生成-打分-修改3轮循环取最高分，输出符合"一类两列"格式的Excel。
---

# 地质图像标注 Skill (geo-annotator)

## 触发方式

用户在 Claude Code 中说以下任一指令时触发（自然语言即可）：
- "开始地质图像标注"
- "标注 <目录名>"  
- "继续标注"（断点续传）
- "查看标注进度"
- "导出标注结果"

> 注意：当前实现不依赖 Claude Code 的 slash command 系统。技能触发完全靠自然语言描述 + 本文件作为操作手册。

## 工作目录结构（自动维护）

```
<输入目录>/                     # 例如: D:\...\57\
├── 冲击岩/                     # 类别子目录
│   ├── Impactite=0031.jpg
│   └── ...
├── ...
├── .geo-discover.json          # ← Step 1 生成: 图像清单+类别映射
├── .geo-progress.json          # ← Step 2 持续更新: 标注结果
└── 地质图像标注_57_<时间戳>.xlsx  # ← Step 3 最后生成: 最终交付物
```

## Skill 执行流程（严格按此顺序）

### Step 0: 解析参数 & 检查环境 & 读取已有Excel

```bash
# 1. 检查输入目录是否存在
# 2. 检查 .geo-discover.json 是否存在
#    如果不存在，执行discover:
python "<skill_root>/scripts/discover.py" "<input_dir>" --output "<input_dir>/.geo-discover.json"
```

读取 `.geo-discover.json` 获取全部待处理图片列表。
读取 `<skill_root>/data/categories.json` 获取全部53类标注要点。
读取 `<skill_root>/data/category_mapping.json` 获取新类别映射。

#### 0.1 读取已有的 Excel 文件（关键！支持断点续做）

```python
import sys
sys.path.insert(0, "<skill_root>/scripts")
from pathlib import Path
from openpyxl import load_workbook
from export_excel import find_existing_excel

input_path = Path("<input_dir>").resolve()
student_id = "<任务标识, 通常是输入目录名>"

# 查找已有Excel
existing_xlsx = find_existing_excel(input_path, student_id)
done_images = set()  # 已完成的图片名(不含扩展名)

if existing_xlsx:
    print(f"[INFO] 发现已有Excel: {existing_xlsx.name}")
    wb = load_workbook(existing_xlsx)
    for sn in wb.sheetnames:
        ws = wb[sn]
        for row in ws.iter_rows(min_row=2):
            img_name = row[0].value  # Col A: 图片名
            ann = row[1].value       # Col B: 标注内容
            # 标记为已完成: 有图片名 AND 标注内容不为空 AND 不是"[未处理]"
            if img_name and ann and ann != "[未处理]":
                done_images.add(img_name)
    print(f"[INFO] 已完成: {len(done_images)} 张")
else:
    print(f"[INFO] 首次运行, 暂无Excel")
```

**重要**：用 Excel 而不是 progress.json 作为"已完成"的事实来源！
原因：
- Excel 是用户最终交付物
- 用户可能直接打开 Excel 看进度
- 进度文件可能被意外删除/损坏
- Excel 包含手动修改的备注（如"建议新类别"）

#### 0.2 计算待处理列表

```python
import json
discover = json.loads((input_path / ".geo-discover.json").read_text(encoding="utf-8"))
pending = []
for cat in discover["categories"]:
    for img_path in cat["image_paths"]:
        from pathlib import Path as P
        img_name = P(img_path).stem
        if img_name not in done_images:
            pending.append({
                "image_path": img_path,
                "image_name": img_name,
                "category_folder": cat["folder_name"],
                "matched_category": cat["matched_category"]
            })
print(f"[INFO] 待处理: {len(pending)} 张")
```

向用户汇报：
```
[会话开始]
任务标识: <目录名>
总图片: 150
已完成: 5 (从Excel读取)
待处理: 145
本次预计处理: <N> 张
```

### Step 1: 加载类别Prompt

对每个待处理图片，根据其 `matched_category` 字段加载prompt：

**情况A**：matched_category 是 categories.json 中已存在的类别（如"边滩"）
→ 直接使用该类别的标注要点作为prompt核心

**情况B**：matched_category 是 category_mapping.json 中的 key（如"冲击岩"、"盐矿"）
→ 加载 `base_category` 在 categories.json 的要点
→ 若有 `combine_with` 字段，加载这些类别的要点并合并
→ 追加 `custom_extras` 作为prompt
→ 例: 盐矿 = 岩矿石要点 + 盐湖要点 + 盐矿补充

**情况C**：matched_category = null（discover未匹配上）
→ 标注这个图片 → 用"岩矿石"通用模板
→ 在prompt中明确说"请根据图片内容判断具体类别"

### Step 2: 单图标注循环（严格串行，一次一张）

**对 Step 0.2 计算出的 `pending` 列表中的每张图片**（已自动跳过 Excel 中已完成的）：

**额外保险机制**：处理每张图前，再用 `done_images` 集合检查一次（防止中途Excel被外部修改）。

#### 2.1 查看图片
- 用 Read 工具读取图像文件
- 仔细观察：颜色、结构、构造、矿物、形态、产状等

#### 2.2 构造Prompt（核心 - 标准示例风格）

**重要**：参考专业标准中4个示例的写作风格：
- **精炼的"短句堆叠"风格**：用"；"或"，"分隔各事实
- **直接进入主题**：开头不啰嗦，标准示例有4种开头（"该照片为"/"该岩石为"/"地质露头中的"/直接描述）
- **专业、客观、无废话**

**Prompt 模板**：

```
你是一位资深的地质学/地貌学专家。请基于以下类别要求为这张图像撰写专业标注。

【类别】{category_zh}
【观测场景】手标本/野外露头/薄片/剖面等（按图片判断）

【该类别的标注要点】（必须覆盖其中至少3-4项）：
{points_list}

【风格参考 - 专业标准示例】(重要!):
- 例1: "地质露头中的断层构造；发育于红褐与深灰相间的碎屑岩地层中；岩石存在清晰的断裂面..."
- 例2: "该照片为（中元古代）叠层石野外露头，整体呈次圆形块状；表面出露多组穹状叠层石纹层..."
- 例3: "该岩石为野外露头的橄榄岩；风化面呈灰绿-浅黄褐色..."
- 例4: "该岩石为沉积成因的烟煤手标本；新鲜面呈亮黑色..."

【输出要求】：
- 字数：100-250字（不要过度堆砌，要精炼）
- 风格：**精炼的短句堆叠**，每句一个独立事实
- 分隔符：主要用"；"和"，"，最后一句用"。"
- **开头：自然选择, 不要套模板**：
  · 看图片判断是露头/手标本/地貌/矿物中的哪类
  · 选最自然的开头方式（标准示例本身就有4种不同开头）
  · **关键: 不要为"避免AI化"而"AI化"**
  · 自然就好, 不必担心首字跟别的图雷同
- 禁止：开头使用"画面呈现的是..."等冗余引导词
- 禁止：添加图片中没有的内容
- 禁止：使用"可能/或许/也许"等臆断词（除非有充分依据）
- 禁止：描述后期添加的内容（文字注释、商标、水印等）
- 必须：覆盖6大原则（基本信息/观测对象/关键特征/成因解释/特征要素/环境特征）

【硬约束 - 必须严格遵守，违反任意一条都需重写】：
1. **字数**：下限 **100 字**（少于 100 字直接判定为不合格），上限 250 字
2. **6 大要素必须齐全**：基本信息 + 观测对象 + 关键特征 + 成因解释 + 特征要素 + 环境特征（缺一不可）
3. **严禁模板化**：同一类别多张图片**不得使用完全相同的首句/尾句模板**
   - 反例：8 张重晶石都用"重晶石（barite，BaSO₄）矿石标本..."开头 + "...的重要工业原料"结尾
   - 正例：根据图片实际特征灵活变换开头：
     · "该手标本呈浅灰-灰白色调，..."（从颜色入手）
     · "晶体呈板状自形晶，集合体以晶簇状产出..."（从形态入手）
     · "整体以致密块状产出，结构均一..."（从结构入手）
     · "主体为浅黄褐色集合体，..."（从产状入手）
4. **手标本类必须显式使用"手标本"关键词**（不能用"标本"省略，避免与"野外露头"混淆）
5. **手标本类的"环境特征" = 标本展示背景**（如"标本置于深色绒布之上"/"放置于白纸衬底"/"陈列于木桌"等）
6. **特征要素描述**：地质锤/硬币/比例尺/编号标签等参照物（如图片中可见）必须显式提及

请直接输出标注内容（不要解释、不要"以下是标注"等引导语）。
```

#### 2.3 生成标注 + 立即打分（3轮修改循环）

**核心流程**：生成→打分→修改→再打分→取最高分（最多3轮）

```python
# Python调用示例
from score import score_annotation

best_annotation = None
best_score = 0
issues_history = []

for round_num in range(1, 4):  # 最多3轮
    if round_num == 1:
        # 第一轮: 直接生成
        annotation = generate_from_prompt(...)
    else:
        # 后续轮: 基于上一轮的issues修改
        feedback = f"上一轮得分{prev_score}/10, 需改进: {'; '.join(prev_issues)}"
        annotation = generate_with_feedback(..., feedback=feedback)
    
    # 规则打分
    score, details, suggestions = score_annotation(annotation, category)
    
    # Claude自评 +1分 (整体质量)
    # 我(Claude)看完图和标注后, 根据专业性/准确性/流畅性给 0/0.5/1
    subjective_score = 0  # 由Claude在思考中给出
    total = score + subjective_score
    
    if total > best_score:
        best_score = total
        best_annotation = annotation
    
    if total >= 9.0:  # 已足够好
        break
    
    prev_score = total
    prev_issues = suggestions
```

**关键决策**：
- 取**分数最高**的版本写入
- 9.0+分提前结束（不浪费资源）
- 3轮都没到9.0也记录最佳版本

#### 2.4 三层校验

**Layer 1 - 规则校验**（脚本执行）：
```bash
python "<skill_root>/scripts/validate.py" --text "<annotation>" --category "<category_zh>"
```

**Layer 2 - 自我审视**（AI执行）：
```
Prompt: "请作为严谨的专家，重新审视以下标注：
{annotation}
对照图片，回答：
1. 描述是否准确？有无臆造？(Y/N + 说明)
2. 是否覆盖{points_list}中至少3项？(Y/N)
3. 文字是否流畅自然？(Y/N)
4. 整体评分(1-10)及改进建议"
```

**Layer 3 - 类别一致性**（AI执行）：
```
Prompt: "请独立判断：这张图（不参考任何文件名）最可能是哪类地质现象？
输出格式：{类别: X, 置信度: 高/中/低}
对比: 文件名类别={file_category}
- 一致 → 通过
- 不一致 → 标记为"建议新类别"（不修改原标注，但记录）
```

#### 2.5 重试逻辑（最多3次）

如果校验失败：
- 记录失败原因
- 把失败原因作为feedback加入下一轮prompt
- 重新生成
- 重新校验

3次都失败 → 留空 + 记录具体失败原因

#### 2.6 记录进度（使用Python API）

**在 Claude Code 中直接调用 Python：**

```python
import sys
sys.path.insert(0, "<skill_root>/scripts")
from progress import record_result
record_result(
    input_dir="<input_dir>",
    image_path="<img_path>",
    annotation="<text>",
    attempts=<N>,
    status="success" | "failed",
    failure_reason="<reason 或 None>",
    category="<cat_zh>"
)
```

> 注意：不要使用 `progress.py record` CLI 命令（不存在），应使用Python API。

#### 2.7 实时汇报用户
每完成一张图，向用户输出（**避免使用emoji以兼容Windows GBK cmd**）：
```
[进度 N/150] 类别: 冲击岩 | 图片: Impactite=0031.jpg
[标注预览] <前80字>...
[校验] 通过 (Layer1 OK / Layer2 OK / Layer3 OK)
[累计] 成功 11 / 失败 1 / 待处理 138
```

用户可随时说"暂停" / "停止" / "继续" / "查看失败列表"。

### Step 3: 每次任务结束必须导出Excel ⚠️ 强制

**无论处理了多少张图（1张也算），每次会话结束前都必须调用 export_excel.py**：

```bash
python "<skill_root>/scripts/export_excel.py" "<input_dir>"
```

**为什么必须每次都导出？**
- Excel 是用户最终交付物
- 用户可能立即检查 / 上交
- 防丢失：progress.json 可能损坏，Excel 是更稳定的存档
- 支持增量更新：每次都更新到同一个文件

**增量更新机制**（重要）：
- 脚本会自动查找已存在的 `地质图像标注_{任务标识}_*.xlsx`
- 如果找到 → **追加/更新行**，不覆盖已有标注
- 如果没找到 → 创建新文件
- 用 `--new` 强制创建新文件（忽略已有）

向用户报告（每次导出后都必须）：
- Excel文件路径
- 成功/失败/未处理统计
- 失败图片列表（需人工处理）
- 剩余待处理数量

## 任务生命周期（汇总）

```
[开始新会话]
    ↓
Step 0: discover (如果还没做)
    ↓
Step 0.1: 读取 Excel → 解析 done_images
    ↓
Step 0.2: 计算 pending = 总图 - done
    ↓
[向用户汇报本次会话概况]
    ↓
Step 2: 处理 pending (跳过已完成的)
    ↓
[每张图: 看图 → 标注 → 校验 → 记录 → 汇报]
    ↓
Step 3: 导出 Excel (强制, 每次会话结束)
    ↓
[向用户汇报: 进度 + 剩余数量 + 下次入口]
```

## 断点续传机制

每次启动skill时：
1. 检查 `.geo-progress.json` 是否存在
2. 读取已完成的图片路径集合
3. 只处理未在完成集合中的图片
4. 用户说"重置进度"时删除该文件

## 质量控制清单

每次生成标注前，自我检查（**硬约束项 = 红线，违反必扣分**）：

**🔴 红线（违反必扣分）**：
- [ ] 字数 **100-250 之间**（少于 100 字直接判不合格）
- [ ] **6 大要素齐全**：基本信息 + 观测对象 + 关键特征 + 成因解释 + 特征要素 + 环境特征（缺一扣 1 分）
- [ ] **手标本类显式使用"手标本"关键词**
- [ ] **手标本类显式描述"环境特征"** = 标本展示背景（深色绒布/白纸/木桌等）
- [ ] **与同类别其他图片的首句/尾句不雷同**（避免 AI 模板化扣分）

**🟡 质量项（影响得分高低）**：
- [ ] 包含至少 1 个颜色描述
- [ ] 包含结构/构造描述
- [ ] 包含成因/地质意义
- [ ] 包含参照物描述（地质锤/硬币/比例尺/编号标签等可见时）
- [ ] 无"图示...模糊不清"（除非确实必要）
- [ ] 无"图中可能存在..."等不确定臆断
- [ ] 专业术语使用正确

## 失败兜底

3次重试后仍失败 → **Excel中内容列留空** + 浅红高亮 + 备注列写明失败原因。
最终在汇报中给用户清晰的失败列表（Excel第3列 + 终端汇总）。

## 关键注意事项

1. **绝对不要臆造**：图片中看不到的内容绝不写
2. **术语规范**：使用xlsx中出现的标准术语
3. **场景适配**：手标本 vs 露头 vs 薄片用不同描述
4. **比例尺识别**：看到地质锤、硬币、笔等要主动提及
5. **矿物鉴定**：岩石/矿石类重点描述矿物特征（颜色、条痕、晶体、解理等）


## ⚠️ 数据安全警告

### 绝对不要手动删除这些文件！

| 文件 | 作用 | 误删后果 |
|------|------|----------|
| `地质图像标注_*.xlsx` | **最终交付物** | 全部标注丢失 |
| `.geo-progress.json` | 进度缓存 | 重新处理会覆盖Excel |
| `地质图像标注_*.bak*.xlsx` | 自动备份(保留最近3个) | 失去恢复机会 |

### 误删了怎么办？

1. **只删了 progress.json, Excel 在**:
   ```bash
   python rebuild_progress.py <input_dir>  # 从Excel恢复
   ```
   现在 `get_pending` 也会自动从Excel读, 不会重处理

2. **只删了 Excel, progress.json 在**:
   ```bash
   python export_excel.py <input_dir>  # 从progress.json重建
   ```

3. **两个都删了**: ❌ 数据真的没了, 无解

### 建议: 日常保护

- 把整个输入目录加入云同步(OneDrive/坚果云等) → 自动备份
- 或者用Git管理: `git init` + `.gitignore` (排除Excel临时文件)
- 重要节点手动复制文件夹到U盘

## 故障排查指南

| 症状 | 原因 | 解决 |
|------|------|------|
| Excel只显示5条, 之前标注都没了 | 上次`rm`删了旧Excel | 检查 `.bak*.xlsx` 备份 |
| `get_pending`返回全部150张 | progress.json损坏 | `python rebuild_progress.py` |
| 导出时报"Permission denied" | Excel被打开 | 关闭Excel后重试 |
| 找不到Excel | 在错误目录运行 | 在输入目录下运行 |
