"""端到端验证：走托盘用的 parse -> download 两阶段路径，真的把文件下下来。

背景（两个真实故障）：
  1. download_tree 漏了 Downloader 导入 -> 秒失败 NameError
  2. 解析与下载各开一个 QuarkClient，fid_token 与 stoken 会话不匹配 -> 41020
这里复刻托盘的真实调用顺序，确认文件真的落盘。
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_e2e_"))

from dlhelper.cli import download_tree, parse_share_only
from dlhelper.ghd import GhostDownloader

SHARE = "https://pan.quark.cn/s/55c3ef544560"
INDEX = int(sys.argv[1]) if len(sys.argv) > 1 else 1


class Args:
    def __init__(self, folder: str) -> None:
        from dlhelper.downloader import default_ledger_path

        self.folder = folder
        self.ledger = str(default_ledger_path())
        self.retries = 1
        self.interval = 1.0
        self.dry_run = False
        self.cli = False
        self.gui = False
        self.no_wait = False
        self.pwd = ""


def main() -> int:
    out = Path(tempfile.mkdtemp(prefix="dlhelper_out_"))
    report = []

    def log(m):
        report.append(str(m))
        print(m)

    log(f"输出目录: {out}")

    # 阶段一：解析（与 tray_main.parse_work 一致）
    tree, stoken = parse_share_only(SHARE, "", return_session=True)
    target = tree.files[INDEX]
    log(f"目标文件: {target.name}  ({target.size_text})")
    log(f"stoken: {stoken[:12]}...")

    # 阶段二：下载（与 tray_main.download_work 一致，带 stoken）
    started = time.time()
    result = download_tree(
        tree, SHARE, "", [target], str(out), Args(str(out)), stoken=stoken
    )
    elapsed = time.time() - started

    log("-" * 60)
    log(f"耗时: {elapsed:.1f}s")
    log(f"结果: {result['summary']}")

    landed = [p for p in out.iterdir()]
    for p in landed:
        log(f"落盘: {p.name}  {p.stat().st_size}B")

    ok = any(p.stat().st_size > 0 for p in landed)
    expected = target.size
    if ok and expected:
        size = max(p.stat().st_size for p in landed)
        log(f"大小核对: {size} vs 期望 {expected}  {'一致' if size == expected else '不一致'}")
        ok = size == expected

    log("判定: " + ("PASS 真的下载了完整文件" if ok else "FAIL"))

    ghd = GhostDownloader()
    for t in ghd.tasks()[:3]:
        log(f"  ghd任务 {t.name}: {t.status} {t.progress}%")

    Path("win64/tools/verify/_e2e_result.txt").write_text("\n".join(report), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())