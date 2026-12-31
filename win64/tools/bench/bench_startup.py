"""启动耗时基准：量 --help（源码与打包版）与核心 import 的导入时间。

用法：
    uv run python win64/tools/bench/bench_startup.py

输出中位数（ms）；用来验证「启动提速」不是凭感觉。
"""
from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PY = sys.executable


def _time_run(cmd: list[str], runs: int = 5) -> float:
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times)


def main() -> int:
    # 1) 纯解释器（基座）
    base = _time_run([PY, "-c", "pass"])
    # 2) 命令行入口 --help（源码）
    src_cli = _time_run([PY, "win64/main.py", "--help"])
    # 3) 导入 cli 的纯耗时（源码）
    code = (
        "import time,sys; sys.path.insert(0,'win64'); "
        "t=time.perf_counter(); import dlhelper.cli; "
        "print((time.perf_counter()-t)*1000)"
    )
    imps = []
    for _ in range(3):
        out = subprocess.run([PY, "-c", code], capture_output=True, text=True)
        imps.append(float(out.stdout.strip() or 0))
    # 4) 打包产物（存在才测）
    rows = [
        ("python 空进程", base),
        ("源码 main.py --help", src_cli),
        ("import dlhelper.cli", statistics.median(imps)),
    ]
    for label, exe in (
        ("打包 dl-helper --help", REPO / "dist" / "dl-helper" / "dl-helper.exe"),
        ("打包 DownloadHelper --cli --help", REPO / "dist" / "DownloadHelper" / "DownloadHelper.exe"),
    ):
        if exe.exists():
            cmd = [str(exe), "--help"] if exe.parent.name == "dl-helper" else [str(exe), "--cli", "--help"]
            rows.append((label, _time_run(cmd)))
    for label, ms in rows:
        print(f"{label:38s} {ms:8.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
