"""托盘的分享处理流程：解析在后台，勾选在主线程。

为什么这样分：
- 解析分享是纯网络操作，必须离开 UI 线程，否则界面卡死
- 勾选窗口是 Qt 控件，必须在主线程创建/exec，否则崩溃或线程挂死
  （实测：后台线程 exec() 报 "current thread's event dispatcher has already been destroyed"）

流程：
    share_detected（主线程）
        └─ 后台：解析分享 -> 得到文件树
             └─ 回到主线程：弹勾选窗口
                  └─ 主线程：提交下载（调 ghd.exe 子进程，不阻塞 UI）
"""
from __future__ import annotations

import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

print(__doc__)

# 关键检查：确认对话必须在主线程（这条现在是设计契约）
print("=" * 60)
print("当前 tray_main.py 的实现：")
src = Path("tray_main.py").read_text(encoding="utf-8")
print("  在后台调 _handle_share_interactive:", "runner.submit(" in src and "def work() -> None:" in src)
print("  该函数内部会创建 Qt 对话框:", "FilePickerDialog" in Path("src/dlhelper/cli.py").read_text(encoding="utf-8"))
print()
print("=> 后台线程创建了 Qt 控件，这是闪退的原因")
