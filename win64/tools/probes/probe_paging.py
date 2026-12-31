
"""验证分页：_size 上限、metadata 结构、_page 翻页是否有效。"""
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
share=sys.argv[1] if len(sys.argv)>1 else "https://pan.quark.cn/s/2f71bb51c417"
pwd_id=share.rstrip("/").split("/")[-1]

def probe(c, stoken, pdir, size, page):
    j=c.get(DETAIL, params={"pr":"ucpro","fr":"pc","pwd_id":pwd_id,"stoken":stoken,"pdir_fid":pdir,
        "force":"0","_page":str(page),"_size":str(size),"_fetch_banner":"0","_fetch_share":"1",
        "_fetch_total":"1","_sort":"file_type:asc,file_name:asc"}).json()
    d=(j.get("data") or {})
    lst=d.get("list") or []
    return j.get("code"), len(lst), d.get("metadata"), lst

with httpx.Client(headers=AH, timeout=60, follow_redirects=True) as c:
    stoken=c.post(TOKEN, params={"pr":"ucpro","fr":"pc"}, json={"pwd_id":pwd_id,"passcode":""}).json()["data"]["stoken"]

    # 找到那个有 50 项的目录
    code,n,meta,lst=probe(c,stoken,"0",50,1)
    print("root:", n, "items; metadata=", json.dumps(meta, ensure_ascii=False)[:300])
    target=None
    for it in lst:
        if bool(it.get("dir")) or it.get("file_type")==0:
            code2,n2,meta2,lst2=probe(c,stoken,it["fid"],50,1)
            for it2 in lst2:
                if bool(it2.get("dir")) or it2.get("file_type")==0:
                    code3,n3,meta3,lst3=probe(c,stoken,it2["fid"],50,1)
                    print(f"depth2 dir={it2.get('file_name')}: {n3} items, metadata=", json.dumps(meta3, ensure_ascii=False)[:200])
                    if n3>=50: target=it2["fid"]
    if not target:
        print("没找到 50 项目录，用 root 测试"); target="0"

    print("\n=== size 上限测试 (pdir=", target, ") ===")
    for sz in (50,100,200,500,1000):
        code,n,meta,lst=probe(c,stoken,target,sz,1)
        total=(meta or {}).get("_total")
        print(f"_size={sz:5d} -> code={code} 返回 {n:3d} 项  _total={total}")

    print("\n=== 翻页测试 (_size=50) ===")
    seen=set(); p=1
    while p<=6:
        code,n,meta,lst=probe(c,stoken,target,50,p)
        ids=[x.get("fid") for x in lst]
        new=len([i for i in ids if i not in seen])
        seen.update(ids)
        print(f"page={p} -> {n:3d} 项, 新增 {new:3d}, 累计唯一 {len(seen)}")
        if n<50: break
        p+=1
