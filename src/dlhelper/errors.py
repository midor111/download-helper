"""兼容垫片：真实定义已搬到 `core/errors.py`。

保留原因同 `models.py`。新代码请直接 import `dlhelper.core.errors`。
"""

from __future__ import annotations

from .core.errors import *  # noqa: F401,F403
from .core.errors import (  # noqa: F401  显式列出，便于 IDE 跳转
    BaiduApiError,
    BaiduCaptchaError,
    BaiduError,
    BaiduPasswordRequiredError,
    BaiduRateLimitError,
    BaiduShareExpiredError,
    BaiduTokenError,
    ContentLimitError,
    NetworkError,
    PasswordRequiredError,
    PreviewUnavailableError,
    QuarkApiError,
    QuarkError,
    ShareBlockedError,
    ShareExpiredError,
)
