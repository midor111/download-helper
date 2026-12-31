"""把百度登录态面板真实渲染成 PNG，用于人工核验。

为什么单独写：offscreen 平台没有字体（实测 "Qt no longer ships fonts"），
中文会渲染成方块——那种截图看不出「界面建好了没有」。这里用真实
Windows 平台渲染，字体、控件样式与用户看到的同一套。

截图覆盖四个用户真正会看到的状态：
  1. 刚打开、还没配（初始态）
  2. 填了值、正在验证（忙碌态：按钮禁用 + 「正在验证…」，证明点了立刻有反馈）
  3. 验证没通过但仍写入（警示态：证明状态提示不撒谎）
  4. 验证通过（成功态）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 不要 offscreen：那个平台没有字体，中文变方块
os.environ.pop("QT_QPA_PLATFORM", None)

OUT = Path("docs/images")
OUT.mkdir(parents=True, exist_ok=True)

from PySide6.QtWidgets import QApplication

from dlhelper.login_panel import BaiduLoginPanel

app = QApplication.instance() or QApplication([])


def shot(panel, name: str) -> None:
    app.processEvents()
    path = OUT / name
    ok = panel.grab().save(str(path))
    print(f"saved: {path} {'OK' if ok else 'FAILED'} {path.stat().st_size} bytes")


panel = BaiduLoginPanel()
panel.resize(620, 300)

# --- 1. 初始态 ---
panel.show()
app.processEvents()
shot(panel, "login_panel_initial.png")
print("  状态行:", panel.state_label.text())
print("  提示:", panel.status_text() or "（空）")

# --- 2. 忙碌态：点了保存、验证在后台跑 ---
panel.bduss_edit.setText("BAIDUID=xxxx; BDUSS=abcdefg12345678; c=1")
panel.stoken_edit.setText("STOKEN=deadbeefcafe1234")
panel.set_busy(True)
panel.set_message("正在验证登录态…（要联网，几秒）", tone="busy")
app.processEvents()
shot(panel, "login_panel_verifying.png")
print("  保存按钮:", panel.save_button.text(), "| 可用:", panel.save_button.isEnabled())

# --- 3. 验证没通过但仍写入（警示态）---
panel.set_busy(False)
panel.set_message("已写入，但验证没通过：取不到 bdstoken，登录态不完整 大文件可能仍然用不了。", tone="warn")
app.processEvents()
shot(panel, "login_panel_verify_failed.png")

# --- 4. 验证通过（成功态）---
panel.set_message("已保存。登录态完整（bdstoken 9a8b7c6d…） 新开的程序会自动读到，开着的托盘要重启一次。", tone="ok")
app.processEvents()
shot(panel, "login_panel_saved.png")

# --- 5. 输入不全的就地报错（证明不弹模态框）---
other = BaiduLoginPanel()
other.resize(620, 300)
other.show()
app.processEvents()
other.bduss_edit.setText("BDUSS=onlybduss")
other.save_button.click()
app.processEvents()
shot(other, "login_panel_missing_field.png")
print("  缺值提示:", other.status_text())
other.close()

panel.close()

# --- 6. 主窗口上的入口（真实反馈：这个界面找不到 login）---
from dlhelper.main_window import MainWindow
from dlhelper.tray import TrayApp

tray = TrayApp(auto_clipboard=False)
win = MainWindow(tray)
win.resize(720, 380)
win.show()
app.processEvents()
path = OUT / "main_window_with_login.png"
win.grab().save(str(path))
print(f"saved: {path} {path.stat().st_size} bytes")
print("  状态行:", win.baidu_state.text())
tray._on_quit()

print("\n全部截图完成")
