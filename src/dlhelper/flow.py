"""解析 → 下载 的流程编排。

从 cli.py 拆出来，保持单文件在 20KB 以内（项目约定）。
这里放的是「一次分享怎么走完」的逻辑，与命令行参数解析无关，
托盘与 CLI 两个入口共用。
"""

from __future__ import annotations

import sys

from .client_factory import make_client
from .errors import QuarkError
from .models import human_size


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
        # 失败原因必须一起记：托盘是窗口程序，print 没人看得见，
        # 界面上的提示只能从这里取（实测：只记文件名时，
        # 用户只看到「下载失败」，不知道为什么失败）。
        error = getattr(job, "error", "")
        if error:
            line = f"{line}：{error}"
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


def _handle_share_interactive(ref, args, *, on_folder_chosen=None, on_status=None):
    """命令行路径：解析 → 勾选 → 下载，全程主线程同步。

    注意：此函数会创建 Qt 对话框，**只能在主线程调用**。
    托盘场景请改用 parse_share_only + download_tree 分两步，
    由调用方保证「勾选在主线程、下载在后台」。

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

    # 函数内导入：_choose_files 会构造 Qt 对话框，只在真正需要选文件时才加载；
    # 而且它住在 cli.py，模块级导入会形成 cli ↔ flow 的循环。
    from .cli import _choose_files

    files, folder = _choose_files(tree, args.folder or ghd_download_folder(), args)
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
    from .ghd import GhdError

    for line in result.get("events") or []:
        text = str(line)
        if "✗" in text or "失败" in text:
            body = text.lstrip("✗ ").strip()
            if body:
                return body[:120]
    return "请看下载器日志"
