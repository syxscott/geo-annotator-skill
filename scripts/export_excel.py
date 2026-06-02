"""
export_excel.py - 将进度结果导出为Excel（支持增量更新）

格式: 一类两列 - 一个类别一个Sheet
- 列1: 图片名（去掉扩展名），按标号自然排序
- 列2: 标注内容
- 列3: 失败原因 / 建议新类别

行为:
- 自动查找已有的 Excel 文件
- 如果找到 -> 增量更新（不覆盖已有标注）
- 如果没找到 -> 创建新文件
- --new 强制创建新文件
"""
import json
import re
import sys
import argparse
import shutil
from pathlib import Path
from datetime import datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side


# 样式定义
HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
SUCCESS_FILL = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
FAILED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
FAILED_FONT = Font(color="9C0006", bold=True)
UNPROCESSED_FILL = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
UNPROCESSED_FONT = Font(color="808080", italic=True)
BORDER = Border(
    left=Side(style="thin", color="B0B0B0"),
    right=Side(style="thin", color="B0B0B0"),
    top=Side(style="thin", color="B0B0B0"),
    bottom=Side(style="thin", color="B0B0B0")
)
WRAP_ALIGN = Alignment(wrap_text=True, vertical="top", horizontal="left")


def load_progress(input_dir):
    p = Path(input_dir) / ".geo-progress.json"
    if not p.exists():
        raise FileNotFoundError(f"进度文件不存在: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def get_image_name_without_ext(image_path):
    return Path(image_path).stem


def natural_sort_key(name):
    parts = re.split(r"(\d+)", name)
    return tuple(int(p) if p.isdigit() else p.lower() for p in parts)


def safe_sheet_name(name):
    forbidden = ":" + chr(92) + "/?*[]"
    for ch in forbidden:
        name = name.replace(ch, "_")
    return name[:31]


def find_existing_excel(input_path, student_id):
    pattern = f"地质图像标注_{student_id}_*.xlsx"
    candidates = list(input_path.glob(pattern))
    # 排除 .bak 备份文件 (它们以 .bakHHMMSS 结尾)
    candidates = [c for c in candidates if ".bak" not in c.stem]
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _set_cell_basic(cell, value):
    cell.value = value
    cell.alignment = WRAP_ALIGN
    cell.border = BORDER


def _clear_style(cell):
    cell.fill = PatternFill(fill_type=None)
    cell.font = Font()


def _find_existing_row(ws, img_name):
    for r in range(2, ws.max_row + 1):
        if ws.cell(row=r, column=1).value == img_name:
            return r
    return None


def _get_next_empty_row(ws):
    return ws.max_row + 1 if ws.max_row >= 1 else 2


def create_new_workbook(discover):
    """创建新工作簿 - 严格2列 (图片名 | 标注内容)
    按专业规范: 一类两列, 一行一张图
    """
    wb = Workbook()
    wb.remove(wb.active)
    for cat in discover["categories"]:
        sheet_name = safe_sheet_name(cat["folder_name"])
        ws = wb.create_sheet(title=sheet_name)
        ws.column_dimensions["A"].width = 30
        ws.column_dimensions["B"].width = 90
        # 严格2列
        headers = ["图片名称", "标注内容"]
        for col_idx, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=h)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = BORDER
        ws.freeze_panes = "A2"
    return wb


def update_sheet(ws, cat, progress, input_path, failure_summary):
    """更新Sheet - 严格2列
    失败/不匹配信息合并到标注末尾 (用括号备注)
    """
    sorted_paths = sorted(cat["image_paths"], key=lambda p: natural_sort_key(Path(p).name))
    from progress import _normalize_key

    for img_path in sorted_paths:
        img_name = get_image_name_without_ext(img_path)
        key = _normalize_key(str(input_path), img_path)
        result = progress.get("results", {}).get(key)

        existing_row = _find_existing_row(ws, img_name)
        row_idx = existing_row if existing_row else _get_next_empty_row(ws)

        # 写A列: 图片名
        _set_cell_basic(ws.cell(row=row_idx, column=1), img_name)

        # 写B列: 标注内容 (严格2列, 备注合并到文本末尾)
        cell_b = ws.cell(row=row_idx, column=2)
        _clear_style(cell_b)

        if result is None:
            cell_b.value = "[未处理]"
            cell_b.fill = UNPROCESSED_FILL
            cell_b.font = UNPROCESSED_FONT
        elif result["status"] == "failed":
            # 失败: 内容留空 + 高亮 (备注不再单独成列, 合并到文本)
            cell_b.value = ""
            cell_b.fill = FAILED_FILL
            failure_summary.append({
                "category": cat["folder_name"],
                "image": img_name,
                "reason": result.get("failure_reason", "未知原因")
            })
        else:
            # 成功: 标注内容; 如有建议新类别, 合并到末尾
            ann = result["annotation"]
            # 检查failure_reason是否含"建议新类别"信息
            reason = result.get("failure_reason", "")
            if reason and ("建议" in reason or "建议新类别" in reason):
                # 提取建议类别 - 优先匹配"建议类别:"后的内容
                import re
                suggested = None
                # 模式1: "建议类别: XXX"
                m = re.search(r"建议类别[::]\s*([^;,。；]+)", reason)
                if m:
                    suggested = m.group(1).strip()
                else:
                    # 模式2: "建议新类别: XXX"
                    m = re.search(r"建议新类别[::]\s*([^;,。；]+)", reason)
                    if m:
                        suggested = m.group(1).strip()
                if suggested:
                    ann = f"{ann}（原类别: {cat['folder_name']}, 建议: {suggested}）"
            cell_b.value = ann
            cell_b.fill = SUCCESS_FILL

        _set_cell_basic(cell_b, cell_b.value)


def export(input_dir, output_path=None, force_new=False):
    input_path = Path(input_dir).resolve()
    progress = load_progress(str(input_path))
    discover_file = input_path / ".geo-discover.json"
    
    if not discover_file.exists():
        raise FileNotFoundError(f"未找到发现文件 {discover_file}, 请先运行 discover.py")
    discover = json.loads(discover_file.read_text(encoding="utf-8"))
    
    student_id = progress.get("student_id", input_path.name)
    
    if output_path is None:
        existing = None if force_new else find_existing_excel(input_path, student_id)
        if existing and not force_new:
            output_path = existing
            print(f"[INFO] 发现已有Excel, 增量更新: {output_path.name}")
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = input_path / f"地质图像标注_{student_id}_{timestamp}.xlsx"
            print(f"[INFO] 创建新Excel: {output_path.name}")
    
    output_path = Path(output_path)
    failure_summary = []

    # 检查文件是否被锁定 (如Excel正在打开)
    if output_path.exists() and not force_new:
        try:
            # 尝试以追加模式打开测试是否被锁
            with open(output_path, "ab") as f:
                pass
        except PermissionError:
            # 文件被锁 - 创建带时间戳的新文件, 不要覆盖
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            new_name = output_path.stem + f".locked{timestamp}.xlsx"
            output_path = output_path.with_name(new_name)
            print(f"[WARN] 原文件被占用(可能Excel正在打开), 保存到: {output_path.name}")

    if output_path.exists() and not force_new:
        wb = load_workbook(output_path)
        for cat in discover["categories"]:
            sheet_name = safe_sheet_name(cat["folder_name"])
            if sheet_name not in wb.sheetnames:
                ws = wb.create_sheet(title=sheet_name)
                ws.column_dimensions["A"].width = 30
                ws.column_dimensions["B"].width = 90
                headers = ["图片名称", "标注内容"]
                for col_idx, h in enumerate(headers, 1):
                    cell = ws.cell(row=1, column=col_idx, value=h)
                    cell.fill = HEADER_FILL
                    cell.font = HEADER_FONT
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = BORDER
                ws.freeze_panes = "A2"
                print(f"[INFO] 新增Sheet: {sheet_name}")
    else:
        wb = create_new_workbook(discover)
    
    for cat in discover["categories"]:
        sheet_name = safe_sheet_name(cat["folder_name"])
        ws = wb[sheet_name]
        update_sheet(ws, cat, progress, input_path, failure_summary)
    
    if output_path.exists() and not force_new:
        try:
            # 保留最近3个 .bak 备份
            bak_pattern = output_path.stem + ".bak*.xlsx"
            old_baks = sorted(output_path.parent.glob(bak_pattern),
                              key=lambda p: p.stat().st_mtime, reverse=True)
            for old_bak in old_baks[2:]:
                try:
                    old_bak.unlink()
                except Exception:
                    pass
            # 创建新备份
            backup = output_path.with_name(
                output_path.stem + f".bak{datetime.now().strftime('%H%M%S')}.xlsx"
            )
            shutil.copy2(output_path, backup)
            print(f"[INFO] 已备份: {backup.name}")
        except Exception as e:
            print(f"[WARN] 备份失败: {e}")

    wb.save(output_path)
    
    total_processed = sum(1 for r in progress.get("results", {}).values() if r["status"] == "success")
    total_failed = sum(1 for r in progress.get("results", {}).values() if r["status"] == "failed")
    total_images = sum(len(c["image_paths"]) for c in discover["categories"])
    total_unprocessed = total_images - total_processed - total_failed
    
    print()
    print(f"[OK] Excel已保存: {output_path}")
    print(f"   类别(Sheet)数: {len(discover['categories'])}")
    print(f"   总图片: {total_images}")
    print(f"   已标注: {total_processed}  |  失败: {total_failed}  |  未处理: {total_unprocessed}")
    if failure_summary:
        print()
        print(f"[WARN] 失败的图片 ({len(failure_summary)} 张):")
        for f in failure_summary:
            print(f"   - [{f['category']}] {f['image']}: {f['reason']}")
    
    return str(output_path)


def main():
    parser = argparse.ArgumentParser(description="导出Excel (支持增量更新)")
    parser.add_argument("input_dir", help="输入目录路径")
    parser.add_argument("--output", "-o", help="指定输出Excel路径 (可选)")
    parser.add_argument("--new", action="store_true", help="强制创建新Excel, 忽略已有文件")
    args = parser.parse_args()
    
    try:
        export(args.input_dir, args.output, force_new=args.new)
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
