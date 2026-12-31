"""证明新增网盘的回归测试真的会失败（prove-it）。

AGENTS.md 的规则：新增回归测试必须证明它会失败——注入 bug → FAILED →
恢复 → PASSED。只跑一次 PASSED 证明不了任何事：断言可能根本没命中。

这个脚本本身也踩过一个坑，值得记下来：
第一版里「去掉 ilanzou 的 exclude」这条注入**没有让任何测试失败**。
原因是 `extract_from_text` 用的是「区间先到先得」，优享排在前面、
区间已被占用，所以即使 exclude 是空的也只会产出一条结果。
→ 说明那条用例并没在验证 exclude，于是补了
  `test_lanzou_spec_exclude_rule_is_actually_configured` 直接问 spec。

用法：uv run python win64/tools/verify/prove_netdisks.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[3]
SIGNING = ROOT / "shared/dlhelper/core/signing.py"
NETDISKS = ROOT / "shared/dlhelper/core/netdisks.py"

# 要注入的片段用**从文件里现取**的方式定位，而不是在脚本里手抄一遍转义：
# 手抄正则里的反斜杠，抄一次错一次（这一版之前就抄错过两轮）。
def locate(path: Path, anchor: str, *, occurrence: int = 0) -> str:
    """按锚点找到含有它的那一行原文。"""
    matches = [ln for ln in path.read_text(encoding="utf-8").splitlines() if anchor in ln]
    if len(matches) <= occurrence:
        return ""
    return matches[occurrence]


def run(cmd: list[str]) -> str:
    proc = subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    return (proc.stdout or "") + (proc.stderr or "")


def pytest_count(output: str) -> tuple[int, int]:
    """从 pytest 汇总行里取 (failed, passed)。"""
    failed = passed = 0
    for line in output.splitlines():
        text = line.strip().replace(",", " ")
        if "passed" not in text and "failed" not in text:
            continue
        words = text.split()
        for i, word in enumerate(words):
            if not i:
                continue
            if word.startswith("failed") and words[i - 1].isdigit():
                failed = int(words[i - 1])
            if word.startswith("passed") and words[i - 1].isdigit():
                passed = int(words[i - 1])
    return failed, passed


def check(name: str, path: Path, original: str, broken: str) -> bool:
    """注入 → 跑测试 → 恢复。原样返回「注入确实被拦住」。"""
    text = path.read_text(encoding="utf-8")
    if not original or original not in text:
        print(f"[SKIP] {name}: 定位失败（{original!r}）")
        return False

    path.write_text(text.replace(original, broken, 1), encoding="utf-8")
    try:
        out = run(["uv", "run", "pytest", "win64/tests/test_netdisks.py",
                   "win64/tests/test_provider_ports.py", "-q"])
        failed, passed = pytest_count(out)
        ok = failed > 0
        print(f"[{'OK  ' if ok else 'BAD '}] {name}: failed={failed} passed={passed}")
        if not ok:
            print(out[-1000:])
        return ok
    finally:
        path.write_text(text, encoding="utf-8")


def main() -> int:
    print("=" * 68)
    print("基线：注入前必须全绿")
    out = run(["uv", "run", "pytest", "win64/tests/test_netdisks.py",
               "win64/tests/test_provider_ports.py", "-q"])
    failed, passed = pytest_count(out)
    print(f"  failed={failed} passed={passed}")
    if failed or not passed:
        print(out[-1500:])
        return 1

    print("=" * 68)
    ok = True

    # 1) AES 密钥抄错一位：签名全错，但**不会抛异常**（最危险的一类退化）
    line = locate(SIGNING, "_CIPHER_KEY_FJ")
    ok &= check("AES 密钥抄错一位", SIGNING, line, line.replace("YbQH", "XbQH", 1))

    # 2) 清空优享的 exclude 规则
    line = locate(NETDISKS, "exclude=")
    ok &= check("清空 ilanzou 的排除规则", NETDISKS, line, '        exclude="",')

    # 3) 蓝奏云正则写成 /s?/：单层路径全部漏掉
    line = locate(NETDISKS, '(?:s/)?')
    ok &= check("蓝奏云正则写成 /s?/", NETDISKS, line, line.replace("(?:s/)?", "s?/", 1))

    print("=" * 68)
    print("恢复后必须重新全绿")
    out = run(["uv", "run", "pytest", "win64/tests/test_netdisks.py",
               "win64/tests/test_provider_ports.py", "-q"])
    failed, passed = pytest_count(out)
    print(f"  failed={failed} passed={passed}")
    restored = failed == 0 and passed > 0
    if not restored:
        print(out[-1500:])

    print("=" * 68)
    if ok and restored:
        print("结论：每条注入都被拦住，且恢复后全绿")
        return 0
    print("结论：有注入没被拦住，断言还不够")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
