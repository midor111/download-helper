from __future__ import annotations
import re
from dlhelper.ports.provider import registry
class QuarkProviderFactory:
    name = "quark"
    url_pattern = r"pan\.quark\.cn/s/[A-Za-z0-9]+"
    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))
    def create(self, url: str, password: str = ""):
        from dlhelper.adapters.netdisk.quark_adapter import QuarkProvider
        return QuarkProvider(url, password)
class BaiduProviderFactory:
    name = "baidu"
    url_pattern = r"pan\.baidu\.com/s/[A-Za-z0-9_-]+"
    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))
    def create(self, url: str, password: str = ""):
        from dlhelper.adapters.netdisk.baidu_adapter import BaiduProvider
        return BaiduProvider(url, password)
class UCProviderFactory:
    name = "uc"
    url_pattern = r"(?:drive|fast)\.uc\.cn/s/[A-Za-z0-9_-]+"
    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))
    def create(self, url: str, password: str = ""):
        from dlhelper.adapters.netdisk.uc import UCProvider
        return UCProvider(url, password)
class ILanzouProviderFactory:
    name = "ilanzou"
    url_pattern = r"ilanzou\.com/s/[A-Za-z0-9_-]+"
    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))
    def create(self, url: str, password: str = ""):
        from dlhelper.adapters.netdisk.ilanzou import ILanzouProvider
        return ILanzouProvider(url, password)
class FeijipanProviderFactory:
    name = "feijipan"
    url_pattern = r"(?:feijipan|feijix)\.com/s/[A-Za-z0-9_-]+"
    def suitable(self, url: str) -> bool:
        return bool(re.search(self.url_pattern, url or "", re.IGNORECASE))
    def create(self, url: str, password: str = ""):
        from dlhelper.adapters.netdisk.feijipan import FeijipanProvider
        return FeijipanProvider(url, password)
class LanzouProviderFactory:
    name = "lanzou"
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
        from dlhelper.adapters.netdisk.lanzou import LanzouProvider
        return LanzouProvider(url, password)
def register_builtin_providers() -> None:
    if registry.names:
        return
    registry.register(QuarkProviderFactory())
    registry.register(BaiduProviderFactory())
    registry.register(UCProviderFactory())
    registry.register(ILanzouProviderFactory())
    registry.register(LanzouProviderFactory())
    registry.register(FeijipanProviderFactory())
