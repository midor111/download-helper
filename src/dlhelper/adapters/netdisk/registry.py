"""内置网盘的注册。

替代原来的 `client_factory.make_client` 里的 if/else：

    if netdisk_of(share) == "baidu":
        return BaiduClient(...)
    return QuarkClient(...)

那种写法的问题是：加第三个网盘要改这个函数，而它住在「工厂」里，
编排层和测试都直接依赖它。现在改成注册表——加网盘只是多注册一行。

**注册顺序有意义**：一个链接只归第一个认领它的 factory。
夸克在百度之前、百度之外的都是独立域名，彼此不重叠，所以这里的顺序
只影响「谁先被绕开」，不影响正确性；但新增网盘时仍要确认 `url_pattern`
不会撞上已有条目（撞了会发生静默错配，表现为「解析出来是另一个网盘」）。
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


class UCProviderFactory:
    """UC 网盘。

    链接有两个域：`drive.uc.cn/s/<key>`（网页版）与 `fast.uc.cn/s/<key>`（快传）。
    两者 key 是同一套，接口也一样，所以都用同一个正则认领。
    """

    name = "uc"
    url_pattern = r"(?:drive|fast)\.uc\.cn/s/[A-Za-z0-9_-]+"

    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .uc import UCProvider

        return UCProvider(url, password)


class ILanzouProviderFactory:
    """蓝奏云优享。

    注意与普通蓝奏云区分：优享是 `ilanzou.com`，普通蓝奏云是
    `lanzou*.com` / `lanzoui` / `lanzoux` / `lanzn` 这些。
    两个正则不重叠，但优享必须能匹配到 `i` 开头这一条，否则会被
    普通蓝奏云的正则先吃掉（表现为「优享链接被当普通蓝奏云解析，取不到文件」）。
    """

    name = "ilanzou"
    url_pattern = r"ilanzou\.com/s/[A-Za-z0-9_-]+"

    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .ilanzou import ILanzouProvider

        return ILanzouProvider(url, password)


class FeijipanProviderFactory:
    """小飞机盘。

    同样有两个域：`feijipan.com` 与 `feijix.com`，接口与密钥完全一致。
    """

    name = "feijipan"
    url_pattern = r"(?:feijipan|feijix)\.com/s/[A-Za-z0-9_-]+"

    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .feijipan import FeijipanProvider

        return FeijipanProvider(url, password)


class LanzouProviderFactory:
    """蓝奏云（普通版）。

    主域一直在换（`lanzou.com` / `lanzoui.com` / `lanzoux.com` / `lanzn.com`
    / `lanzoup.com` / `woozooo.com`），所以用 `lanzou?` 前缀族匹配，
    不写死某一个域。**排在优享之后**：`ilanzou.com` 也含 `lanzou`，
    顺序反了优享链接会被这里先认领。
    """

    name = "lanzou"
    #: 路径只有**一层**：`/<key>`（文件）或 `/b<key>`（目录），
    #: 少数新版带 `/s/<key>`。所以是 `/(?:s/)?`，不能写成 `/s?/`
    #: （那样要求两条斜杠，`/iABC123` 会全部漏掉）。
    url_pattern = (
        r"(?:lanzou[a-z]?|lanzn|lanzoup|lanzoui|lanzoux|lanzoub|lanzoue|lanzouy|lanzouo)"
        r"\.com/(?:s/)?[A-Za-z0-9_-]+"
    )

    def suitable(self, url: str) -> bool:
        text = url or ""
        if "ilanzou.com" in text.lower():
            return False
        return bool(re.search(self.url_pattern, text, re.IGNORECASE))

    def create(self, url: str, password: str = ""):
        from .lanzou import LanzouProvider

        return LanzouProvider(url, password)


def register_builtin_providers() -> None:
    """注册内置网盘。重复调用是安全的（幂等）。"""
    if registry.names:
        return
    registry.register(QuarkProviderFactory())
    registry.register(BaiduProviderFactory())
    registry.register(UCProviderFactory())
    # 优享必须在普通蓝奏云之前：ilanzou.com 里含 lanzou
    registry.register(ILanzouProviderFactory())
    registry.register(LanzouProviderFactory())
    registry.register(FeijipanProviderFactory())