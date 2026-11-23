"""核验：M2 阶段提交的下载任务现在真的完成了，文件是否完整。"""
import hashlib
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

p = Path("_research/dl_test/m2real/夸克网盘使用指南.pdf")
print("路径:", p)
print("存在:", p.exists())
if not p.exists():
    raise SystemExit(1)

data = p.read_bytes()
print("大小:", len(data), "字节")
print("期望: 1028784 字节")
print("magic:", data[:8])
print("sha256:", hashlib.sha256(data).hexdigest()[:32])

size_ok = len(data) == 1028784
magic_ok = data[:5] == b"%PDF-"
print()
print(f"{'✅' if size_ok else '❌'} 大小与分享声明一致")
print(f"{'✅' if magic_ok else '❌'} 是合法 PDF（magic=%PDF-）")

# 对照账本
import json
led = Path("_research/dl_test/m2real/ledger.json")
if led.exists():
    j = json.loads(led.read_text(encoding="utf-8"))
    print("\n账本记录:")
    for k, v in j.items():
        print(f"  {k}: status={v.get('status')} name={v.get('name')} via={v.get('via')}")

raise SystemExit(0 if (size_ok and magic_ok) else 1)
