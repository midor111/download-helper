
"""二分验证：找出访客直链 412 的真正原因。

依次尝试：
 A. 完全裸请求（无 UA/Referer/Cookie）
 B. 只带 UA + Referer
 C. 只带 __sdid + __pugs（无 UA/Referer）
 D. 带全部
"""
from __future__ import annotations

import sys
import httpx

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
API_H = {
    "User-Agent": UA,
    "Content-Type": "application/json;charset=UTF-8",
    "Referer": "https://pan.quark.cn/",
    "Origin": "https://pan.quark.cn",
    "Accept": "application/json, text/plain, */*",
}
TOKEN = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DL = "https://drive-pc.quark.cn/1/clouddrive/file/download"
SHARE = "https://pan.quark.cn/s/e7e9d4847ff7"

with httpx.Client(headers=API_H, timeout=60, follow_redirects=True) as c:
    pwd_id = SHARE.rstrip("/").split("/")[-1]
    stoken = c.post(TOKEN, params={"pr": "ucpro", "fr": "pc"},
                    json={"pwd_id": pwd_id, "passcode": ""}).json()["data"]["stoken"]
    item = c.get(DETAIL, params={
        "pr": "ucpro", "fr": "pc", "pwd_id": pwd_id, "stoken": stoken, "pdir_fid": "0",
        "force": "0", "_page": "1", "_size": "50", "_fetch_banner": "0",
        "_fetch_share": "1", "_fetch_total": "1", "_sort": "file_type:asc,updated_at:desc",
    }).json()["data"]["list"][0]
    body = {"fids": [item["fid"]], "pwd_id": pwd_id, "stoken": stoken}
    if item.get("share_fid_token"):
        body["fids_token"] = [item["share_fid_token"]]
    link = c.post(DL, params={"pr": "ucpro", "fr": "pc"}, json=body).json()["data"][0]["download_url"]
    jar = dict(c.cookies)

print("获得直链，会话 cookies:", list(jar.keys()))
print("文件:", item["file_name"], item["size"], "bytes")
print("-" * 60)

cookie_str = "; ".join(f"{k}={v}" for k, v in jar.items())
cases = [
    ("A 裸请求", {}),
    ("B 仅 UA+Referer", {"User-Agent": UA, "Referer": "https://pan.quark.cn/"}),
    ("C 仅 Cookie", {"Cookie": cookie_str}),
    ("D 全套", {"User-Agent": UA, "Referer": "https://pan.quark.cn/", "Cookie": cookie_str}),
]

with httpx.Client(timeout=60, follow_redirects=True) as c2:
    for name, hdr in cases:
        try:
            r = c2.get(link, headers=hdr)
            ok = "✅" if r.status_code == 200 and len(r.content) > 10000 else "❌"
            print(f"{ok} {name:16s} status={r.status_code} len={len(r.content)}")
        except Exception as e:
            print(f"❌ {name:16s} 异常: {e}")
