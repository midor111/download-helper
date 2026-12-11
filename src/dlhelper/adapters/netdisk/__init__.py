"""内置网盘适配器。

导入本包即完成注册（见 `registry.py`）。加新网盘只要：
  1. 写一个 `ProviderFactory` 实现（含 `url_pattern` / `suitable` / `create`）
  2. 在 `registry.py` 里 `registry.register(...)` 一行

**不需要改编排层，也不需要改这里的 import 顺序。**
"""

from __future__ import annotations

from .registry import register_builtin_providers

__all__ = ["register_builtin_providers"]
