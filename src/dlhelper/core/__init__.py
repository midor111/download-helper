"""核心层：零依赖的纯数据与异常。

这一层不允许 import 任何其它层（`ports` / `app` / `adapters` / `ui` / `cli` / `infra`），
也不允许 import 任何第三方库。它只描述「东西长什么样」和「出了什么错」，
不关心怎么拿、怎么显示、怎么下载。

分层规则（由 tests/test_layering.py 强制）：

    core  ←  ports  ←  app  ←  adapters / ui / cli / infra

箭头指向被依赖方。任何反向 import 都会让测试失败。
"""

from __future__ import annotations
