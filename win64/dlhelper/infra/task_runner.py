from __future__ import annotations
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable
from PySide6.QtCore import QObject, Signal
class TaskRunner(QObject):
    started = Signal(str)
    finished = Signal(str)
    failed = Signal(str, str)
    progress = Signal(str, str)
    def __init__(self, *, max_workers: int = 2, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="dlhelper")
        self._futures: list[Future] = []
        self._closed = False
    @property
    def busy(self) -> bool:
        return any(not f.done() for f in self._futures)
    def submit(self, name: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        if self._closed:
            return
        def wrapper() -> tuple[bool, str]:
            self.started.emit(name)
            try:
                func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                return False, "".join(traceback.format_exception_only(type(exc), exc)).strip()
            return True, ""
        try:
            future = self._pool.submit(wrapper)
        except RuntimeError:
            return
        self._futures = [f for f in (*self._futures, future) if not f.done() or f is future]
        def emit_outcome(done: Future) -> None:
            if done.cancelled():
                return
            succeeded, detail = done.result()
            if succeeded:
                self.finished.emit(name)
            else:
                self.failed.emit(name, detail)
        future.add_done_callback(emit_outcome)
    def shutdown(self, *, wait: bool = False) -> None:
        self._closed = True
        try:
            self._pool.shutdown(wait=wait, cancel_futures=not wait)
        except RuntimeError:
            pass
