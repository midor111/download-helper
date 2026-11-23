
"""公开 CDN 直链 + ghd probe 验证：大型文件（3.66GB）能否被下载器接住。"""
from __future__ import annotations
import sys, subprocess, json
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

GHD = r"E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe"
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
    items=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":"0",
        "force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1",
        "_sort":"file_type:asc,file_name:asc"}).json().get("data",{}).get("list") or []
    def pick(its, d=0):
        for it in its:
            if bool(it.get("dir")) or it.get("file_type")==0:
                if d<2:
                    sub=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,
                        "pdir_fid":it["fid"],"force":"0","_page":"1","_size":"50","_fetch_banner":"0",
                        "_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json().get("data",{}).get("list") or []
                    r=pick(sub,d+1)
                    if r: return r
            else: return it
        return None
    f=pick(items)
    h = {"User-Agent": GUEST_UA, "Accept":"application/json, text/plain, */*",
         "Referer":"https://vt.quark.cn/","Origin":"https://vt.quark.cn","x-clouddrive-st":"null"}
    params={"fid":f["fid"],"fid_token":f.get("share_fid_token"),"fr":"h5","pr":"ucpro","pwd_id":pwd_id,"stoken":stoken}
    with httpx.Client(headers=h, timeout=30, follow_redirects=True) as g:
        url=g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()["data"]["download_url"]

print("直链 host:", url.split("/")[2], "len:", len(url))
res = subprocess.run([GHD,"probe",url], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
print("probe exit:", res.returncode)
print("probe out:", res.stdout[:800])
