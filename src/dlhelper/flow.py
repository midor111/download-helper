"""流程编排（兼容垫片 + 已解环版本）。

**本次重构的核心改动在这里。**

原来的 `_handle_share_interactive` 里有一句：

    from .cli import _choose_files     # 编排层 → 入口层，反向依赖

后果：
  - `flow` 和 `cli` 互相纠缠（`cli` 也 import `flow`），改任一边都要读两个文件
  - `flow` 无法脱离命令行单独测试
  - 想给托盘换个勾选界面，必须改 `cli.py`

现在改成**回调注入**：`flow` 不再知道「谁来选文件」，
只接收一个 `choose` 函数。谁调用谁提供——
命令行提供 `cli._choose_files`，托盘提供自己的，测试提供假的。

这样 `flow` 只依赖 `core` / `app`，不再依赖任何入口层。
"""

from __future__ import annotations

import sys
from typing import Callable

from .core.errors import QuarkError
from .core.models import FileTree, RemoteFile, human_size

#: 选文件回调：给定文件树和默认目录，返回 (选中文件, 输出目录)。
#: 返回 `(None, folder)` 表示用户取消。
ChooseFiles = Callable[[FileTree, str], "tuple[list[RemoteFile] | None, str]"]


def parse_share_only(share, password="", *, return_session: bool = False):
    """只做解析（纯网络），可在后台线程安全调用。

    刻意不碰任何 Qt 对象。

    `return_session=True` 时额外返回这次解析用的 stoken。
    原因（实测 41020）：夸克的 `fid_token` 与 `stoken` 是同一次会话绑定的，
    拿一个 client 解析、再用另一个 client 取直链，download 接口会回
    「转存文件token校验异常」。托盘是分两个阶段开 client 的，
    所以必须把 stoken 一起带到下载阶段。
    """
    from .app.parse import parse_share

    return parse_share(share, password, return_session=return_session)


def download_tree(tree, share, password, files, folder, args, *, stoken=""):
    """把选中的文件推送到下载器并等待结果。纯网络与子进程，可在后台线程调用。

    `stoken` 传解析阶段那次的会话令牌：`fid_token` 与它绑定，
    换成新会话会得到 41020（转存文件token校验异常）。
    """
    from .app.download import download_files

    events: list[str] = []

    def on_event(event: str, job) -> None:
        icon = {
            "submitted": "→", "done": "✓", "failed": "✗",
            "skipped": "=", "retry": "↻", "stale": "!",
        }.get(event, "·")
        name = getattr(getattr(job, "file", None), "name", "")
        line = f"{icon} {name}"
        # 失败原因必须一起记：托盘是窗口程序，print 没人看得见，
        # 界面上的提示只能从这里取（实测：只记文件名时，
        # 用户只看到「下载失败」，不知道为什么失败）。
        error = getattr(job, "error", "")
        if error:
            line = f"{line}：{error}"
        events.append(line)
        print(f"  {line}")

    result = download_files(
        tree, share, password, files, folder, args, stoken=stoken, on_event=on_event
    )
    result["events"] = events
    return result


def _handle_share_interactive(
    ref,
    args,
    *,
    choose: ChooseFiles | None = None,
    on_folder_chosen=None,
    on_status=None,
):
    """命令行/托盘通用流程：解析 → 选文件 → 下载。

    `choose` 是**注入**进来的选文件函数，不再从 `cli` 里 import。
    不传时退回默认实现（会创建 Qt 对话框，**只能在主线程调用**）。

    on_status：托盘用。打包成无控制台 exe 后 print 没人看得见，
    界面上只能靠这个回调知道真实进展。**失败必须报出去**，
    否则界面会一直停在旧状态（实测：解析出 5 个文件后全部失败，
    界面仍显示「正在下载 5 个文件」，用户以为在下载）。
    """
    from .ghd import download_folder as ghd_download_folder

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
        # 这里必须让用户看到原因：常见的是提取码错、分享失效、被限流
        status(f"解析失败：{exc}")
        return
    if tree is None or not tree.files:
        print("分享里没有文件", file=sys.stderr)
        status("解析失败：分享里没有文件")
        return

    summary_text = f"{len(tree.files)} 个文件，共 {human_size(tree.total_size)}"
    print(f"解析完成：{summary_text}")
    # 只说到「解析完成」为止。此时一个文件都还没提交，
    # 不能写成「正在下载」，否则就是撒谎。
    status(f"已解析 {summary_text}　·　等待勾选")

    if choose is None:
        # 延迟导入默认实现：它会构造 Qt 控件，只在真正需要选文件时才加载
        from .ui.choose import choose_files_default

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

    # 用真实计数收敛状态，不要用「解析到几个」冒充「下载了几个」。
    # summary 只有 done / skipped / failed / pending 四种（见 Downloader.summary），
    # pending 表示已提交给下载器但还没结束——那才是「正在下载」。
    summary = result.get("summary") or {}
    done = int(summary.get("done") or 0)
    failed = int(summary.get("failed") or 0)
    pending = int(summary.get("pending") or 0)
    skipped = int(summary.get("skipped") or 0)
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
    """把第一个失败原因提炼成一句人话，给界面用。

    实测最有价值的是百度大文件的报错——它明确说了「未签发直链」，
    直接展示比笼统的「下载失败」有用得多。
    """
    for line in result.get("events") or []:
        text = str(line)
        if "✗" in text or "失败" in text:
            body = text.lstrip("✗ ").strip()
            if body:
                return body[:120]
    return "请看下载器日志"
