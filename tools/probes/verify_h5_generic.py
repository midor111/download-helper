
"""通用验证器：对任意夸克分享，自动选一个 >10MiB 文件，尝试所有 H5 路径，Range 探测能否下载。

用法: uv run python tools/verify_h5_generic.py <share_url> [type_filter]
type_filter: 可选，如 rar / zip / 7z / mkv / mp4，用于挑特定类型
"""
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
TOKEN = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DL = "https://drive-pc.quark.cn/1/clouddrive/file/download"

def human(n):
    n = int(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB": return f"{n:.2f}{u}"
        n /= 1024

share = sys.argv[1]
wanted = sys.argv[2].lower() if len(sys.argv) > 2 else ""
pwd_id = share.rstrip("/").split("/")[-1]

with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    tj = c.post(TOKEN, params={"pr": "ucpro", "fr": "pc"}, json={"pwd_id": pwd_id, "passcode": ""}).json()
    if tj.get("code") != 0:
        print("token 失败:", tj.get("code"), tj.get("message")); raise SystemExit(1)
    stoken = tj["data"]["stoken"]
    files = []
    def walk(pdir, depth=0, path=""):
        if depth > 3 or len(files) > 200: return
        j = c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":pdir,
            "force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1",
            "_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()
        for it in (j.get("data", {}) or {}).get("list") or []:
            if bool(it.get("dir")) or it.get("file_type") == 0:
                walk(it["fid"], depth + 1, path + "/" + it.get("file_name", ""))
            else:
                files.append(it)
    walk("0")
    print(f"共 {len(files)} 个文件; 分享标题: {tj['data'].get('title')}")
    ext_count = {}
    for f in files:
        ext = f.get("file_name","").split(".")[-1].lower() if "." in f.get("file_name","") else "?"
        ext_count[ext] = ext_count.get(ext, 0) + 1
    print("类型分布:", dict(sorted(ext_count.items(), key=lambda x: -x[1])[:10]))

    big = [f for f in files if int(f.get("size") or 0) > 10 * 1024 * 1024]
    print(f">10MiB 文件: {len(big)} 个")
    if wanted:
        big = [f for f in big if wanted in f.get("file_name", "").lower()]
        print(f"过滤 '{wanted}': {len(big)} 个")
    if not big:
        print("没有 >10MiB 的目标文件"); raise SystemExit(0)

    for f in big[:3]:
        name, size = f["file_name"], int(f["size"] or 0)
        print("")
        print(f"测试: {name}  {human(size)}")
        fid, ftok = f["fid"], f.get("share_fid_token")

        # 路线1: 普通 file/download
        body = {"fids": [fid], "pwd_id": pwd_id, "stoken": stoken}
        if ftok: body["fids_token"] = [ftok]
        j = c.post(DL, params={"pr":"ucpro","fr":"pc"}, json=body).json()
        print(f"  [file/download] code={j.get('code')} {str(j.get('message'))[:60]}")

        # 路线2: rich_text 预览
        h = {"User-Agent": GUEST_UA, "Accept": "application/json, text/plain, */*",
             "Referer": "https://vt.quark.cn/", "Origin": "https://vt.quark.cn", "x-clouddrive-st": "null"}
        params = {"fid": fid, "fid_token": ftok, "fr": "h5", "pr": "ucpro", "pwd_id": pwd_id, "stoken": stoken}
        got = None
        try:
            with httpx.Client(headers=h, timeout=25, follow_redirects=True) as g:
                jr = g.get("https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview", params=params).json()
            d = jr.get("data") or {}
            print(f"  [rich_text] code={jr.get('code')} url_host={(d.get('download_url') or '').split('/')[2] if d.get('download_url') else '-'}")
            if d.get("download_url"): got = d["download_url"]
        except Exception as e:
            print("  [rich_text] 异常", e)

        # 路线3: video 预览
        if not got:
            for base, fr, site in [("https://drive.quark.cn/1/clouddrive","h5","https://vt.quark.cn"),
                                   ("https://drive.quark.cn/1/clouddrive","pc","https://pan.quark.cn"),
                                   ("https://drive-h.quark.cn/1/clouddrive","h5","https://pan.quark.cn")]:
                hh = dict(h); hh["Referer"] = site + "/"; hh["Origin"] = site
                pp = dict(params); pp["fr"] = fr
                pp["resolution"] = "low,normal,high,super,2k,4k"
                pp["supports"] = "fmp4,m3u8,dolby_vision"
                try:
                    with httpx.Client(headers=hh, timeout=25, follow_redirects=True) as g:
                        jv = g.get(base + "/share/sharepage/video/preview", params=pp).json()
                    d = jv.get("data") or {}
                    vl = d.get("video_list") or []
                    cand = ""
                    for v in vl:
                        u = (v.get("video_info") or {}).get("url") or v.get("url") or ""
                        if "dl-c-" in u and ".m3u8" not in u:
                            cand = u; break
                    print(f"  [video {fr}] code={jv.get('code')} video_list={len(vl)} cand={'yes' if cand else 'no'}")
                    if cand: got = cand; break
                except Exception as e:
                    print(f"  [video {fr}] 异常 {e}")

        if got:
            print(f"  → 拿到地址, 进行 Range 探测")
            try:
                r = httpx.get(got, headers={"Range": "bytes=0-1023"}, timeout=40, follow_redirects=True)
                print(f"     status={r.status_code} range={r.headers.get('content-range')} ctype={r.headers.get('content-type')}")
                if r.status_code in (200, 206) and len(r.content) >= 1024:
                    print(f"     ✅ 可下载")
                else:
                    print(f"     ❌ 不可下载 head={r.content[:80]}")
            except Exception as e:
                print("     Range 异常:", e)
        else:
            print("  ❌ 所有 H5 路径都没拿到地址")
