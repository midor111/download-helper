"""验证 extract / tray / cli 三个模块能否导入并工作（不需要 OCR 依赖）。"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

results = []
def check(name, cond, detail=""):
    results.append(cond)
    print(f"{'✅' if cond else '❌'} {name}{('  ' + str(detail)) if detail else ''}")

# 1) extract 纯逻辑
from dlhelper.extract import extract_from_text, ShareRef
print("--- 提取逻辑 ---")

r = extract_from_text("我用夸克网盘给你分享了「夸克网盘使用指南.pdf」，点击链接或复制整段内容，打开「夸克APP」即可获取。 /~c9033cURCn~:/ 链接：https://pan.quark.cn/s/e7e9d4847ff7")
check("真实夸克文案", r.ok and r.items[0].key == "e7e9d4847ff7", r.items[0].key if r.ok else r.reason)
check("无密码时为空", r.ok and r.items[0].password == "", repr(r.items[0].password) if r.ok else "")

r2 = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：ab12")
check("中文提取码", r2.ok and r2.items[0].password == "ab12", r2.items[0].password if r2.ok else r2.reason)

r3 = extract_from_text("https://pan.quark.cn/s/abc12345?pwd=zz99")
check("URL 内 pwd", r3.ok and r3.items[0].password == "zz99", r3.items[0].password if r3.ok else r3.reason)

r4 = extract_from_text("看看这个 https://pan.quark.cn/s/aaa111 和 https://pan.quark.cn/s/bbb222")
check("多链接", r4.ok and len(r4.items) == 2, len(r4.items) if r4.ok else r4.reason)

r5 = extract_from_text("这是百度网盘 https://pan.baidu.com/s/xyz 别的")
check("非夸克不误判", not r5.ok, r5.reason)

r6 = extract_from_text("")
check("空输入", not r6.ok, r6.reason)

# 4 位数字是合法提取码（夸克常用 4 位），必须保留
r7 = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：2023")
check("保留 4 位数字密码", r7.ok and r7.items[0].password == "2023", repr(r7.items[0].password) if r7.ok else "")

# 5 位以上纯数字更像年份/分辨率，应排除
r8 = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：20241123")
check("排除超长纯数字", r8.ok and r8.items[0].password == "", repr(r8.items[0].password) if r8.ok else "")

# 字母数字混合密码正常保留
r9 = extract_from_text("https://pan.quark.cn/s/abc12345 提取码：a1b2c3")
check("保留混合密码", r9.ok and r9.items[0].password == "a1b2c3", repr(r9.items[0].password) if r9.ok else "")

# 2) ShareRef 行为
sr = ShareRef(key="k1", password="p1")
check("ShareRef.url", sr.url == "https://pan.quark.cn/s/k1")
check("ShareRef 相等性", ShareRef("k1","p1") == ShareRef("k1","p1"))
check("ShareRef 哈希", len({ShareRef("k1","p1"), ShareRef("k1","p1")}) == 1)

# 3) tray 模块导入与图标
print("--- 托盘 ---")
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])

from dlhelper.tray import TrayApp, make_icon
icon = make_icon()
check("图标构造", not icon.isNull())

t = TrayApp(auto_clipboard=False, folder="")
check("托盘实例", t.tray is not None)
check("菜单有项", len(t.menu.actions()) >= 5, len(t.menu.actions()))
check("初始不监听", not t.timer.isActive())

# 去重逻辑
t._recent.clear()
dispatched = []
t.share_detected.connect(lambda ref: dispatched.append(ref))
ref = ShareRef("dup01", "")
t._dispatch(ref)
t._dispatch(ref)
check("同链接去重", len(dispatched) == 1, len(dispatched))

ref2 = ShareRef("dup02", "")
t._dispatch(ref2)
check("不同链接可进", len(dispatched) == 2, len(dispatched))

# 文本处理
t2 = TrayApp(auto_clipboard=False)
got = []
t2.share_detected.connect(lambda r: got.append(r))
t2.handle_text("链接：https://pan.quark.cn/s/txt999")
check("文本触发", len(got) == 1 and got[0].key == "txt999", got[0].key if got else "")

t3 = TrayApp(auto_clipboard=False)
empty = []
t3.share_detected.connect(lambda r: empty.append(r))
t3.handle_text("完全无关的一段话")
check("无链接不触发", len(empty) == 0, len(empty))

passed = sum(1 for x in results if x)
print(f"\n通过 {passed}/{len(results)}")
raise SystemExit(0 if passed == len(results) else 1)
