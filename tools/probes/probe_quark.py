
"""夸克分享链接解析探针：验证原始链接能走到哪一步。

用法：
    uv run tools/probe_quark.py "https://pan.quark.cn/s/xxxx" [提取码] [--cookie "k=v; k2=v2"]

输出每一步的 HTTP code / 业务 code / 结论，最后给出可用直链（若有）。
不做转存，不做删除，纯只读探测。
"""
from __future__ import annotations

import json
import sys
import time
from typing import Any

import httpx

# PowerShell 默认 GBK 控制台，强制 UTF-8 输出，避免中文与 emoji 乱码
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) quark-cloud-drive/2.5.20 Chrome/100.0.4896.160 "
    "Electron/18.3.5.4-b478491100 Safari/537.36 Channel/pckk_other_ch"
)
BASE_HEADERS = {
    "User-Agent": UA,
    "Content-Type": "application/json;charset=UTF-8",
    "Referer": "https://pan.quark.cn/",
    "Origin": "https://pan.quark.cn",
    "Accept": "application/json, text/plain, */*",
}
TOKEN_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
DOWNLOAD_URL = "https://drive-pc.quark.cn/1/clouddrive/file/download"
MEMBER_URL = (
    "https://drive-pc.quark.cn/1/clouddrive/member"
    "?pr=ucpro&fr=pc&fetch_subscribe=true&_ch=home&fetch_identity=true"
)
NORMAL_MAX = 10 * 1024 * 1024


def share_key(url: str) -> str:
    tail = url.rstrip("/").split("/")[-1]
    return tail.split("?")[0]


def human(n: Any) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.2f}{unit}"
        n /= 1024
    return str(n)


def brief(obj: Any, limit: int = 700) -> str:
    text = json.dumps(obj, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + " ...(截断)"


def main() -> int:
    args = [a for a in sys.argv[1:]]
    cookie = ""
    if "--cookie" in args:
        i = args.index("--cookie")
        cookie = args[i + 1] if i + 1 < len(args) else ""
        del args[i : i + 2]
    if not args:
        print(__doc__)
        return 2
    url = args[0]
    pwd = args[1] if len(args) > 1 else ""

    headers = dict(BASE_HEADERS)
    if cookie:
        headers["Cookie"] = cookie

    pwd_id = share_key(url)
    print(f"[输入] 分享链接: {url}")
    print(f"[输入] pwd_id  : {pwd_id}")
    print(f"[输入] 提取码  : {pwd or '(无)'}")
    print(f"[输入] Cookie  : {'已提供(%d 字符)' % len(cookie) if cookie else '无（访客模式）'}")
    print("-" * 72)

    with httpx.Client(headers=headers, timeout=30, follow_redirects=False) as c:
        # 1) token
        r = c.post(TOKEN_URL, params={"pr": "ucpro", "fr": "pc"},
                   json={"pwd_id": pwd_id, "passcode": pwd})
        print(f"[1] token  HTTP {r.status_code}")
        try:
            tj = r.json()
        except Exception:
            print("   非 JSON 响应:", r.text[:200])
            return 1
        print("   ", brief(tj, 400))
        if tj.get("code") != 0:
            print("=> 结论：拿不到 stoken，链接失效/需要提取码/需要登录")
            return 1
        stoken = (tj.get("data") or {}).get("stoken")
        title = (tj.get("data") or {}).get("title")
        print(f"    stoken={stoken}")
        print(f"    分享标题={title}")
        print("-" * 72)

        # 2) detail
        r = c.get(DETAIL_URL, params={
            "pr": "ucpro", "fr": "pc", "pwd_id": pwd_id, "stoken": stoken,
            "pdir_fid": "0", "force": "0", "_page": "1", "_size": "50",
            "_fetch_banner": "0", "_fetch_share": "1", "_fetch_total": "1",
            "_sort": "file_type:asc,updated_at:desc",
        })
        print(f"[2] detail HTTP {r.status_code}")
        dj = r.json()
        if dj.get("code") != 0:
            print("   ", brief(dj, 400))
            print("=> 结论：列目录失败")
            return 1
        data = dj.get("data") or {}
        items = data.get("list") or []
        total = (data.get("metadata") or {}).get("_total")
        print(f"    本页 {len(items)} 项，_total={total}")
        files = []
        for it in items[:20]:
            is_dir = bool(it.get("dir")) or it.get("file_type") == 0
            kind = "目录" if is_dir else "文件"
            print(f"    - [{kind}] {it.get('file_name')}  {human(it.get('size'))}  fid={it.get('fid')}")
            if not is_dir:
                files.append(it)
        if not files and items:
            print("    根目录没有文件，只有文件夹 —— 真实场景需要继续进子目录")
        print("-" * 72)

        # 3) membership
        r = c.get(MEMBER_URL)
        mj = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        mdata = (mj.get("data") or {}) if isinstance(mj, dict) else {}
        mtype = mdata.get("member_type")
        exp_at = mdata.get("exp_at")
        print(f"[3] member HTTP {r.status_code}  member_type={mtype} exp_at={exp_at}")
        print("-" * 72)

        # 4) share direct link
        if not files:
            print("=> 无文件可测直链，结束")
            return 0
        target = files[0]
        body = {"fids": [target["fid"]], "pwd_id": pwd_id, "stoken": stoken}
        if target.get("share_fid_token"):
            body["fids_token"] = [target["share_fid_token"]]
        r = c.post(DOWNLOAD_URL, params={"pr": "ucpro", "fr": "pc"}, json=body)
        print(f"[4] file/download HTTP {r.status_code}  (文件: {target.get('file_name')}, {human(target.get('size'))})")
        dl = r.json()
        print("   ", brief(dl, 600))
        code = dl.get("code")
        payload = dl.get("data")
        first = payload[0] if isinstance(payload, list) and payload else None
        if code == 0 and first and first.get("download_url"):
            link = first["download_url"]
            print("=> 结论：✅ 原始分享链接可直接拿到直链，无需转存")
            print("    直链前 120 字符:", link[:120])
            print("    直链长度:", len(link))
            with open("_research/last_direct_link.txt", "w", encoding="utf-8") as f:
                f.write(link)
            print("    完整直链已写入 _research/last_direct_link.txt")
            return 0
        print(f"=> 结论：❌ 分享直链失败 code={code} message={dl.get('message')}")
        if code in (23018,) or "size limit" in str(dl.get("message", "")):
            print("    → 属于大文件限制，需走 H5 兜底或转存")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
