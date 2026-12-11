"""兼容垫片：真实定义已搬到 `core/models.py`。

保留这个文件是为了不让 170 处 `from .models import ...` 一次性全改——
重构要能分步验证，不能一把梭。新代码请直接 import `dlhelper.core.models`。

**这个文件不再包含任何逻辑**，只做转发。往这里加代码等于绕过分层。
"""

from __future__ import annotations

from .core.models import (
    FileTree,
    RemoteFile,
    ShareInfo,
    human_size,
)

__all__ = ["RemoteFile", "ShareInfo", "FileTree", "human_size"]
