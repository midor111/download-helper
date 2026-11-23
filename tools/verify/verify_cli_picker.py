"""验证终端勾选逻辑：用脚本喂输入，不依赖 PySide6。"""
from __future__ import annotations

import sys

from dlhelper.cli_picker import _parse_indexes, interactive_pick
from dlhelper.models import FileTree, RemoteFile, ShareInfo

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

files = [
    RemoteFile(fid=str(i), name=f"ep{i:02d}.mkv", size=1024 * 1024 * (100 + i), path=("剧集",))
    for i in range(5)
] + [
    RemoteFile(fid="n1", name="info.nfo", size=100, path=("剧集",)),
    RemoteFile(fid="r1", name="pack.rar", size=2048, path=()),
]
tree = FileTree(info=ShareInfo(share_key="k", title="演示分享"), files=files)

# 1) 表达式解析
cases = {
    "0,3,5-6": {0, 3, 5, 6},
    "2-4": {2, 3, 4},
    "9-20": set(),
    "": set(),
    "1，2": {1, 2},
}
ok = True
for spec, expected in cases.items():
    got = _parse_indexes(spec, len(files))
    flag = "✅" if got == expected else "❌"
    if got != expected:
        ok = False
    print(f"{flag} _parse_indexes({spec!r}) = {sorted(got)}  期望 {sorted(expected)}")

# 2) 脚本化交互
print("\n--- 模拟交互：选 0,1 再按 .mkv 再 done ---")
inputs = iter(["0,1", ".mkv", "done"])
logs: list[str] = []
picked = interactive_pick(
    tree,
    page_size=3,
    input_func=lambda _prompt="": next(inputs),
    print_func=lambda *a: logs.append(" ".join(str(x) for x in a)),
)
print(f"选中 {len(picked)} 个: {[f.name for f in picked]}")
expect = {f.name for f in files if f.name.endswith(".mkv")}
got = {f.name for f in picked}
print(f"{'✅' if got == expect else '❌'} 结果正确（.mkv 全中）")

# 3) quit 取消
print("\n--- 模拟取消 ---")
inputs2 = iter(["quit"])
picked2 = interactive_pick(
    tree, input_func=lambda _p="": next(inputs2), print_func=lambda *a: None
)
print(f"{'✅' if picked2 == [] else '❌'} quit 返回空列表")

# 4) 空选择时 done 应被拒绝
print("\n--- 模拟未选就 done ---")
inputs3 = iter(["done", "quit"])
picked3 = interactive_pick(
    tree, input_func=lambda _p="": next(inputs3), print_func=lambda *a: None
)
print(f"{'✅' if picked3 == [] else '❌'} 未选择时 done 被拒绝")

raise SystemExit(0 if ok and got == expect and picked2 == [] and picked3 == [] else 1)
