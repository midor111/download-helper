
from __future__ import annotations
import sys, json, subprocess, time
import httpx
for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch")
API_H = {"User-Agent": UA, "Content-Type": "application/json;charset=UTF-8",
         "Referer": "https://pan.quark.cn/", "Origin": "https://pan.quark.cn",
         "Accept": "application/json, text/plain, */*"}
TOKEN = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DL = "https://drive-pc.quark.cn/1/clouddrive/file/download"
SHARE = "https://pan.quark.cn/s/e7e9d4847ff7"
GHD = r"E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe"

with httpx.Client(headers=API_H, timeout=60, follow_redirects=True) as c:
    pwd_id = SHARE.rstrip("/").split("/")[-1]
    stoken = c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]
    item = c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":"0",
        "force":"0","_page":"1","_size":"50","_fetch_banner":"0","_fetch_share":"1","_fetch_total":"1",
        "_sort":"file_type:asc,updated_at:desc"}).json()["data"]["list"][0]
    body = {"fids":[item["fid"]],"pwd_id":pwd_id,"stoken":stoken}
    if item.get("share_fid_token"): body["fids_token"]=[item["share_fid_token"]]
    link = c.post(DL, params={"pr":"ucpro","fr":"pc"}, json=body).json()["data"][0]["download_url"]
    jar = dict(c.cookies)

cookie_str = "; ".join(f"{k}={v}" for k,v in jar.items())
print("Cookie 长度:", len(cookie_str))
cmd = [GHD, "add", link, "-o", r"_research\dl_test\ghd_out", "-H", f"Cookie: {cookie_str}"]
res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
print("exit:", res.returncode)
print("stdout:", res.stdout[:1200])
print("stderr:", res.stderr[:400])
