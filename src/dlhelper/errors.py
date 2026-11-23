"""异常类型。

按「能否自行恢复」分层，调度层据此决定重试还是放弃。
"""

from __future__ import annotations


class QuarkError(Exception):
    """解析层异常基类。"""


class ShareExpiredError(QuarkError):
    """分享已失效或被删除。"""


class PasswordRequiredError(QuarkError):
    """需要提取码，或提取码错误。"""


class ShareBlockedError(QuarkError):
    """夸克判定分享违规，无法解析。"""


class ContentLimitError(QuarkError):
    """大文件限制（23018），需走 H5 预览路径。"""


class PreviewUnavailableError(QuarkError):
    """H5 预览没有签发公开地址。"""


class NetworkError(QuarkError):
    """网络或接口临时错误，可重试。"""


class NotADirectoryError(QuarkError):
    """路径不是目录。"""


class QuarkApiError(QuarkError):
    """夸克接口返回业务错误。"""

    def __init__(self, url: str, code: int | None, message: str) -> None:
        self.url = url
        self.code = code
        self.message = message or ""
        super().__init__(f"{url} -> code={code} message={self.message}")


# 夸克业务错误码
CODE_NOT_LOGGED_IN = 31001
CODE_SIZE_LIMIT = 23018
CODE_VIOLATION = 41010
