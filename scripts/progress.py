"""
progress.py - 进度文件管理（断点续传支持）

进度文件 .geo-progress.json 存放在输入目录下。
每完成一张图，更新一条记录；中断后再次运行自动跳过已完成的。
"""
import json
import argparse
import shutil
from pathlib import Path
from datetime import datetime

PROGRESS_FILENAME = ".geo-progress.json"


def get_progress_path(input_dir: str) -> Path:
    return Path(input_dir) / PROGRESS_FILENAME


def _init_progress(input_dir: str) -> dict:
    return {
        "version": "1.0",
        "started_at": datetime.now().isoformat(),
        "last_updated": None,
        "student_id": Path(input_dir).name,
        "results": {}  # key: image_path, value: {annotation, attempts, status, ...}
    }


def load_progress(input_dir: str) -> dict:
    """加载进度文件；不存在则返回初始结构；损坏则备份并重置"""
    p = get_progress_path(input_dir)
    if not p.exists():
        return _init_progress(input_dir)
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        # 文件损坏 - 备份并重置
        backup = p.with_suffix(f'.corrupted.{datetime.now().strftime("%Y%m%d%H%M%S")}.json')
        try:
            shutil.copy2(p, backup)
            print(f"[WARN] 进度文件损坏,已备份到: {backup}")
        except Exception:
            pass
        return _init_progress(input_dir)


def save_progress(input_dir: str, progress: dict):
    """保存进度文件（原子写）"""
    p = get_progress_path(input_dir)
    progress['last_updated'] = datetime.now().isoformat()
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(p)


def _normalize_key(input_dir: str, image_path: str) -> str:
    """将图片路径规范化为相对于 input_dir 的正斜杠路径.
    这样可保证跨平台、跨位置运行都能匹配.
    """
    base = Path(input_dir).resolve()
    p = Path(image_path)
    if not p.is_absolute():
        # 已经是相对路径, 直接转正斜杠
        return image_path.replace(chr(92), '/')
    try:
        rel = p.resolve().relative_to(base)
        return str(rel).replace(chr(92), '/')
    except ValueError:
        # 不在 base 下面, 用绝对路径
        return str(p).replace(chr(92), '/')


def record_result(input_dir: str, image_path: str, annotation: str,
                 attempts: int, status: str, failure_reason: str = None,
                 category: str = None):
    """记录一张图的标注结果 (key 为相对input_dir的路径)"""
    progress = load_progress(input_dir)
    key = _normalize_key(input_dir, image_path)
    progress['results'][key] = {
        "annotation": annotation,
        "attempts": attempts,
        "status": status,  # "success" | "failed"
        "failure_reason": failure_reason,
        "category": category,
        "completed_at": datetime.now().isoformat(),
        "_original_path": image_path  # 保留原路径用于debug
    }
    save_progress(input_dir, progress)


def get_done_from_excel(input_dir: str) -> set:
    """从Excel读取已完成图片名集合 (作为权威源)
    返回: {图片名(无扩展名), ...}
    """
    from export_excel import find_existing_excel
    input_path = Path(input_dir).resolve()
    student_id = input_path.name
    done = set()
    xlsx = find_existing_excel(input_path, student_id)
    if not xlsx:
        return done
    try:
        from openpyxl import load_workbook
        wb = load_workbook(xlsx)
        for sn in wb.sheetnames:
            if sn not in wb.sheetnames:
                continue
            ws = wb[sn]
            for row in ws.iter_rows(min_row=2, max_col=2):
                img_name = row[0].value
                ann = row[1].value
                # 已完成: 有图片名 + 标注非空 + 不是[未处理]
                if img_name and ann and ann != "[未处理]":
                    done.add(img_name)
    except Exception as e:
        print(f"[WARN] 读Excel失败: {e}")
    return done


def get_pending(discover_data: dict, progress: dict, input_dir: str = None,
               use_excel_as_source: bool = True) -> list:
    """获取待处理的图片列表（去重已完成的）
    优先级: Excel (use_excel_as_source=True) > progress.json
    input_dir 用于路径规范化, 如果不提供则假设 discover_data 里的路径已规范化
    """
    pending = []
    completed = set()

    # 1. 优先从Excel读 (权威源)
    if use_excel_as_source and input_dir:
        excel_done = get_done_from_excel(input_dir)
        if excel_done:
            completed = excel_done

    # 2. 合并 progress.json 的结果 (确保没漏)
    for key in progress.get('results', {}).keys():
        # 提取图片名(去除路径前缀)
        img_name = Path(key.replace('/', chr(92))).name
        img_name_no_ext = Path(img_name).stem
        completed.add(img_name_no_ext)

    # 3. 计算 pending
    for cat in discover_data['categories']:
        for img_path in cat['image_paths']:
            img_name = Path(img_path).stem
            if img_name not in completed:
                pending.append({
                    "image_path": img_path,
                    "image_name": img_name,
                    "category_folder": cat['folder_name'],
                    "matched_category": cat['matched_category']
                })
    return pending
    return pending


def get_stats(progress: dict) -> dict:
    """统计进度信息"""
    results = progress.get('results', {})
    total = len(results)
    success = sum(1 for r in results.values() if r['status'] == 'success')
    failed = sum(1 for r in results.values() if r['status'] == 'failed')
    return {
        "total_processed": total,
        "success": success,
        "failed": failed,
        "success_rate": f"{success/total*100:.1f}%" if total else "0%"
    }


def show_status(input_dir: str):
    """显示当前进度状态"""
    progress = load_progress(input_dir)
    stats = get_stats(progress)
    print(f"\n===== 进度状态 =====")
    print(f"任务标识: {progress.get('student_id')}")
    print(f"开始时间: {progress.get('started_at')}")
    print(f"最后更新: {progress.get('last_updated')}")
    print(f"已处理:   {stats['total_processed']} 张")
    print(f"  [OK] 成功: {stats['success']} 张 ({stats['success_rate']})")
    print(f"  [X]  失败: {stats['failed']} 张")
    if stats['failed'] > 0:
        print(f"\n失败的图片:")
        for path, r in progress['results'].items():
            if r['status'] == 'failed':
                print(f"  - {Path(path).name}: {r.get('failure_reason', '未知原因')}")


def main():
    parser = argparse.ArgumentParser(description="查看/管理标注进度")
    parser.add_argument("input_dir", help="输入目录路径")
    parser.add_argument("--reset", action="store_true", help="重置进度（删除所有记录）")
    parser.add_argument("--status", action="store_true", help="显示当前状态")
    args = parser.parse_args()

    if args.reset:
        p = get_progress_path(args.input_dir)
        if p.exists():
            p.unlink()
            print(f"已重置进度: {p}")
        else:
            print("进度文件不存在，无需重置")
        return

    show_status(args.input_dir)


if __name__ == '__main__':
    main()
