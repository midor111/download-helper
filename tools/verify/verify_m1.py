"""M1 验收：把 CLI 取到的直链做 Range 探测，证明真的可下载。"""
from __future__ import annotations

import sys

import httpx

from dlhelper.quark import QuarkClient

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CASES = [
    ("https://pan.quark.cn/s/18d3d2c6c007", 3, "大文件 mkv"),
    ("https://pan.quark.cn/s/e7e9d4847ff7", 0, "小文件 pdf"),
]

ok = 0
for share, index, label in CASES:
    with QuarkClient(share) as client:
        tree = client.list_files()
        target = tree.files[index]
        link = client.get_direct_link(target)
        headers = client.download_headers(link)
        headers["Range"] = "bytes=0-2047"
        response = httpx.get(link.url, headers=headers, timeout=40, follow_redirects=True)
        good = response.status_code in (200, 206) and len(response.content) >= 2048
        ok += 1 if good else 0
        print(
            f"[{label}] {target.name[:44]:46s} "
            f"{target.size_text:>9s} via={link.via:8s} "
            f"HTTP={response.status_code} range={response.headers.get('content-range')}"
        )
        print(f"          magic={response.content[:8]!r}")

print(f"\n结果: {ok}/{len(CASES)} 通过")
raise SystemExit(0 if ok == len(CASES) else 1)
