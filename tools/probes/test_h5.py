
"""验证非会员大文件是否可走 H5 预览拿到公开 CDN 地址（>10MiB 分支）。"""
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
            else:
                return it
        return None
    f=walk("0")
    if not f: print("无文件"); raise SystemExit(0)
    size=int(f.get("size") or 0)
    print(f"文件: {f['file_name']}  {size/1024/1024/1024:.2f}GB  >10MiB={size>10*1024*1024}")
    fid, ftok = f["fid"], f.get("share_fid_token")

def try_preview(base, fr, site, path, video):
    url = base + path
    h = {"User-Agent": GUEST_UA, "Accept": "application/json, text/plain, */*",
         "Referer": site + "/", "Origin": site, "x-clouddrive-st": "null"}
    params = {"fid": fid, "fid_token": ftok, "fr": fr, "pr": "ucpro", "pwd_id": pwd_id, "stoken": stoken}
    if video:
        params["resolution"] = "low,normal,high,super,2k,4k"
        params["supports"] = "fmp4,m3u8,dolby_vision"
    try:
        with httpx.Client(headers=h, timeout=20, follow_redirects=True) as g:
            r = g.get(url, params=params)
        print(f"  [{path} fr={fr}] HTTP {r.status_code}")
        if "html" in (r.headers.get("content-type","").lower()):
            print("    返回 HTML"); return None
        j = r.json()
        print("    code=", j.get("code"), "msg=", str(j.get("message"))[:120])
        d = j.get("data") or {}
        print("    data keys=", list(d.keys())[:10])
        if d.get("download_url"):
            print("    download_url=", d["download_url"][:110])
        for k in ("video_list",):
            if d.get(k):
                print(f"    {k} 数量=", len(d[k]))
                for v in d[k][:3]:
                    vi = v.get("video_info") or {}
                    print("      url=", str(vi.get("url") or v.get("url"))[:110], "w=", vi.get("width"))
        return d
    except Exception as e:
        print(f"  [{path}] 异常 {e}")
        return None

print("--- rich_text 预览 ---")
try_preview("https://drive.quark.cn/1/clouddrive","h5","https://vt.quark.cn","/share/sharepage/rich_text/preview",False)
print("--- video 预览 ---")
for base,fr,site in [("https://drive.quark.cn/1/clouddrive","h5","https://vt.quark.cn"),
                     ("https://drive.quark.cn/1/clouddrive","pc","https://pan.quark.cn"),
                     ("https://drive-h.quark.cn/1/clouddrive","h5","https://pan.quark.cn")]:
    d = try_preview(base,fr,site,"/share/sharepage/video/preview",True)
    if d: break
