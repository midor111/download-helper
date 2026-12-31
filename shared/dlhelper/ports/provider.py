"""网盘解析器端口。

一个网盘要接入，只需要实现这个 Protocol 并注册进 `registry`。
编排层（`app/`）只认这个协议，不知道底下是夸克还是百度。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from dlhelper.core.models import FileTree, RemoteFile


@runtime_checkable
class Provider(Protocol):
    """一个网盘分享的解析能力。

    生命周期约定：`open()` → `list_files()` / `direct_link()` → `close()`。
    用 `with` 语句保证 `close()` 一定执行（HTTP 会话要释放）。
    """

    #: 网盘标识，`"quark"` / `"baidu"`。用于日志与去重键。
    name: str

    def open(self) -> None:
        """建立会话（取 token / 匿名 Cookie 等）。"""

    def close(self) -> None:
        """释放会话。"""

    def list_files(self) -> FileTree:
        """列出分享内的完整文件树。"""

    #: 分享标识。去重账本以 `share_key:fid` 为键（ghd 自己不去重）。
    share_key: str

    def get_direct_link(self, file: RemoteFile):
        """取单个文件的直链对象（含 `url` / `expires_in`）。

        直链有时效，**不要缓存**——每次下载前现取。
        返回对象而不是裸字符串，因为调用方还要读 `expires_in` 判断是否快过期。
        """

    def download_headers(self, link) -> dict[str, str]:
        """取直链时要带的请求头（有些网盘校验 Referer / UA）。"""

    @property
    def session_token(self) -> str:
        """与本次会话绑定的令牌。

        夸克的 `fid_token` 与 `stoken` 绑死：拿一个会话解析、
        用另一个会话取直链会得到 41020。所以解析阶段要把这个值带回下载阶段。
        """

    def adopt_session(self, token: str) -> None:
        """沿用上一次会话的令牌。"""


@runtime_checkable
class ProviderFactory(Protocol):
    """按链接创建 Provider。"""

    #: 用于匹配链接的正则（yt-dlp 的 `_VALID_URL` 范式）。
    url_pattern: str

    def suitable(self, url: str) -> bool:
        """这个链接归不归我管。"""

    def create(self, url: str, password: str = "") -> Provider:
        """创建实例（不要在这里 `open()`）。"""


class ProviderRegistry:
    """Provider 注册表。

    加网盘 = 写一个 factory 然后 `registry.register(factory)`，
    **不需要改这里，也不需要改编排层**。
    """

    def __init__(self) -> None:
        self._factories: list[ProviderFactory] = []

    def register(self, factory: ProviderFactory) -> None:
        self._factories.append(factory)

    def clear(self) -> None:
        """测试用：清空注册表。"""
        self._factories.clear()

    def find(self, url: str) -> ProviderFactory | None:
        """按顺序找第一个认领该链接的 factory。"""
        for factory in self._factories:
            try:
                if factory.suitable(url):
                    return factory
            except Exception:
                continue
        return None

    def create(self, url: str, password: str = "") -> Provider:
        """创建对应 Provider；没有匹配项时抛 ValueError。"""
        factory = self.find(url)
        if factory is None:
            raise ValueError(f"没有可用的解析器处理这个链接：{url}")
        return factory.create(url, password)

    @property
    def names(self) -> list[str]:
        return [getattr(f, "name", type(f).__name__) for f in self._factories]


#: 全局注册表。`adapters/netdisk/registry.py` 往里注册内置网盘。
registry = ProviderRegistry()

#: 「谁来注册内置网盘」的钩子。
#:
#: 为什么用钩子而不是直接 import：`ports` 是最内层之一，
#: 它 import `adapters` 就是反向依赖（`adapters` 依赖 `ports`，会成环）。
#: 所以由组装根（`cli.main` / `tray_main.main`）在启动时把注册函数塞进来。
_bootstrap = None


def set_bootstrap(fn) -> None:
    """登记「注册内置网盘」的函数。由组装根调用。"""
    global _bootstrap
    _bootstrap = fn


def ensure_bootstrap() -> None:
    """注册表为空时补一次注册（脚本/测试没走入口时的兜底）。"""
    if registry.names:
        return
    if _bootstrap is not None:
        _bootstrap()
