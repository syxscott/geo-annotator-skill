"""
install.py - 一键安装 geo-annotator skill

将skill部署到Claude Code的skills目录:
  Windows: %USERPROFILE%/.claude/skills/geo-annotator/
  Linux/Mac: ~/.claude/skills/geo-annotator/

用法:
  python install.py           # 安装到默认位置
  python install.py --uninstall  # 卸载
"""
import os
import sys
import shutil
import platform
import argparse
from pathlib import Path

SKILL_NAME = "geo-annotator"


def get_skill_target_dir():
    """获取Claude Code skills目录"""
    home = Path.home()
    return home / ".claude" / "skills" / SKILL_NAME


def get_skill_source_dir():
    """获取skill源码目录 (install.py所在目录)"""
    return Path(__file__).parent.resolve()


def install():
    src = get_skill_source_dir()
    dst = get_skill_target_dir()
    
    if dst.exists():
        print(f"[WARN] 目标目录已存在: {dst}")
        resp = input("是否覆盖? [y/N]: ").strip().lower()
        if resp != "y":
            print("取消安装")
            return
        shutil.rmtree(dst)
    
    dst.mkdir(parents=True)
    for item in src.iterdir():
        if item.name == "install.py":
            continue
        if item.name == "__pycache__":
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
    
    print(f"[OK] 已安装到: {dst}")
    print()
    print("使用方式:")
    print("  1. 重启 Claude Code")
    print("  2. 说出: 开始地质图像标注 或 标注 <输入目录>")
    print()
    print("卸载方式:")
    print("  python install.py --uninstall")


def uninstall():
    dst = get_skill_target_dir()
    if not dst.exists():
        print("未安装")
        return
    shutil.rmtree(dst)
    print(f"[OK] 已卸载: {dst}")


def main():
    parser = argparse.ArgumentParser(description="安装/卸载 geo-annotator skill")
    parser.add_argument("--uninstall", action="store_true", help="卸载skill")
    args = parser.parse_args()
    
    if args.uninstall:
        uninstall()
    else:
        install()


if __name__ == "__main__":
    main()
