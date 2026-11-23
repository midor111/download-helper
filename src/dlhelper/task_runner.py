"""后台任务执行器：把耗时工作移出 Qt 主线程。

为什么需要：
托盘的 share_detected 直接在 UI 线程里跑 _handle_share_interactive，
而它会一直轮询下载任务直到结束（可能几小时），期间界面完全无响应。
实测：2 秒阻塞期间 100ms 定时器只触发 1 次（正常约 20 次）。

设计：
- 用线程池执行，不阻塞 UI
- 支持取消（用户点了暂停/退出时）
- 异常统一捕获并回调，绝不静默吞掉
- 结果通过 Qt 信号回主线程，保证 UI 更新线程安全
"""

from __future__ import annotations

import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal


class TaskRunner(QObject):
    """在后台线程执行耗时任务，结果通过信号回主线程。"""

    started = Signal(str)                  # 任务名
    finished = Signal(str)                 # 任务名
    failed = Signal(str, str)              # 任务名, 错误信息
    progress = Signal(str, str)            # 任务名, 状态文本

    def __init__(self, *, max_workers: int = 2, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="dlhelper")
        self._futures: list[Future] = []
        self._closed = False

    @property
    def busy(self) -> bool:
        return any(not f.done() for f in self._futures)

    def submit(self, name: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """提交任务。func 在后台线程执行，禁止在里面碰 Qt 控件。"""
        if self._closed:
            return

        def wrapper() -> None:
            self.started.emit(name)
            try:
                func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
                self.failed.emit(name, detail)
            else:
                self.finished.emit(name)

        try:
            future = self._pool.submit(wrapper)
        except RuntimeError:
            # 线程池已关闭
            return
        self._futures.append(future)
        # 顺手清理已完成的
        self._futures = [f for f in self._futures if not f.done() or f is future]

    def shutdown(self, *, wait: bool = False) -> None:
        """关闭执行器。wait=False 时不等待正在跑的任务。"""
        self._closed = True
        try:
            self._pool.shutdown(wait=wait, cancel_futures=not wait)
        except TypeError:
            # 老版本 Python 没有 cancel_futures
            self._pool.shutdown(wait=wait)
        except RuntimeError:
            pass


def run_in_thread(name: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> ThreadPoolExecutor:
    """便捷函数：一次性在后台跑。

    返回 executor 仅供调用方在需要时 shutdown；不返回结果，
    需要结果请用 TaskRunner 的信号。
    """
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dlhelper")
    pool.submit(func, *args, **kwargs)
    return pool
