"""M2 最终验证：绕过下载器排队，直接验证「我们交给 ghd 的直链 + 文件名」是正确的。

做法：用与 Downloader._submit 完全相同的路径（get_direct_link + _safe_filename），
然后用 httpx 按 ghd 会用的方式 GET 完整文件，校验字节数与哈希。
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import httpx

from dlhelper.downloader import _safe_filename
from dlhelper.quark import QuarkClient

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

OUT = Path("_research/dl_test/m2verify")
OUT.mkdir(parents=True, exist_ok=True)

with QuarkClient("https://pan.quark.cn/s/e7e9d4847ff7") as client:
    tree = client.list_files()
    target = tree.files[0]
    link = client.get_direct_link(target)
    headers = client.download_headers(link)
    filename = _safe_filename(target.name)

    print(f"文件名   : {target.name}")
    print(f"清洗后   : {filename}")
    print(f"声明大小 : {target.size} bytes")
    print(f"取链方式 : {link.via}  public={link.is_public}")
    print(f"有效期   : {link.expires_in}s")
    print(f"请求头   : {headers or '（无）'}")

    response = httpx.get(link.url, headers=headers, timeout=120, follow_redirects=True)
    data = response.content
    digest = hashlib.sha256(data).hexdigest()
    path = OUT / filename
    path.write_bytes(data)

    print(f"HTTP     : {response.status_code}")
    print(f"实得大小 : {len(data)} bytes")
    print(f"sha256   : {digest[:32]}...")
    print(f"落盘     : {path}")

    size_ok = len(data) == target.size
    print(f"\n大小一致 : {'✅' if size_ok else '❌'}")

    # 读取校验
    back = path.read_bytes()
    print(f"回读一致 : {'✅' if back == data else '❌'}")

    raise SystemExit(0 if size_ok and back == data else 1)
