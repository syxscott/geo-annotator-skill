"""
rebuild_progress.py - 从Excel重建progress.json

如果 .geo-progress.json 丢失/损坏, 但 Excel 还在, 可以用这个工具恢复.

用法:
  python rebuild_progress.py <input_dir> [--dry-run]

原理:
  1. 读取 .geo-discover.json 获取全部图片
  2. 读取现有Excel获取已完成图片
  3. 重新生成 .geo-progress.json
"""
import sys
import json
import argparse
import shutil
from pathlib import Path
from datetime import datetime
from openpyxl import load_workbook


def rebuild(input_dir, dry_run=False):
    input_path = Path(input_dir).resolve()
    student_id = input_path.name

    # 1. 加载discover
    discover_file = input_path / ".geo-discover.json"
    if not discover_file.exists():
        print(f"[FAIL] 缺少 {discover_file}, 请先运行 discover.py")
        return
    discover = json.loads(discover_file.read_text(encoding="utf-8"))

    # 2. 找Excel
    sys.path.insert(0, str(Path(__file__).parent))
    from export_excel import find_existing_excel
    xlsx = find_existing_excel(input_path, student_id)
    if not xlsx:
        print(f"[FAIL] 找不到Excel, 无法恢复")
        return

    # 3. 扫描Excel
    print(f"[INFO] 扫描Excel: {xlsx.name}")
    wb = load_workbook(xlsx)
    results = {}
    for sn in wb.sheetnames:
        if sn not in wb.sheetnames:
            continue
        ws = wb[sn]
        for row in ws.iter_rows(min_row=2, max_col=2):
            img_name = row[0].value
            ann = row[1].value
            if not img_name or not ann or ann == "[未处理]":
                continue
            # 找对应cat
            cat_folder = None
            for cat in discover["categories"]:
                if any(Path(p).stem == img_name for p in cat["image_paths"]):
                    cat_folder = cat["folder_name"]
                    break
            if not cat_folder:
                continue
            # 构造key (相对路径)
            key = f"{cat_folder}/{img_name}.jpg"
            # 检查是否包含"建议新类别"备注
            note = row[2].value if ws.max_column >= 3 else ""
            failure_reason = None
            if note and ("建议" in str(note) or "建议新类别" in str(note)):
                failure_reason = str(note)
            results[key] = {
                "annotation": ann,
                "attempts": 3,  # 重建的记录, 不知道具体轮数
                "status": "success",
                "failure_reason": failure_reason,
                "category": cat_folder,
                "completed_at": datetime.now().isoformat(),
                "_rebuilt_from": "excel"
            }

    print(f"[INFO] 找到 {len(results)} 条已完成的标注")

    if dry_run:
        print("[DRY-RUN] 不会实际写入")
        for k in list(results.keys())[:3]:
            print(f"  示例: {k}")
        return

    # 4. 备份旧 progress.json (如果存在)
    old_progress = input_path / ".geo-progress.json"
    if old_progress.exists():
        backup = input_path / f".geo-progress.backup.{datetime.now().strftime('%Y%m%d%H%M%S')}.json"
        shutil.copy2(old_progress, backup)
        print(f"[INFO] 旧progress已备份: {backup.name}")

    # 5. 写新 progress.json
    new_progress = {
        "version": "1.0",
        "started_at": datetime.now().isoformat(),
        "last_updated": datetime.now().isoformat(),
        "student_id": student_id,
        "results": results
    }
    progress_file = input_path / ".geo-progress.json"
    progress_file.write_text(json.dumps(new_progress, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 已恢复 {len(results)} 条到 {progress_file.name}")


def main():
    parser = argparse.ArgumentParser(description="从Excel恢复progress.json")
    parser.add_argument("input_dir", help="输入目录路径")
    parser.add_argument("--dry-run", action="store_true", help="只看结果不写入")
    args = parser.parse_args()
    rebuild(args.input_dir, args.dry_run)


if __name__ == "__main__":
    main()
