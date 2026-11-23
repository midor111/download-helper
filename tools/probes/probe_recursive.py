
"""递归探测：进入子目录，找到文件，并测试 >10MiB 文件能否拿到直链。"""
from __future__ import annotations
import sys, json
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
H = {"User-Agent": UA, "Content-Type": "application/json;charset=UTF-8",
     "Referer": "https://pan.quark.cn/", "Origin": "https://pan.quark.cn",
     "Accept": "application/json, text/plain, */*"}
TOKEN="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL="https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DL="https://drive-pc.quark.cn/1/clouddrive/file/download"
SHARE=sys.argv[1] if len(sys.argv)>1 else "https://pan.quark.cn/s/2f71bb51c417"
MAX_DEPTH=3

def human(n):
    n=int(n or 0)
    for u in ("B","KB","MB","GB","TB"):
        if n<1024 or u=="TB": return f"{n:.2f}{u}"
        n/=1024

def listdir(c, pwd_id, stoken, pdir):
    r=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,
        "pdir_fid":pdir,"force":"0","_page":"1","_size":"50","_fetch_banner":"0",
        "_fetch_share":"1","_fetch_total":"1","_sort":"file_type:asc,file_name:asc"})
    j=r.json()
    if j.get("code")!=0:
        print("   listdir fail:", j.get("code"), j.get("message")); return [], None
    d=j.get("data") or {}
    return d.get("list") or [], (d.get("metadata") or {}).get("_total")

with httpx.Client(headers=H, timeout=60, follow_redirects=True) as c:
    pwd_id=SHARE.rstrip("/").split("/")[-1]
    tj=c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()
    stoken=tj["data"]["stoken"]
    print("分享标题:", tj["data"].get("title"))
    found=[]
    def walk(pdir, depth, path):
        if depth>MAX_DEPTH or len(found)>=8: return
        items,total=listdir(c,pwd_id,stoken,pdir)
        print(f"{'  '*depth}[depth={depth}] {path} -> {len(items)} 项 (total={total})")
        for it in items:
            name=it.get("file_name","")
            is_dir=bool(it.get("dir")) or it.get("file_type")==0
            if is_dir:
                walk(it["fid"], depth+1, path+"/"+name)
            else:
                size=int(it.get("size") or 0)
                print(f"{'  '*depth}  文件 {name}  {human(size)}")
                found.append(it)
            if len(found)>=8: return
    walk("0",0,"")
    if not found:
        print("没找到文件"); raise SystemExit(0)
    # 选最大的那个测直链
    target=max(found, key=lambda x:int(x.get("size") or 0))
    size=int(target.get("size") or 0)
    print("="*60)
    print(f"测试目标: {target['file_name']}  {human(size)}  (>10MiB? {size>10*1024*1024})")
    body={"fids":[target["fid"]],"pwd_id":pwd_id,"stoken":stoken}
    if target.get("share_fid_token"): body["fids_token"]=[target["share_fid_token"]]
    j=c.post(DL, params={"pr":"ucpro","fr":"pc"}, json=body).json()
    print("file/download code=", j.get("code"), "message=", j.get("message"))
    data=j.get("data")
    if j.get("code")==0 and isinstance(data,list) and data:
        link=data[0].get("download_url","")
        print("拿到直链, host=", ([u for u in [link]][0].split("/")[2] if link else ""))
        r=c.get(link)
        print("直链下载 status=", r.status_code, "len=", len(r.content))
        if r.status_code==200:
            print("✅ 大文件可下载（同一会话内）")
        else:
            print("❌ 大文件被拒，body head:", r.content[:150])
    else:
        print("❌ 直链失败:", json.dumps(j, ensure_ascii=False)[:400])
