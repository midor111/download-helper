
"""诊断：rich_text/preview 对同一分享内不同大小/类型的文件返回什么。"""
from __future__ import annotations
import sys, json
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

GUEST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
AH = {"User-Agent": API_UA, "Content-Type": "application/json;charset=UTF-8",
      "Referer": "https://pan.quark.cn/", "Origin": "https://pan.quark.cn", "Accept": "application/json, text/plain, */*"}
TOKEN="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
share=sys.argv[1]
pwd_id=share.rstrip("/").split("/")[-1]

with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    stoken=c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]
    files=[]
    def walk(pdir,d=0):
        if d>3: return
        j=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":pdir,
            "force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1",
            "_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()
        for it in (j.get("data") or {}).get("list") or []:
            if bool(it.get("dir")) or it.get("file_type")==0: walk(it["fid"], d+1)
            else: files.append(it)
    walk("0")

h={"User-Agent":GUEST_UA,"Accept":"application/json, text/plain, */*",
   "Referer":"https://vt.quark.cn/","Origin":"https://vt.quark.cn","x-clouddrive-st":"null"}
print(f"{'文件':52s} {'大小':>10s}  {'rich_text':>10s}  data字段")
for f in files[:8]:
    params={"fid":f["fid"],"fid_token":f.get("share_fid_token"),"fr":"h5","pr":"ucpro","pwd_id":pwd_id,"stoken":stoken}
    with httpx.Client(headers=h, timeout=25, follow_redirects=True) as g:
        j=g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()
    d=j.get("data") or {}
    size=int(f.get("size") or 0)
    nm=f["file_name"][:50]
    print(f"{nm:52s} {size/1024/1024:9.1f}M  code={j.get('code'):>3}  keys={list(d.keys())}")
