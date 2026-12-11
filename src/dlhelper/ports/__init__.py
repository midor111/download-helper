"""端口层：定义「系统需要什么能力」，不关心谁来实现。

这里是 Ports & Adapters（六边形架构）的「端口」。
每个 Protocol 描述一类能力，具体实现放在 `adapters/`。

为什么要这一层：
现在的 `downloader.py` 直接 `from .quark import QuarkClient`——
调度逻辑和「夸克怎么取直链」这个细节焊死了。想换网盘就得改调度层。
有了端口，调度层只认 `Provider` 协议，加网盘 = 新增一个 adapter + 注册。

参考 yt-dlp 的 `InfoExtractor`：`_VALID_URL` 正则 + `suitable()` 判断，
被 1000+ 站点验证过的插件式解析器范式。
"""

from .provider import Provider, ProviderRegistry, registry
from .downloader import DownloaderPort
from .credentials import CredentialStore
from .notifier import Notifier

__all__ = [
    "Provider",
    "ProviderRegistry",
    "registry",
    "DownloaderPort",
    "CredentialStore",
    "Notifier",
]
