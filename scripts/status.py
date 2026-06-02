"""
status.py - 查看当前任务进度 (从Excel读取)

用法:
  python status.py <input_dir>

从Excel读取已完成状态, 统计进度.
比 progress.py --status 更准确(以Excel为权威源).
"""
import sys
import json
import argparse
from pathlib import Path
from openpyxl import load_workbook



def get_status(input_dir):
    input_path = Path(input_dir).resolve()
    student_id = input_path.name
    
    # 加载discover获取总图数
    discover_file = input_path / ".geo-discover.json"
    if not discover_file.exists():
        print(f"错误: 未找到 {discover_file}, 请先运行 discover.py")
        return
    discover = json.loads(discover_file.read_text(encoding="utf-8"))
    
    # 查找Excel
    from export_excel import find_existing_excel
    xlsx = find_existing_excel(input_path, student_id)
    
    # 统计
    total = sum(len(c["image_paths"]) for c in discover["categories"])
    done = 0
    failed = 0
    per_category = {}
    
    if xlsx:
        wb = load_workbook(xlsx)
        for cat in discover["categories"]:
            sheet_name = cat["folder_name"][:31]
            cat_done = 0
            cat_failed = 0
            cat_total = len(cat["image_paths"])
            if sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                for row in ws.iter_rows(min_row=2):
                    ann = row[1].value
                    img_name = row[0].value
                    if img_name and ann:
                        if ann == "[未处理]":
                            pass
                        elif ann == "" or ann is None:
                            cat_failed += 1
                        else:
                            cat_done += 1
            per_category[cat["folder_name"]] = (cat_done, cat_failed, cat_total)
            done += cat_done
            failed += cat_failed
    else:
        for cat in discover["categories"]:
            per_category[cat["folder_name"]] = (0, 0, len(cat["image_paths"]))
    
    pending = total - done - failed
    
    print()
    print("=" * 60)
    print(f"任务状态 (来自Excel)")
    print("=" * 60)
    print(f"任务标识: {student_id}")
    print(f"Excel文件: {xlsx.name if xlsx else '(未生成)'}")
    print()
    print(f"总图片: {total}")
    print(f"  [OK] 已完成: {done} ({done/total*100:.1f}%)" if total else "")
    print(f"  [X]  失败:   {failed}")
    print(f"  [..] 待处理: {pending}")
    print()
    print("=" * 60)
    print("按类别:")
    print("=" * 60)
    for cat_name, (d, f, t) in per_category.items():
        bar_ok = "[OK] " * d
        bar_x = "[X]  " * f
        bar_todo = "[..] " * (t - d - f)
        print(f"  {cat_name:8s}: {bar_ok}{bar_x}{bar_todo} ({d}/{t})")



def main():
    parser = argparse.ArgumentParser(description="查看任务进度 (从Excel读取)")
    parser.add_argument("input_dir", help="输入目录路径")
    args = parser.parse_args()
    get_status(args.input_dir)


if __name__ == "__main__":
    main()
