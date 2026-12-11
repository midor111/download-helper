"""网盘分享链接的形态识别。

**单一事实来源**：每个网盘的「链接长什么样」只在这里定义一次，
注册表（`adapters/netdisk/registry.py`）和输入解析（`extract.py`）都从
这张表取，不再各写一套正则。

为什么单独成表：
1. 加网盘时最容易漏的是「输入解析没跟上」——用户粘了链接，界面说
   「没有找到网盘分享链接」，但解析器其实早就支持了（真实踩过）。
2. 注册表里各 factory 的正则是「认领」用的（宽松，含域名变体），
   输入解析要的是「抠出 key 并重建标准 URL」（严格，要能还原）。
   两者职责不同，但必须在同一处维护，否则一定会漂。
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NetdiskSpec:
    """一个网盘的链接形态。"""

    name: str
    label: str          # 界面文案，例如「夸克网盘」
    pattern: str        # 从文本里抠 key；分组 1 是分享 key
    url_template: str   # 用 key 重建标准分享地址
    exclude: str = ""   # 命中这段就不归我管（解决域名互相包含）

    def find(self, text: str) -> list[str]:
        return [m.group(1) for m in re.finditer(self.pattern, text or "", re.IGNORECASE)]

    def matches(self, url: str) -> bool:
        """这个链接归不归我管。

        `exclude` 不是可选项：`ilanzou.com` 里含 `lanzou`，
        普通蓝奏云的正则一定能匹配上它。少了这道排除，一个优享链接会被
        两个网盘各认领一次，用户那边看到的是两条结果、其中一条打不开。
        """
        if self.exclude and re.search(self.exclude, url or "", re.IGNORECASE):
            return False
        return bool(re.search(self.pattern, url or "", re.IGNORECASE))

    def url(self, key: str) -> str:
        return self.url_template.format(key=key)


#: 顺序即「同一段文字里谁先被扫到」的顺序，只影响列表排列，不影响正确性。
NETDISKS: tuple[NetdiskSpec, ...] = (
    NetdiskSpec(
        name="quark",
        label="夸克网盘",
        pattern=r"pan\.quark\.cn/s/([A-Za-z0-9]{6,32})",
        url_template="https://pan.quark.cn/s/{key}",
    ),
    NetdiskSpec(
        name="baidu",
        label="百度网盘",
        # surl 必须以 1 开头（wxlist 少这个前缀直接 errno=2），
        # 也可能出现在 /wap/init?surl= 形式里。
        pattern=r"(?:pan\.baidu\.com/s/|/wap/init[^\s]*?surl=)(1[A-Za-z0-9_\-]{6,64})",
        url_template="https://pan.baidu.com/s/{key}",
    ),
    NetdiskSpec(
        name="uc",
        label="UC 网盘",
        pattern=r"(?:drive|fast)\.uc\.cn/s/([A-Za-z0-9_-]{4,64})",
        url_template="https://drive.uc.cn/s/{key}",
    ),
    NetdiskSpec(
        name="ilanzou",
        label="蓝奏云优享",
        pattern=r"ilanzou\.com/s/([A-Za-z0-9_-]{4,64})",
        url_template="https://www.ilanzou.com/s/{key}",
    ),
    NetdiskSpec(
        name="feijipan",
        label="小飞机盘",
        pattern=r"(?:feijipan|feijix)\.com/s/([A-Za-z0-9_-]{4,64})",
        url_template="https://www.feijipan.com/s/{key}",
    ),
    NetdiskSpec(
        name="lanzou",
        label="蓝奏云",
        pattern=(
            r"(?:lanzou[a-z]?|lanzn|lanzoup|lanzoui|lanzoux|lanzoub|lanzoue|lanzouy|lanzouo)"
            r"\.com/(?:s/)?([A-Za-z0-9_-]{4,64})"
        ),
        url_template="https://www.lanzou.com/{key}",
        # `ilanzou.com` 含 `lanzou`，必然落进上面的正则。
        # 不排除的话优享链接会被两个网盘各认领一次（实测踩到）。
        exclude=r"ilanzou\.com",
    ),
)

BY_NAME: dict[str, NetdiskSpec] = {spec.name: spec for spec in NETDISKS}


def spec_of(name: str) -> NetdiskSpec | None:
    return BY_NAME.get(name)


def netdisk_of_url(url: str) -> str:
    """按链接判断网盘标识；认不出来返回空串。

    与 `extract.netdisk_of` 的区别：那个接受 `ShareRef` 对象并优先用其
    `netdisk` 字段（已知结论），这里只做纯字符串兜底（从任意文本猜）。
    """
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
    """给用户看的「支持哪些网盘」一句话（错误提示里会用到）。"""
    return "、".join(f"{spec.label} {spec.url_template.format(key='xxxx')}" for spec in NETDISKS)