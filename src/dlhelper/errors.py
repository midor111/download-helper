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


class BaiduError(QuarkError):
    """百度网盘解析层异常。

    刻意继承 QuarkError：errors 里的 QuarkError 实际是「网盘解析层基类」，
    命令行与托盘都用 except QuarkError 兜住解析失败。让百度错误走同一条
    出口，宿主代码不必为第二个网盘再加一层 try。
    """


class BaiduShareExpiredError(BaiduError):
    """分享已失效、被取消或不允许访问。"""


class BaiduPasswordRequiredError(BaiduError):
    """需要提取码，或提取码错误。"""


class BaiduCaptchaError(BaiduError):
    """人机校验（曲线滑块）未通过。"""


class BaiduRateLimitError(BaiduError):
    """操作过于频繁（HTTP 429）或被上游风控。"""


class BaiduTokenError(BaiduError):
    """access_token 缺失、无效或已过期。"""


class BaiduApiError(BaiduError):
    """百度侧接口返回业务错误。"""

    def __init__(self, url: str, errno: int | None, message: str) -> None:
        self.url = url
        self.errno = errno
        self.message = message or ""
        super().__init__(f"{url} -> errno={errno} message={self.message}")


# 百度网盘业务错误码（errno）
ERRNO_NO_PERMISSION = -9        # 没有权限（分享已取消 / 提取码错）
ERRNO_NOT_LOGIN = -6            # 未登录（token 失效）
ERRNO_FILE_NOT_FOUND = 12       # 文件不存在
ERRNO_SHARE_EXPIRED = 105       # 外链错误 / 分享已过期
ERRNO_NEED_PASSWORD = 146       # 分享需要提取码
ERRNO_INVALID_PASSWORD = 159    # 提取码错误
ERRNO_RATE_LIMIT = 31034        # 触发限流
