"""下载器端口。

现在 `downloader.py` 直接依赖 `ghd.py`（Ghost Downloader 的 CLI 适配）。
抽象出来后，调度层只认这个协议，换下载器（aria2 / IDM / 内置）不用改调度。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from dlhelper.core.models import RemoteFile


@runtime_checkable
class DownloaderPort(Protocol):
    """把文件推进下载器。"""

    def submit(self, url: str, name: str, folder: str = "") -> str:
        """提交一个下载任务，返回任务 id。

        `name` 必须显式给：Ghost Downloader 的直链 URL 里没有 filename，
        不传会变成 `66c6f167....bin`（实测）。
        """

    def wait(self, task_id: str) -> bool:
        """阻塞等待任务结束，返回是否成功。"""

    def remove(self, task_id: str) -> None:
        """移除任务（用于清理已失效的直链任务）。"""
