"""命令行入口：解析分享、列文件树、取直链。

用法：
    uv run dl-helper ls   "https://pan.quark.cn/s/xxxx" [--pwd 1234]
    uv run dl-helper link "https://pan.quark.cn/s/xxxx" --index 2
    uv run dl-helper get  "https://pan.quark.cn/s/xxxx" --index 0 --folder D:/Downloads
    uv run dl-helper get  "https://pan.quark.cn/s/xxxx" --all --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from typing import Callable

from .errors import QuarkError
from .models import FileTree, human_size
from .quark import QuarkClient


def make_client(share, password: str = "", **kwargs: object):
    """按链接选解析器：百度走原生协议，其余仍走夸克。

    百度不强制登录：客户端会先取一份匿名 Cookie，短时间连续请求
    若被限流成加密串，会自动间隔重试。BDUSS 只是可选增强。
    """
    from .extract import netdisk_of

    target = getattr(share, "url", None) or str(share or "")
    if netdisk_of(share) == "baidu":
        from .baidu import BaiduClient

        # 显式 password 优先，其次才是 ShareRef 自带的提取码
        return BaiduClient(share, password or "", **kwargs)  # type: ignore[arg-type]
    return QuarkClient(target, password or getattr(share, "password", ""))


def _print_tree(tree: FileTree, *, show_path: bool = True) -> None:
    info = tree.info
    print(f"分享标题 : {info.title or '(无标题)'}")
    print(f"分享链接 : {info.share_url or '-'}")
    print(f"文件数   : {len(tree.files)}   目录扫描: {tree.folders_scanned}")
    print(f"总体积   : {human_size(tree.total_size)}")
    print("-" * 78)

    if not tree.files:
        print("（没有文件）")
        return

    width = len(str(len(tree.files) - 1))
    for index, item in enumerate(tree.files):
        folder = f"{item.parent_path}/" if show_path and item.path else ""
        print(f"[{index:>{width}}] {item.size_text:>10}  {folder}{item.name}")

    print("-" * 78)
    ext = Counter(
        (f.name.rsplit(".", 1)[-1].lower() if "." in f.name else "?") for f in tree.files
    )
    top = ", ".join(f"{k}×{v}" for k, v in ext.most_common(8))
    print(f"类型分布 : {top}")


def cmd_ls(args: argparse.Namespace) -> int:
    with make_client(args.share, args.pwd) as client:
        tree = client.list_files()
        if args.json:
            payload = {
                "title": tree.info.title,
                "share_url": tree.info.share_url,
                "count": len(tree.files),
                "total_size": tree.total_size,
                "files": [
                    {
                        "index": i,
                        "name": f.name,
                        "size": f.size,
                        "path": "/".join(f.path),
                        "fid": f.fid,
                    }
                    for i, f in enumerate(tree.files)
                ],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_tree(tree)
    return 0


def cmd_link(args: argparse.Namespace) -> int:
    with make_client(args.share, args.pwd) as client:
        tree = client.list_files()
        if not tree.files:
            print("分享里没有文件", file=sys.stderr)
            return 1
        if args.index < 0 or args.index >= len(tree.files):
            print(f"序号越界：0..{len(tree.files) - 1}", file=sys.stderr)
            return 2
        target = tree.files[args.index]
        link = client.get_direct_link(target)
        headers = client.download_headers(link)

    print(f"文件      : {target.name}  ({target.size_text})")
    print(f"取链方式  : {link.via}")
    print(f"公开直链  : {'是（无需鉴权）' if link.is_public else '否（需 Cookie）'}")
    if link.expires_in:
        print(f"有效期    : {link.expires_in} 秒 ≈ {link.expires_in / 3600:.1f} 小时")
    print(f"直链      : {link.url}")
    if headers:
        print(f"额外请求头: {json.dumps(headers, ensure_ascii=False)[:200]}")
    else:
        print("额外请求头: （无）")
    return 0


def _parse_indexes(spec: str, count: int) -> list[int]:
    """解析 1,3,5-8 这样的序号表达式（0 基）。"""
    picked: list[int] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            left, right = chunk.split("-", 1)
            start, end = int(left), int(right)
            picked.extend(range(start, end + 1))
        else:
            picked.append(int(chunk))
    return [i for i in picked if 0 <= i < count]


def cmd_get(args: argparse.Namespace) -> int:
    from .downloader import Downloader
    from .ghd import GhdError

    with make_client(args.share, args.pwd) as client:
        tree = client.list_files()
        if not tree.files:
            print("分享里没有文件", file=sys.stderr)
            return 1

        if args.all:
            chosen = list(range(len(tree.files)))
        elif args.index:
            chosen = _parse_indexes(args.index, len(tree.files))
        else:
            chosen = [0]

        if not chosen:
            print("没有选中任何文件", file=sys.stderr)
            return 2

        picked = [tree.files[i] for i in chosen]
        total = sum(f.size for f in picked)
        print(f"分享     : {tree.info.title or '-'}")
        print(f"选中     : {len(picked)} 个文件，共 {human_size(total)}")
        print(f"输出目录 : {args.folder or '（下载器默认）'}")
        if args.dry_run:
            for i in chosen:
                print(f"  [{i}] {tree.files[i].size_text:>10}  {tree.files[i].name}")
            print("\n--dry-run：只列出，不提交")
            return 0
        print("-" * 70)

        def on_event(event: str, job) -> None:
            icon = {
                "submitted": "→",
                "done": "✓",
                "failed": "✗",
                "skipped": "=",
                "retry": "↻",
            }.get(event, "·")
            extra = f"  ({job.error})" if job.error else ""
            print(f"  {icon} {job.file.name}{extra}")

        downloader = Downloader(
            client,
            folder=args.folder,
            ledger_path=args.ledger,
            max_retries=args.retries,
            poll_interval=args.interval,
            wait_forever=not args.no_wait,
            on_event=on_event,
        )
        jobs = downloader.run(picked)

    summary = downloader.summary()
    print("-" * 70)
    print(f"结果     : {summary}")
    failed = [j for j in jobs if j.status == "failed"]
    if failed:
        for job in failed:
            print(f"  失败: {job.file.name} -> {job.error}")
        return 1
    return 0


def cmd_pick(args: argparse.Namespace) -> int:
    """解析分享 → 勾选文件 → 下载。

    勾选方式自动选择：
      - 默认：有 PySide6 就开图形窗口，否则退回终端交互式勾选。
      - --cli 强制终端，--gui 强制图形（缺库时报错而不是静默降级）。
    """
    from .downloader import Downloader
    from .ghd import download_folder as ghd_download_folder

    print(f"正在解析：{args.share}")
    try:
        with make_client(args.share, args.pwd) as client:
            tree = client.list_files()
    except QuarkError as exc:
        print(f"解析失败：{exc}", file=sys.stderr)
        return 1

    if not tree.files:
        print("分享里没有文件", file=sys.stderr)
        return 1

    print(f"解析完成：{len(tree.files)} 个文件，共 {human_size(tree.total_size)}")

    default_folder = args.folder or ghd_download_folder()
    chosen, folder = _choose_files(tree, default_folder, args)
    if chosen is None:
        print("已取消")
        return 0

    print(f"选中 {len(chosen)} 个文件，输出到 {folder or '（下载器默认）'}")
    print("-" * 70)

    def on_event(event: str, job: object) -> None:
        icon = {
            "submitted": "→", "done": "✓", "failed": "✗",
            "skipped": "=", "retry": "↻", "stale": "!",
        }.get(event, "·")
        name = getattr(getattr(job, "file", None), "name", "")
        error = getattr(job, "error", "")
        print(f"  {icon} {name}{f'  ({error})' if error else ''}")

    with make_client(args.share, args.pwd) as client:
        downloader = Downloader(
            client,
            folder=folder,
            ledger_path=args.ledger,
            max_retries=args.retries,
            poll_interval=args.interval,
            wait_forever=not args.no_wait,
            on_event=on_event,
        )
        downloader.run(chosen)
        summary = downloader.summary()

    print("-" * 70)
    print(f"结果: {summary}")
    return 0 if summary.get("failed", 0) == 0 else 1


def _choose_files(tree, default_folder: str, args) -> tuple[list | None, str]:
    """按可用性选择图形或终端勾选。返回 (文件列表, 目录)；取消时列表为 None。"""
    want_gui = not getattr(args, "cli", False)
    force_gui = getattr(args, "gui", False)

    if want_gui:
        try:
            from PySide6.QtWidgets import QApplication, QDialog  # noqa: F401

            from .picker import FilePickerDialog

            app = QApplication.instance() or QApplication(sys.argv)
            dialog = FilePickerDialog(tree, default_folder=default_folder)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                return dialog.selected, dialog.output_folder
            return None, default_folder
        except ImportError:
            if force_gui:
                print("缺少 PySide6，无法使用图形界面。请运行：uv add pyside6", file=sys.stderr)
                return None, default_folder
            print("（未安装 PySide6，改用终端勾选；安装图形界面：uv add pyside6）")

    from .cli_picker import pick_files_cli

    selected = pick_files_cli(tree)
    if not selected:
        return None, default_folder
    return selected, default_folder


def cmd_tray(args: argparse.Namespace) -> int:
    """常驻托盘：复制链接即自动处理。"""
    try:
        from .tray import TrayApp
    except ImportError as exc:
        print(f"无法启动托盘：{exc}", file=sys.stderr)
        print("提示：uv add pyside6-essentials", file=sys.stderr)
        return 3

    from .ghd import download_folder
    from .task_runner import TaskRunner

    app = TrayApp(
        auto_clipboard=not args.no_clipboard,
        folder=args.folder or download_folder(),
    )

    # 耗时处理必须走后台，否则托盘收到链接后界面会卡死数小时
    runner = TaskRunner(max_workers=2, parent=app)
    runner.failed.connect(lambda name, err: print(f"[失败] {name}: {err}", file=sys.stderr))
    app.runner = runner

    def on_share(ref: object) -> None:
        print(f"[链接] {ref}")

        def work() -> None:
            _handle_share_interactive(ref, args, on_folder_chosen=app.sync_folder)

        runner.submit(f"处理 {ref}", work)

    app.share_detected.connect(on_share)

    # 启动时若给了链接，直接处理它
    if getattr(args, "share", ""):
        from .extract import extract_from_text

        parsed = extract_from_text(args.share)
        if parsed.ok:
            for ref in parsed.items:
                app._dispatch(ref)
        else:
            print(f"传入的链接无法识别：{parsed.reason}", file=sys.stderr)

    # --once：不进入事件循环，用于脚本化验证。
    # 这条路径刻意保持同步——它就是给脚本/CI 用的，需要按顺序返回结果。
    if args.once:
        result = __import__("dlhelper.extract", fromlist=["x"]).extract_from_clipboard()
        if result.ok:
            for ref in result.items:
                print(f"[剪贴板] {ref}")
                _handle_share_interactive(ref, args)
            return 0
        print(f"[剪贴板] 无可用链接：{result.reason}")
        return 1

    return app.run()


def parse_share_only(share, password="", *, return_session: bool = False):
    """只做解析（纯网络），可在后台线程安全调用。

    刻意不碰任何 Qt 对象。

    return_session=True 时额外返回这次解析用的 stoken。
    原因（实测 41020）：夸克的 fid_token 与 stoken 是同一次会话绑定的，
    拿一个 client 解析、再用另一个 client 取直链，download 接口会回
    「转存文件token校验异常」。托盘是分两个阶段开 client 的，
    所以必须把 stoken 一起带到下载阶段。
    """
    with make_client(share, password) as client:
        tree = client.list_files()
        return (tree, client.stoken) if return_session else tree


def download_tree(tree, share, password, files, folder, args, *, stoken=""):
    """把选中的文件推送到下载器并等待结果。纯网络与子进程，可在后台线程调用。

    stoken 传解析阶段那次的会话令牌：fid_token 与它绑定，
    换成新会话会得到 41020（转存文件token校验异常）。
    """
    # 导入必须在这个函数里做：cli 的其余入口各自在函数内 import，
    # 模块级没有 Downloader，这里漏一次就是运行时 NameError
    # （实测表现为「任务 1 秒内失败，但界面还显示后台有任务在执行」）。
    from .downloader import Downloader

    events = []

    def on_event(event, job):
        icon = {
            "submitted": "→", "done": "✓", "failed": "✗",
            "skipped": "=", "retry": "↻", "stale": "!",
        }.get(event, "·")
        name = getattr(getattr(job, "file", None), "name", "")
        line = f"{icon} {name}"
        events.append(line)
        print(f"  {line}")

    with make_client(share, password) as client:
        if stoken:
            client.adopt_session(stoken)
        downloader = Downloader(
            client,
            folder=folder or None,
            ledger_path=args.ledger,
            max_retries=args.retries,
            poll_interval=args.interval,
            wait_forever=not getattr(args, "no_wait", False),
            on_event=on_event,
        )
        downloader.run(files)
        summary = downloader.summary()

    return {"summary": summary, "events": events}


def _handle_share_interactive(ref, args, *, on_folder_chosen=None):
    """命令行路径：解析 → 勾选 → 下载，全程主线程同步。

    注意：此函数会创建 Qt 对话框，**只能在主线程调用**。
    托盘场景请改用 parse_share_only + download_tree 分两步，
    由调用方保证「勾选在主线程、下载在后台」。
    """
    from .ghd import download_folder as ghd_download_folder

    share = getattr(ref, "url", str(ref))
    password = getattr(ref, "password", "")

    print(f"正在解析：{share}")
    try:
        tree = parse_share_only(share, password)
    except QuarkError as exc:
        print(f"解析失败：{exc}", file=sys.stderr)
        return
    if tree is None or not tree.files:
        print("分享里没有文件", file=sys.stderr)
        return

    print(f"解析完成：{len(tree.files)} 个文件，共 {human_size(tree.total_size)}")

    files, folder = _choose_files(tree, args.folder or ghd_download_folder(), args)
    if files is None:
        print("已取消")
        return
    if on_folder_chosen and folder:
        try:
            on_folder_chosen(folder)
        except Exception:
            pass

    print(f"选中 {len(files)} 个文件，输出到 {folder or '（下载器默认）'}")
    print("-" * 70)
    result = download_tree(tree, share, password, files, folder, args)
    print("-" * 70)
    print(f"结果: {result['summary']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dl-helper",
        # ASCII 的 "Quark / Baidu" 不是装饰：CI 自检要在 GBK 代码页下判断
        # 产物是否真的带百度，中文会乱码，英文标识不会。
        description="夸克 / 百度网盘分享解析 Quark / Baidu（列文件树 / 取直链）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for name, func, help_text in (
        ("ls", cmd_ls, "列出分享内的完整文件树"),
        ("link", cmd_link, "按序号取某个文件的直链"),
        ("get", cmd_get, "解析并推送到 Ghost Downloader 下载"),
        ("pick", cmd_pick, "图形界面勾选文件后下载"),
        ("tray", cmd_tray, "常驻托盘，复制链接自动处理"),
    ):
        p = sub.add_parser(name, help=help_text)
        if name == "tray":
            p.add_argument(
                "share",
                nargs="?",
                default="",
                help="可选：启动时直接处理这个分享（不给则只监听剪贴板）",
            )
        else:
            p.add_argument("share", help="分享链接或分享 ID")
        p.add_argument("--pwd", default="", help="提取码（无则留空）")
        if name == "link":
            p.add_argument("--index", type=int, default=0, help="文件序号，默认 0")
        if name == "ls":
            p.add_argument("--json", action="store_true", help="以 JSON 输出")
        if name == "get":
            p.add_argument("--index", default="", help="序号表达式，如 0 / 1,3,5-8")
            p.add_argument("--all", action="store_true", help="下载全部文件")
            p.add_argument("--dry-run", action="store_true", help="只列出不提交")
        if name in ("get", "pick", "tray"):
            p.add_argument("--folder", default="", help="输出目录")
            p.add_argument("--ledger", default=".dlhelper/ledger.json", help="账本路径")
            p.add_argument("--retries", type=int, default=2, help="失败重试次数")
            p.add_argument("--interval", type=float, default=3.0, help="轮询间隔秒")
            p.add_argument("--no-wait", action="store_true", help="提交后立即返回")
        if name == "pick":
            p.add_argument("--cli", action="store_true", help="强制使用终端勾选")
            p.add_argument("--gui", action="store_true", help="强制使用图形界面")
        if name == "tray":
            p.add_argument("--no-clipboard", action="store_true", help="不自动监听剪贴板")
            p.add_argument("--once", action="store_true", help="只处理一次剪贴板就退出")
            p.add_argument("--cli", action="store_true", help="勾选时用终端")
            p.add_argument("--gui", action="store_true", help="勾选时用图形界面")
        p.set_defaults(func=func)

    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass

    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except QuarkError as exc:
        print(f"解析失败：{exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"参数错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())