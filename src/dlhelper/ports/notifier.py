"""状态通知端口。

托盘是 windowed 程序，print 没人看得见。状态必须经这个端口送出去，
否则界面会一直停在旧状态（实测：取链全失败时界面还显示「正在下载 5 个文件」）。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Notifier(Protocol):
    """把进展报给用户。"""

    def status(self, text: str) -> None:
        """更新状态栏文案。"""

    def notify(self, title: str, body: str) -> None:
        """弹一条通知。"""

    def error(self, text: str) -> None:
        """报错（必须带原因，不能只说「失败」）。"""
