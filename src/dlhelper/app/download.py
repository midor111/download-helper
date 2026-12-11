"""下载：把选中的文件推进下载器并等待。

纯网络与子进程，可在后台线程调用。
"""

from __future__ import annotations

from typing import Any, Callable

from ..core.models import FileTree, RemoteFile


def make_provider(url: str, password: str = ""):
    """创建 Provider。

    单独抽成模块级函数，是为了让测试能 monkeypatch 它——
    直接调 `registry.create` 的话，测试要替换就得动全局注册表，
    容易在用例之间泄漏（这个项目已经踩过环境变量泄漏的坑）。
    """
    from ..ports.provider import ensure_bootstrap, registry

    ensure_bootstrap()
    return registry.create(url, password)


def download_files(
    tree: FileTree,
    url: str,
    password: str,
    files: list[RemoteFile],
    folder: str,
    args: Any,
    *,
    stoken: str = "",
    on_event: Callable[[str, object], None] | None = None,
) -> dict:
    """把选中的文件推送到下载器并等待结果。

    `stoken` 传解析阶段那次的会话令牌：`fid_token` 与它绑定，
    换成新会话会得到 41020（转存文件token校验异常）。
    """
    from ..downloader import Downloader

    provider = make_provider(url, password)
    try:
        provider.open()
        if stoken:
            provider.adopt_session(stoken)
        downloader = Downloader(
            provider,
            folder=folder or None,
            ledger_path=args.ledger,
            max_retries=args.retries,
            poll_interval=args.interval,
            wait_forever=not getattr(args, "no_wait", False),
            on_event=on_event,
        )
        downloader.run(files)
        summary = downloader.summary()
    finally:
        provider.close()

    return {"summary": summary}
