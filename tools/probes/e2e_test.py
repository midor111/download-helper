
"""端到端验证：同一会话内取直链并下载，确认访客直链是否必须同会话 Cookie。"""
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
H = {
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
OUT = r"_research\dl_test\guide_session.pdf"

with httpx.Client(headers=H, timeout=60, follow_redirects=True) as c:
    pwd_id = SHARE.rstrip("/").split("/")[-1]
    tj = c.post(TOKEN, params={"pr": "ucpro", "fr": "pc"}, json={"pwd_id": pwd_id, "passcode": ""}).json()
    stoken = tj["data"]["stoken"]
    print("[1] stoken ok; cookies:", dict(c.cookies))

    dj = c.get(DETAIL, params={
        "pr": "ucpro", "fr": "pc", "pwd_id": pwd_id, "stoken": stoken, "pdir_fid": "0",
        "force": "0", "_page": "1", "_size": "50", "_fetch_banner": "0",
        "_fetch_share": "1", "_fetch_total": "1", "_sort": "file_type:asc,updated_at:desc",
    }).json()
    item = dj["data"]["list"][0]
    print("[2] file:", item["file_name"], item["size"])

    body = {"fids": [item["fid"]], "pwd_id": pwd_id, "stoken": stoken}
    if item.get("share_fid_token"):
        body["fids_token"] = [item["share_fid_token"]]
    res = c.post(DL, params={"pr": "ucpro", "fr": "pc"}, json=body).json()
    link = res["data"][0]["download_url"]
    print("[3] direct link ok, len:", len(link))
    print("[3] cookies now:", dict(c.cookies))

    r = c.get(link)
    print("[4] download status:", r.status_code, "len:", len(r.content), "ctype:", r.headers.get("content-type"))
    if r.status_code == 200 and len(r.content) > 10000:
        with open(OUT, "wb") as f:
            f.write(r.content)
        print("    saved ->", OUT, len(r.content), "bytes")
    else:
        print("    body head:", r.content[:200])
