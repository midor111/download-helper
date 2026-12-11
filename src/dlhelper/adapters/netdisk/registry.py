"""内置网盘的注册。

替代原来的 `client_factory.make_client` 里的 if/else：

    if netdisk_of(share) == "baidu":
        return BaiduClient(...)
    return QuarkClient(...)

那种写法的问题是：加第三个网盘要改这个函数，而它住在「工厂」里，
编排层和测试都直接依赖它。现在改成注册表——加网盘只是多注册一行。
"""

from __future__ import annotations

import re

from ...ports.provider import registry


class QuarkProviderFactory:
    """夸克网盘。"""

    name = "quark"
    #: `pan.quark.cn/s/<key>`，也兼容 `quark.cn` 的短链形态
    url_pattern = r"pan\.quark\.cn/s/[A-Za-z0-9]+"

    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .quark_adapter import QuarkProvider

        return QuarkProvider(url, password)


class BaiduProviderFactory:
    """百度网盘。

    百度必须排在夸克之后注册：两家的链接形态不重叠，但百度分支更「重」
    （要匿名 Cookie、大文件要转存），先让夸克认领能少一次误判。
    """

    name = "baidu"
    url_pattern = r"pan\.baidu\.com/s/[A-Za-z0-9_-]+"

    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .baidu_adapter import BaiduProvider

        return BaiduProvider(url, password)


def register_builtin_providers() -> None:
    """注册内置网盘。重复调用是安全的（幂等）。"""
    if registry.names:
        return
    registry.register(QuarkProviderFactory())
    registry.register(BaiduProviderFactory())
