"""终端版文件勾选：PySide6 不可用时的降级方案。

不依赖任何 GUI，用纯文本交互：
- 列出文件（分页）
- 支持 序号表达式 0,3,5-8 / all / none / filter 关键词
- 支持按类型批量选
这样即使图形库装不上，程序依然可用，也为无桌面环境（ssh）留了路。
"""

from __future__ import annotations

import re
import sys
from typing import Sequence

from .models import FileTree, RemoteFile, human_size


def _parse_indexes(spec: str, count: int) -> set[int]:
    """解析 0,3,5-8 表达式。"""
    picked: set[int] = set()
    for chunk in spec.replace("，", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if re.fullmatch(r"\d+-\d+", chunk):
            left, right = chunk.split("-")
            start, end = int(left), int(right)
            if start > end:
                start, end = end, start
            picked.update(range(start, end + 1))
        elif chunk.isdigit():
            picked.add(int(chunk))
    return {i for i in picked if 0 <= i < count}


def interactive_pick(
    tree: FileTree,
    *,
    page_size: int = 40,
    input_func=input,
    print_func=print,
) -> list[RemoteFile]:
    """交互式勾选。返回选中的文件；空列表表示取消。"""
    files = tree.files
    total = len(files)
    if total == 0:
        print_func("分享里没有文件")
        return []

    ext_counts: dict[str, int] = {}
    for item in files:
        ext = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else "?"
        ext_counts[ext] = ext_counts.get(ext, 0) + 1

    print_func("")
    print_func(f"分享：{tree.info.title or '(无标题)'}")
    print_func(f"共 {total} 个文件，合计 {human_size(tree.total_size)}")
    top_ext = ", ".join(f".{e}×{c}" for e, c in sorted(ext_counts.items(), key=lambda p: -p[1])[:8])
    print_func(f"类型：{top_ext}")
    print_func("")
    print_func("可用命令：")
    print_func("  0,3,5-8   选择这些序号")
    print_func("  all       全选        none  清空")
    print_func("  .mkv      按扩展名选   /关键词  按文件名过滤显示")
    print_func("  ls [页码] 翻页查看      done  确认    quit  取消")
    print_func("")

    chosen: set[int] = set()
    keyword = ""
    page = 0

    def render() -> None:
        visible = [
            (i, f)
            for i, f in enumerate(files)
            if not keyword
            or keyword.lower() in f.name.lower()
            or keyword.lower() in f.parent_path.lower()
        ]
        pages = max(1, (len(visible) + page_size - 1) // page_size)
        current = min(page, pages - 1)
        start = current * page_size
        slice_ = visible[start : start + page_size]
        print_func(f"--- 第 {current + 1}/{pages} 页，匹配 {len(visible)} 项 ---")
        for index, item in slice_:
            mark = "*" if index in chosen else " "
            folder = f"{item.parent_path}/" if item.path else ""
            print_func(f"[{mark}] {index:>5}  {item.size_text:>10}  {folder}{item.name}")
        picked = [files[i] for i in sorted(chosen)]
        print_func(f"--- 已选 {len(picked)} 项，共 {human_size(sum(f.size for f in picked))} ---")

    render()
    while True:
        try:
            raw = input_func("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return []
        if not raw:
            render()
            continue

        lowered = raw.lower()
        if lowered in ("quit", "q", "exit"):
            return []
        if lowered == "done":
            if not chosen:
                print_func("还没有选择任何文件")
                continue
            return [files[i] for i in sorted(chosen)]
        if lowered == "all":
            chosen = set(range(total))
            render()
            continue
        if lowered == "none":
            chosen.clear()
            render()
            continue
        if lowered.startswith("ls"):
            parts = lowered.split()
            page = int(parts[1]) - 1 if len(parts) > 1 and parts[1].isdigit() else page + 1
            render()
            continue
        if raw.startswith("/"):
            keyword = raw[1:].strip()
            page = 0
            render()
            continue
        if raw.startswith("."):
            ext = raw[1:].lower()
            added = 0
            for i, f in enumerate(files):
                file_ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else "?"
                if file_ext == ext:
                    chosen.add(i)
                    added += 1
            print_func(f"按 .{ext} 选中 {added} 项")
            render()
            continue

        picked = _parse_indexes(raw, total)
        if picked:
            chosen.update(picked)
            print_func(f"加入 {len(picked)} 项")
            render()
            continue
        print_func("无法识别的命令，试试 0,3,5-8 / all / none / .mkv / /关键词 / done / quit")


def pick_files_cli(tree: FileTree) -> list[RemoteFile]:
    """对外入口。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass
    return interactive_pick(tree)
