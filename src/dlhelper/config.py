"""配置目录解析。

DLHELPER_HOME 允许把配置改到别处，测试指向临时目录，不污染真实 ~/.dlhelper。
界面配置与下载账本都走这里，保证两者永远同一个目录。
"""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    """配置目录；DLHELPER_HOME 优先，否则 ~/.dlhelper。"""
    override = os.environ.get("DLHELPER_HOME")
    return Path(override) if override else Path.home() / ".dlhelper"
