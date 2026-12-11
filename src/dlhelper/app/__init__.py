"""用例编排层：把端口拼成完整流程。

这一层回答「一次分享怎么走完」，但**不关心**：
  - 界面长什么样（那是 `ui/`）
  - 命令行参数怎么解析（那是 `cli/`）
  - 底下是哪个网盘、哪个下载器（那是 `adapters/`）

分层规则：`app` 可以依赖 `core` 和 `ports`，
**绝对不能** import `ui` / `cli` / `adapters`。

现在 `flow.py` 里那句 `from .cli import _choose_files` 就是反面教材：
编排层反过来依赖入口层，导致 cli 和 flow 互相纠缠、无法单独测试。
"""

from __future__ import annotations

from .parse import parse_share
from .download import download_files

__all__ = ["parse_share", "download_files"]
