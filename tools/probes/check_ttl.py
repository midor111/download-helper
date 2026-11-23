
"""验证公开 CDN 直链的时效性：解析 auth_key 的时间戳，判断有效期。"""
from __future__ import annotations
import sys, time, json
from urllib.parse import urlparse, parse_qs
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

GUEST_UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
API_UA=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
AH={"User-Agent":API_UA,"Content-Type":"application/json;charset=UTF-8","Referer":"https://pan.quark.cn/","Origin":"https://pan.quark.cn","Accept":"application/json, text/plain, */*"}
TOKEN="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
share="https://pan.quark.cn/s/f7227180668d"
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
            if bool(it.get("dir")) or it.get("file_type")==0: walk(it["fid"],d+1)
            else: files.append(it)
    walk("0")
    f=files[0]
    h={"User-Agent":GUEST_UA,"Accept":"application/json, text/plain, */*","Referer":"https://vt.quark.cn/","Origin":"https://vt.quark.cn","x-clouddrive-st":"null"}
    params={"fid":f["fid"],"fid_token":f.get("share_fid_token"),"fr":"h5","pr":"ucpro","pwd_id":pwd_id,"stoken":stoken}
    with httpx.Client(headers=h, timeout=25, follow_redirects=True) as g:
        url=g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()["data"]["download_url"]

q=parse_qs(urlparse(url).query)
print("文件:", f["file_name"], f"{int(f['size'])/1024/1024/1024:.2f}GB")
print("query keys:", list(q.keys()))
for k in ("auth_key","sp","token","abt","filename"):
    if k in q: print(f"  {k} = {str(q[k][0])[:110]}")
now=int(time.time())
ak=q.get("auth_key",[""])[0]
parts=ak.split("-")
if len(parts)>=4:
    issued, size, ttl = int(parts[0]), parts[1], int(parts[2])
    print()
    print(f"auth_key 签发时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(issued))}")
    print(f"当前时间        : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))}")
    print(f"有效期 ttl      : {ttl} 秒 = {ttl/3600:.1f} 小时")
    exp = issued + ttl
    print(f"过期时间        : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(exp))}")
    print(f"剩余            : {(exp-now)/3600:.2f} 小时")
    print(f"已过去          : {(now-issued)/60:.2f} 分钟")
