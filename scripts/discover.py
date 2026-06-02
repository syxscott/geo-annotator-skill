"""
discover.py - 扫描输入目录，发现图像和识别类别

用法:
  python discover.py <input_directory> [--output <json_path>]

输出JSON:
  {
    "input_dir": "...",
    "categories": [
      {
        "folder_name": "冲击岩",
        "matched_category": "冲击岩",
        "image_files": ["Impactite=0031.jpg", ...],
        "image_paths": ["full/path/to/img1.jpg", ...]
      },
      ...
    ]
  }
"""
import sys
import json
import argparse
from pathlib import Path

SUPPORTED_EXT = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff'}


def find_images_in_dir(directory: Path) -> list:
    """在指定目录中查找所有图像文件，按文件名排序"""
    images = []
    if not directory.exists() or not directory.is_dir():
        return images
    for f in sorted(directory.iterdir()):
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXT:
            images.append(f)
    return images


def discover(input_dir: str) -> dict:
    """发现输入目录下的所有图像，按子目录分组"""
    input_path = Path(input_dir).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"输入目录不存在: {input_path}")
    if not input_path.is_dir():
        raise NotADirectoryError(f"不是目录: {input_path}")

    # 加载类别映射以辅助识别
    mapping_file = Path(__file__).parent.parent / 'data' / 'category_mapping.json'
    mapping = json.loads(mapping_file.read_text(encoding='utf-8'))

    # 收集所有applies_to的名字，作为匹配字典
    name_to_category = {}
    for key, info in mapping.items():
        if not isinstance(info, dict):
            continue
        for name in info.get('applies_to', []):
            name_to_category[name.lower()] = key
        # 基础类别名也作为自身匹配
        if 'base_category' in info:
            name_to_category[info['base_category'].lower()] = key

    categories = []
    subdirs = sorted([d for d in input_path.iterdir() if d.is_dir()])

    if not subdirs:
        # 输入目录直接放图片（无子目录）
        images = find_images_in_dir(input_path)
        if images:
            categories.append({
                "folder_name": input_path.name,
                "folder_path": str(input_path),
                "matched_category": None,
                "image_files": [f.name for f in images],
                "image_paths": [str(f) for f in images]
            })
    else:
        for subdir in subdirs:
            images = find_images_in_dir(subdir)
            if not images:
                continue
            # 尝试匹配类别
            folder_name_clean = subdir.name.strip()
            matched = None
            # 1) 精确匹配映射表
            for key, info in mapping.items():
                if not isinstance(info, dict):
                    continue
                if folder_name_clean in info.get('applies_to', []):
                    matched = key
                    break
            # 2) 直接用文件夹名作为类别
            if not matched:
                cats_list = json.loads((Path(__file__).parent.parent / 'data' / 'categories.json').read_text(encoding='utf-8'))
                if folder_name_clean in [c['name'] for c in cats_list]:
                    matched = folder_name_clean
            # 3) 还是没匹配上，标记为None（需要fallback）
            categories.append({
                "folder_name": folder_name_clean,
                "folder_path": str(subdir),
                "matched_category": matched,
                "image_files": [f.name for f in images],
                "image_paths": [str(f) for f in images]
            })

    return {
        "input_dir": str(input_path),
        "student_id": input_path.name,  # 文件夹名作为任务标识
        "total_categories": len(categories),
        "total_images": sum(len(c['image_files']) for c in categories),
        "categories": categories
    }


def main():
    parser = argparse.ArgumentParser(description="发现输入目录中的图像和类别")
    parser.add_argument("input_dir", help="输入目录路径")
    parser.add_argument("--output", "-o", help="输出JSON文件路径（可选）")
    args = parser.parse_args()

    try:
        result = discover(args.input_dir)
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    output_str = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(output_str, encoding='utf-8')
        print(f"结果已保存到: {args.output}")
    else:
        print(output_str)

    print(f"\n摘要: {result['total_categories']} 个类别，共 {result['total_images']} 张图片", file=sys.stderr)
    for c in result['categories']:
        match_info = f"-> 匹配类别: {c['matched_category']}" if c['matched_category'] else "-> [WARN] 未匹配, 将使用fallback"
        print(f"  {c['folder_name']}: {len(c['image_files'])} 张 {match_info}", file=sys.stderr)


if __name__ == '__main__':
    main()
