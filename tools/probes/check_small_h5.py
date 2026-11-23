
from __future__ import annotations
import sys, httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
GUEST_UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
API_UA=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
AH={"User-Agent":API_UA,"Content-Type":"application/json;charset=UTF-8","Referer":"https://pan.quark.cn/","Origin":"https://pan.quark.cn","Accept":"application/json, text/plain, */*"}
share="https://pan.quark.cn/s/e7e9d4847ff7"
pwd_id=share.rstrip("/").split("/")[-1]
with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    stoken=c.post("https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token", params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]
    f=c.get("https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail", params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":"0","force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()["data"]["list"][0]
    h={"User-Agent":GUEST_UA,"Accept":"application/json, text/plain, */*","Referer":"https://vt.quark.cn/","Origin":"https://vt.quark.cn","x-clouddrive-st":"null"}
    params={"fid":f["fid"],"fid_token":f.get("share_fid_token"),"fr":"h5","pr":"ucpro","pwd_id":pwd_id,"stoken":stoken}
    with httpx.Client(headers=h, timeout=25, follow_redirects=True) as g:
        url=g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()["data"]["download_url"]
print("小文件 H5 直链 host:", url.split("/")[2])
r = httpx.get(url, headers={"Range":"bytes=0-2047"}, timeout=40, follow_redirects=True)
print("裸 Range:", r.status_code, "len=", len(r.content), "range=", r.headers.get("content-range"), "ctype=", r.headers.get("content-type"))
print("magic:", r.content[:5])
