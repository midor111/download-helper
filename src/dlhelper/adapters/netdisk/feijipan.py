"""小飞机盘（feijipan）Provider。

与蓝奏云优享接口同构，只有 base / 密钥 / 路径前缀不同。
链接形如 https://www.feijipan.com/s/XXXX 与 https://www.feijix.com/s/XXXX。
"""

from __future__ import annotations

from .panshare import FEIJIPAN, PanShareProvider


class FeijipanProvider(PanShareProvider):
    """小飞机盘。"""

    name = "feijipan"
    site = FEIJIPAN
