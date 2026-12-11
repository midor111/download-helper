"""适配器层：端口的具体实现。

这里的每个子包实现 `ports/` 里的一个协议：
  `netdisk/`   → `Provider`（夸克 / 百度）
  `download/`  → `DownloaderPort`（Ghost Downloader）
  `creds/`     → `CredentialStore`
  `notify/`    → `Notifier`

适配器可以依赖 `core` 和 `ports`，**不能**依赖 `app` / `ui` / `cli`。
"""

from __future__ import annotations
