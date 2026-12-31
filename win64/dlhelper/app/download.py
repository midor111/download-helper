from __future__ import annotations
from typing import Any, Callable
from dlhelper.core.models import FileTree, RemoteFile
def make_provider(url: str, password: str = ""):
    from dlhelper.ports.provider import ensure_bootstrap, registry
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
    from dlhelper.adapters.download.downloader import Downloader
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
