"""界面层：Qt 控件。

**只能在主线程 import 和使用。** 后台线程碰 Qt 会报
`current thread's event dispatcher has already been destroyed`，
打包后直接崩进程且不抛 Python 异常（表现为「点了就闪退」）。

分层规则：`ui` 可以依赖 `core` / `ports` / `infra`，
**不能**依赖 `cli`，也不应该依赖 `adapters`（要数据就经 `app`）。
"""

from __future__ import annotations
