
"""验证 H5 拿到的 dl-c-* 公开 CDN 地址是否真能下载（Range 探测，不拉全量）。"""
from __future__ import annotations
import sys, json
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

GUEST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
AH = {"User-Agent": API_UA, "Content-Type": "application/json;charset=UTF-8",
      "Referer": "https://pan.quark.cn/", "Origin": "https://pan.quark.cn",
      "Accept": "application/json, text/plain, */*"}
TOKEN="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
SHARE=sys.argv[1] if len(sys.argv)>1 else "https://pan.quark.cn/s/f7227180668d"

with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    pwd_id=SHARE.rstrip("/").split("/")[-1]
    stoken=c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]
    def walk(pdir, depth=0):
        items=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":pdir,
            "force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1",
            "_sort":"file_type:asc,file_name:asc"}).json().get("data",{}).get("list") or []
        for it in items:
            if bool(it.get("dir")) or it.get("file_type")==0:
                if depth<2:
                    r=walk(it["fid"], depth+1)
                    if r: return r
            else: return it
        return None
    f=walk("0")
    fid, ftok, name, size = f["fid"], f.get("share_fid_token"), f["file_name"], int(f.get("size") or 0)
    print(f"文件: {name}  {size/1024/1024/1024:.2f}GB")

h = {"User-Agent": GUEST_UA, "Accept": "application/json, text/plain, */*",
     "Referer": "https://vt.quark.cn/", "Origin": "https://vt.quark.cn", "x-clouddrive-st": "null"}
params = {"fid": fid, "fid_token": ftok, "fr": "h5", "pr": "ucpro", "pwd_id": pwd_id, "stoken": stoken}
with httpx.Client(headers=h, timeout=30, follow_redirects=True) as g:
    j = g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()
url = j["data"]["download_url"]
print("CDN 地址 host:", url.split("/")[2])

# 1) 裸请求 Range
print("\n[1] 裸 Range 请求")
try:
    r = httpx.get(url, headers={"Range": "bytes=0-1023"}, timeout=40, follow_redirects=True)
    print("   status=", r.status_code, "len=", len(r.content), "ctype=", r.headers.get("content-type"))
    print("   content-range=", r.headers.get("content-range"))
    print("   head=", r.content[:16].hex())
except Exception as e:
    print("   异常:", e)

# 2) 带 UA 的 Range
print("\n[2] 带 UA Range 请求")
try:
    r2 = httpx.get(url, headers={"Range": "bytes=0-1023", "User-Agent": GUEST_UA}, timeout=40, follow_redirects=True)
    print("   status=", r2.status_code, "len=", len(r2.content))
    print("   content-range=", r2.headers.get("content-range"))
except Exception as e:
    print("   异常:", e)
