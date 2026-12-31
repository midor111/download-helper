from __future__ import annotations
import re


class NetdiskSpec:
    __slots__ = ("name", "label", "pattern", "url_template", "exclude", "_re")

    def __init__(self, name: str, label: str, pattern: str, url_template: str, exclude: str = "") -> None:
        self.name = name
        self.label = label
        self.pattern = pattern
        self.url_template = url_template
        self.exclude = exclude
        self._re = re.compile(pattern, re.IGNORECASE)

    def find(self, text: str) -> list[str]:
        return [m.group(1) for m in self._re.finditer(text or "")]

    def matches(self, url: str) -> bool:
        if self.exclude and re.search(self.exclude, url or "", re.IGNORECASE):
            return False
        return bool(self._re.search(url or ""))

    def url(self, key: str) -> str:
        return self.url_template.format(key=key)


NETDISKS: tuple[NetdiskSpec, ...] = (
    NetdiskSpec("quark", "夸克网盘", r"pan\.quark\.cn/s/([A-Za-z0-9]{6,32})", "https://pan.quark.cn/s/{key}"),
    NetdiskSpec("baidu", "百度网盘", r"(?:pan\.baidu\.com/s/|/wap/init[^\s]*?surl=)(1[A-Za-z0-9_\-]{6,64})", "https://pan.baidu.com/s/{key}"),
    NetdiskSpec("uc", "UC 网盘", r"(?:drive|fast)\.uc\.cn/s/([A-Za-z0-9_-]{4,64})", "https://drive.uc.cn/s/{key}"),
    NetdiskSpec("ilanzou", "蓝奏云优享", r"ilanzou\.com/s/([A-Za-z0-9_-]{4,64})", "https://www.ilanzou.com/s/{key}"),
    NetdiskSpec("feijipan", "小飞机盘", r"(?:feijipan|feijix)\.com/s/([A-Za-z0-9_-]{4,64})", "https://www.feijipan.com/s/{key}"),
    NetdiskSpec(
        "lanzou", "蓝奏云",
        r"(?:lanzou[a-z]?|lanzn|lanzoup|lanzoui|lanzoux|lanzoub|lanzoue|lanzouy|lanzouo)\.com/(?:s/)?([A-Za-z0-9_-]{4,64})",
        "https://www.lanzou.com/{key}", exclude=r"ilanzou\.com",
    ),
)
BY_NAME: dict[str, NetdiskSpec] = {spec.name: spec for spec in NETDISKS}


def spec_of(name: str) -> NetdiskSpec | None:
    return BY_NAME.get(name)


def netdisk_of_url(url: str) -> str:
    if not url:
        return ""
    for spec in NETDISKS:
        if spec.matches(url):
            return spec.name
    return ""


def label_of(name: str) -> str:
    spec = BY_NAME.get(name or "")
    return spec.label if spec else (name or "网盘")


def supported_links_text() -> str:
    return "、".join(f"{spec.label} {spec.url_template.format(key='xxxx')}" for spec in NETDISKS)
