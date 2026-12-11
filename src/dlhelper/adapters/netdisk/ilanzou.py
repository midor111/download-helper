"""蓝奏云优享（ilanzou）Provider。

只是 `PanShareProvider` 换一套站点参数：这里不该出现任何接口细节，
否则两家就会开始漂移（复制粘贴的那份一定会）。
"""

from __future__ import annotations

from .panshare import ILANZOU, PanShareProvider


class ILanzouProvider(PanShareProvider):
    """蓝奏云优享，链接形如 https://www.ilanzou.com/s/XXXX。"""

    name = "ilanzou"
    site = ILANZOU
