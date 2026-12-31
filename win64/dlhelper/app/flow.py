from __future__ import annotations
import sys
from dlhelper.core.errors import QuarkError
from dlhelper.core.models import FileTree, RemoteFile, human_size
ChooseFiles = "ChooseFiles"
def parse_share_only(share, password="", *, return_session: bool = False):
    from dlhelper.app.parse import parse_share
    return parse_share(share, password, return_session=return_session)
def download_tree(tree, share, password, files, folder, args, *, stoken=""):
    from dlhelper.app.download import download_files
    events: list[str] = []
    def on_event(event: str, job) -> None:
        icon = {
            "submitted": "→", "done": "✓", "failed": "✗",
            "skipped": "=", "retry": "↻", "stale": "!",
        }.get(event, "·")
        name = getattr(getattr(job, "file", None), "name", "")
        line = f"{icon} {name}"
        error = getattr(job, "error", "")
        if error:
            line = f"{line}：{error}"
        events.append(line)
        print(f"  {line}")
    result = download_files(tree, share, password, files, folder, args, stoken=stoken, on_event=on_event)
    result["events"] = events
    return result
def _handle_share_interactive(ref, args, *, choose=None, on_folder_chosen=None, on_status=None):
    from dlhelper.adapters.download.ghd import download_folder as ghd_download_folder
    def status(text: str) -> None:
        if on_status is not None:
            try:
                on_status(text)
            except Exception:
                pass
    share = getattr(ref, "url", str(ref))
    password = getattr(ref, "password", "")
    print(f"正在解析：{share}")
    status("正在解析分享链接…")
    try:
        tree = parse_share_only(share, password)
    except QuarkError as exc:
        print(f"解析失败：{exc}", file=sys.stderr)
        status(f"解析失败：{exc}")
        return
    if tree is None or not tree.files:
        print("分享里没有文件", file=sys.stderr)
        status("解析失败：分享里没有文件")
        return
    summary_text = f"{len(tree.files)} 个文件，共 {human_size(tree.total_size)}"
    print(f"解析完成：{summary_text}")
    status(f"已解析 {summary_text}　·　等待勾选")
    if choose is None:
        from dlhelper.ui.choose import choose_files_default
        choose = choose_files_default
    default_folder = args.folder or ghd_download_folder()
    files, folder = choose(tree, default_folder)
    if files is None:
        print("已取消")
        status(f"已取消　·　已解析 {summary_text}")
        return
    if on_folder_chosen and folder:
        try:
            on_folder_chosen(folder)
        except Exception:
            pass
    print(f"选中 {len(files)} 个文件，输出到 {folder or '（下载器默认）'}")
    status(f"已选 {len(files)} 个文件，正在取直链…")
    print("-" * 70)
    result = download_tree(tree, share, password, files, folder, args)
    print("-" * 70)
    print(f"结果: {result['summary']}")
    summary = result.get("summary") or {}
    done = int(summary.get("done") or 0)
    failed = int(summary.get("failed") or 0)
    pending = int(summary.get("pending") or 0)
    if failed and not done and not pending:
        status(f"下载失败：{failed} 个文件都没能提交　·　{_failure_hint(result)}")
    elif failed:
        status(f"部分失败：成功 {done} 个，失败 {failed} 个　·　{_failure_hint(result)}")
    elif pending or done:
        status(f"正在下载：已提交 {pending + done} 个文件")
    else:
        status(f"没有文件被提交　·　{_failure_hint(result)}")
    return result
def _failure_hint(result: dict) -> str:
    for line in result.get("events") or []:
        text = str(line)
        if "✗" in text or "失败" in text:
            body = text.lstrip("✗ ").strip()
            if body:
                return body[:120]
    return "请看下载器日志"
