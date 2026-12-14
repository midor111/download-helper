# AGENTS.md

六个网盘（夸克 / 百度 / UC / 蓝奏云 / 蓝奏云优享 / 小飞机盘）分享链接
→ Ghost Downloader 下载任务。托盘常驻 + 命令行两套入口。

交差前：`uv run pytest tests -q`（当前 **462 passed, 4 skipped**）。
判据用 passed/failed 计数，**不要用进程退出码**（Qt 在 Windows 上不可靠）。
条目数会随新增测试增长，这里只写「有没有 failed」；数字对不上时以实际输出为准，
顺手把这一行改对——它漂移过一次（写 422，实际 429）。

## 规则表

| 规则 | 由什么拦住 |
|---|---|
| 交差前跑通测试 | 测试套件 + CI |
| 按钮文案就是行为契约 | 改文案必须同步改行为 |
| 禁止模态对话框 | `test_picker.py::test_no_modal_dialog_is_used` + `test_image_recognition.py::TestWindowImageButton` |
| 图片识别必须真的出结果（二维码 + OCR 双路） | `test_image_recognition.py::TestImageExtractUsesQr` |
| 打包后 OCR 必须真能用（不是模块在就算） | `doctor` 的二维码项会**当场生成一张码再解它** |
| tesserocr 调用必须加锁 | `ocr.py` 的 `_lock()`（不加会 access violation 崩进程） |
| 点击后必须立刻有状态，识别在后台跑 | `test_image_recognition.py::TestTrayImagePathIsAsyncAndReports` |
| 托盘下载链路必须真能跑通 | `test_tray_download_path.py` |
| 解析与下载必须共用 stoken | `test_tray_download_path.py::TestSessionTokenIsCarriedAcrossStages` |
| 状态提示不能撒谎 | `test_status_honesty.py` |
| 测试夹具必须进 git | `test_fixtures_committed.py` |
| 界面与 Ghost Downloader 同风格 | 样式只写在 `theme.py` / `file_row.py` |
| 界面改动要真渲染截图核对 | `tools/verify/screenshot_*.py`；布局由 `test_login_panel.py::TestPanelLayoutIsUsable` 拦 |
| 用户能看到的入口必须做在主窗口上 | `test_login_panel.py::TestMainWindowEntry` |
| 图标必须真的接上 | `test_icon.py` |
| 新增模块必须进 spec 的 hiddenimports | `test_packaging.py::TestSpecBundlesBaidu` |
| `--help` 文案要覆盖两个网盘 | `test_packaging.py::TestCliDescriptionMentionsBaidu` |
| 产物里不许有被裁剪的 Qt 大件 | `test_packaging.py::TestBuiltArtifactsAreClean` |
| 依赖方向必须单向 | `test_layering.py` |
| 新网盘链接只能被一个网盘认领 | `test_netdisks.py::test_ilanzou_link_not_claimed_twice` |
| 新网盘 Provider 必须实现端口全部成员 | `test_provider_ports.py` |
| CLI 必须把新网盘链接交给对应客户端（不是夸克） | `test_cli_routing.py` |
| 单文件不超过 20KB | `.git/hooks/pre-commit` + `test_android_project_rules.py`（安卓源）|
| 安卓桥接报文与 GD 协议一致 | `test_android_bridge_protocol.py` + `test_android_kotlin_parity.py` |
| APK 里必须真有 Python 源码 | `test_android_packaging.py`（查 `app.imy` 内容，不看构建日志）|
| 桥接需要明文流量（Android 9+ 默认禁止）| `test_android_project_rules.py::test_manifest_allows_cleartext_for_websocket_bridge` |

## 这个项目特有的坑

### 线程：Qt 控件只能在主线程
网络与子进程在后台，**一切 Qt 控件在主线程**。后台要弹窗就 `app.after(callback)`。
后台 `exec()` 会报 `current thread's event dispatcher has already been destroyed`，
打包后直接崩进程且不抛 Python 异常（表现为「点了就闪退」）。
转主线程用信号 + 队列，**不要**用 `QMetaObject.invokeMethod(..., Q_ARG(object, func))`
（Qt 元系统没有 `object` 类型，异常被吞后回调静默丢失）。

### 图片：二维码是主路径，OCR 只是兜底
用户的实际输入就是「一张只有二维码的截图」（原话：「我只需要识别二维码，
对 OCR 要求不高」）。`extract_from_image` 先 `qr.py`（zxing-cpp）再退 `ocr.py`，
两条都失败要给可读原因。**别把顺序反过来**——OCR 眼里二维码只是黑白方块。

选图不能弹模态框（`QFileDialog` 会让界面像死掉），走 `picker.ImagePicker`。

### 几条一句话的坑（都实测踩过）

| 坑 | 正解 |
|---|---|
| 超过 100ms 的活不进 TaskRunner | 实测 2 秒阻塞期间 100ms 定时器只触发 1 次（正常约 20 次） |
| 只调 `app.quit()` 退出不干净 | 线程池不关会让进程挂住；`TrayApp._on_quit()` 停定时器、关池、清缓存 |
| 夸克 `fid_token` 与 `stoken` 绑死 | `parse_share_only(..., return_session=True)` 带回 stoken，下载端 `adopt_session`（否则 41020） |
| ghd 不去重、直链无 filename | 去重靠 `downloader.Ledger`；提交必须显式传 `--name` |
| 夸克 4 位数字提取码 | 别把 `2023` 当年份过滤；排除规则是「纯数字且长度 > 4」 |
| 百度 `/share/wxlist` 少一个 query 就 9019 | `channel/version/clienttype/web` 缺一不可；`sharedownload` 的 clienttype 只能 0 或省略 |
| 百度完全不带 Cookie 也 9019 | 先 `GET pan.baidu.com` 取匿名 Cookie（`_ensure_anon_cookie()`） |

### 新网盘：三家踩过的坑（细节见 docs/decisions-netdisks.md）

| 坑 | 正解 |
|---|---|
| AES 密钥是**两层**的，配的是 Base64 密文 | 先 AES 解一层；测试断言解出的明文，抄错一位不报错只是签名全错 |
| 蓝奏云反爬中间页是 **HTTP 200 + 正常 HTML** | 认 `var arg1='...'` 并带 `acw_sc__v2` 重放，否则表现为「解析成功但 0 个文件」 |
| 蓝奏云路径只有**一层** | 正则 `/(?:s/)?key`，写成 `/s?/` 会全部漏掉 |
| `ilanzou.com` 含 `lanzou.com` | 提取用区间先到先得；只加 exclude 不够（子串片段认不出来） |
| 优享与飞机盘接口逐字相同 | 一个基类 + 两张常量表，**不要**复制两份（复制的那份一定会漂移） |
| 飞机盘要先打 `buy/vip/list` 且 uuid 必须 21 位 | 见 `panshare.py::open()` 与 `_new_uuid()` |
| UC 列目录是 `transfer_share/detail` 不是 `sharepage/detail` | 与夸克同源但接口名不同，别照抄夸克 |
| CLI 走 `client_factory.make_client`，曾是「只认百度、其余夸克」 | 已改成走注册表；加网盘时**必须**确认 CLI 也认（否则回「分享不存在」） |

### 百度：大文件走「转存 + filemetas」
≥50MB 必须转存后再取链，需 BDUSS+STOKEN。参数形态极易写错
（曾把 `31021` 误判成会员限制）。**改这块先读
[docs/decisions-baidu-transfer.md](docs/decisions-baidu-transfer.md)**。

### 界面：高度别写死，提示别和按钮同排
`resize(620, 300)` 会让 Qt 压缩 `QLineEdit`，中文只剩上半截；
提示和按钮同处一个 `QHBoxLayout` 时按单行算高度，换行后第二行被裁掉。
**这两条断言全绿、只有截图才看得出来**——所以界面改动一律跑
`tools/verify/screenshot_*.py` 看图。高度用 `max(380, sizeHint().height())`，
提示单独占一行。细节见 [docs/architecture.md](docs/architecture.md)。

### 状态提示要跟着真实状态收敛
提示读 `runner.busy`，任务结束不会主动通知界面 → 定时器兜底 + 订阅
`started/finished/failed` 都要有。**窗口程序里 print 等于没输出**，
状态必须走 `on_status`，失败必须带原因。

### 打包：三条结论，细节看 docs/packaging.md
- **`excludes` 对 DLL 完全无效**：它只作用于 Python 模块导入，DLL 是
  `QtWidgets.pyd` 的二进制依赖，PyInstaller 按依赖图无条件收集。
  **必须走 `_prune()` 的关键字表**，且两个入口都要调用。
- **OCR 栈 2026-12-11 换过**：`rapidocr+cv2+onnxruntime` → `zxing-cpp+tesserocr`，
  269.6 → **154.1 MB**。`tesserocr.libs` 55MB 里有 31.58MB 的 `icudt78.dll`，
  **逐项隔离测过 28 个 DLL 一个都删不掉**。
- **新增模块要进 `hiddenimports`**，漏了不报错只静默缺功能；
  **交付前比对 `dist/` 与源码时间**，早于源码就重跑 pyinstaller。

### 分层：依赖只能指向内层
```
core ← ports ← app ← adapters / ui / cli / infra
```
`core` 零依赖，`ports` 只依赖 `core`，`app` 不能 import `ui`/`cli`/`adapters`。
加网盘 = 写一个 `ProviderFactory` + `registry.register()` 一行，
再在 `core/netdisks.py` 补一条链接形态，不动编排层。
（2026-12-11 加 UC / 蓝奏云 / 优享 / 小飞机盘时实测验证了这个承诺：
`app/`、`downloader.py`、`flow.py` 一行没改。）
`ports` 需要注册内置网盘时用 `set_bootstrap()` 钩子，别 import `adapters`。
细节与历史见 [docs/decisions-architecture.md](docs/decisions-architecture.md)。

## 改代码前

- **改解析逻辑**：先读 `docs/decisions-quark.md` / `docs/decisions-baidu.md` /
  `docs/decisions-netdisks.md`（F 编号实测依据），改完用 `tools/probes/` 复验。
- **写新函数 / 新规则前**：先搜项目里有没有现成的，不要重复定义。
- **新增回归测试**：必须证明它会失败——注入 bug → FAILED → 恢复 → PASSED
  （参考 `tools/verify/prove_*.py`）。
- **提交被 pre-commit 拒了**：照报错把文件按功能拆开再提交。

## 目录

- `src/dlhelper/` 源码（分层结构见 `docs/architecture.md`）；
  `tray_main.py` 托盘入口，`main.py` 命令行入口
- `tests/` 只放**离线**测试；`tools/probes/` 需联网的接口探针；
  `tools/verify/` 截图与 prove-it 脚本
- `docs/`：`architecture.md` 结构、`packaging.md` 打包、
  `decisions-*.md` 各链路的 F 编号实测事实（新增网盘见 `decisions-netdisks.md`）、
  `images/` 截图
- `assets/icon.ico`（16~256 各档）与 `assets/tessdata/`（OCR 语言包）。
  改图标跑 `tools/make_icon.py`，不要手改 png。
- `android/` 手机版（Kotlin + Chaquopy）。它**直接挂载 `src/`**，不复制解析层；
  状态与未验证项见 `docs/android-status.md`，自查记录见 `docs/android-selfcheck.md`。