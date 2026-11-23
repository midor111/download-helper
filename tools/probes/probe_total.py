
"""找总数与结束条件：打印完整响应结构。"""
from __future__ import annotations
import sys, json
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
API_UA=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
AH={"User-Agent":API_UA,"Content-Type":"application/json;charset=UTF-8","Referer":"https://pan.quark.cn/","Origin":"https://pan.quark.cn","Accept":"application/json, text/plain, */*"}
TOKEN="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
share="https://pan.quark.cn/s/2f71bb51c417"
pwd_id=share.rstrip("/").split("/")[-1]

with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    stoken=c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]
    # 走到有 50 项的目录
    lst=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":"0","force":"0","_page":"1","_size":"100","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()["data"]["list"]
    d2=lst[0]["fid"]
    lst=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":d2,"force":"0","_page":"1","_size":"100","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()["data"]["list"]
    d3=lst[0]["fid"]

    j=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":d3,"force":"0","_page":"1","_size":"100","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()
    data=j.get("data") or {}
    print("data keys:", list(data.keys()))
    for k,v in data.items():
        if k=="list":
            print(f"  list: {len(v)} 项")
        else:
            print(f"  {k}: {json.dumps(v, ensure_ascii=False)[:300]}")
    print()
    print("顶层 keys:", list(j.keys()))
    # 深页测试：page=7 会返回什么
    for p in (6,7,8):
        jj=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":d3,"force":"0","_page":str(p),"_size":"100","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()
        n=len((jj.get("data") or {}).get("list") or [])
        print(f"page={p} (_size=100) -> code={jj.get('code')} 返回 {n} 项")
