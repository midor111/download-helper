"""证明 CLI 路由测试能拦住「退回只认百度」的退化。"""
import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "win64/dlhelper/client_factory.py"

original = TARGET.read_text(encoding="utf-8")

# 注入：退回旧行为（只认百度，其余夸克）
broken = original.replace(
    """    try:
        from .ports.provider import ensure_bootstrap, registry

        ensure_bootstrap()
        factory = registry.find(target)
        if factory is not None:
            return factory.create(target, pwd)
    except Exception:
        # 注册表出任何问题都不能让 CLI 整个挂掉：退回夸克至少行为可预期。
        pass
""",
    "    # 注入：退回只认百度\n",
    1,
)
assert broken != original, "注入点没找到"

def run():
    p = subprocess.run(
        ["uv", "run", "pytest", "win64/tests/test_cli_routing.py", "-q"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (p.stdout or "") + (p.stderr or "")
    failed = 0
    for line in out.splitlines():
        t = line.strip().replace(",", " ")
        words = t.split()
        for i, w in enumerate(words):
            if i and w.startswith("failed") and words[i-1].isdigit():
                failed = int(words[i-1])
    return failed, out

print("基线（应全绿）")
f, out = run()
print(f"  failed={f}")
if f:
    print(out[-800:]); raise SystemExit(1)

TARGET.write_text(broken, encoding="utf-8")
try:
    print("注入：只认百度、其余夸克")
    f, out = run()
    print(f"  failed={f}")
    ok = f > 0
    print(f"  [{'OK  ' if ok else 'BAD '}] 注入被拦住" if ok else "  [BAD ] 注入没被拦住")
finally:
    TARGET.write_text(original, encoding="utf-8")

print("恢复后（应全绿）")
f, out = run()
print(f"  failed={f}")
raise SystemExit(0 if f == 0 else 1)
