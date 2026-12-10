# AGENTS.md

夸克 / 百度网盘分享链接 → Ghost Downloader 下载任务。托盘常驻 + 命令行两套入口。

交差前：`uv run pytest tests -q`（应输出 317 passed）。
判据用 pytest 输出的 passed/failed 计数，**不要用进程退出码**（Qt 在 Windows 上不可靠）。

## 规则表

| 规则 | 由什么拦住 |
|---|---|
| 交差前跑通测试 | 测试套件 + CI |
| 按钮文案就是行为契约 | 改文案必须同步改行为 |
| 禁止模态对话框 | `tests/test_picker.py::test_no_modal_dialog_is_used` + `tests/test_image_recognition.py::TestWindowImageButton` |
| 图片识别必须真的出结果（二维码 + OCR 双路） | `tests/test_image_recognition.py::TestImageExtractUsesQr` |
| 打包后 OCR 必须真能用（不是模块在就算） | `dl-helper doctor` / `DownloadHelper.exe --doctor` |
| 点击后必须立刻有状态，识别在后台跑 | `tests/test_image_recognition.py::TestTrayImagePathIsAsyncAndReports` |
| 托盘下载链路必须真能跑通 | `tests/test_tray_download_path.py` |
| 解析与下载必须共用 stoken | `...::TestSessionTokenIsCarriedAcrossStages` |
| 状态提示不能撒谎 | `...::TestHintTracksRunnerState` + `tests/test_status_honesty.py` |
| 测试夹具必须进 git（不是只在本地） | `tests/test_fixtures_committed.py` |
| 界面与 Ghost Downloader 同风格 | 样式只写在 `theme.py` / `file_row.py` |
| 界面改动要真渲染截图核对（字有没有被裁、换行后还剩几行） | `tools/verify/screenshot_login.py` / `screenshot_ui.py` 存 `docs/images/`；布局约束由 `tests/test_login_panel.py::TestPanelLayoutIsUsable` 拦 |
| 用户能看到的入口必须做在主窗口上（托盘右键菜单等于藏起来） | `tests/test_login_panel.py::TestMainWindowEntry` |
| 图标必须真的接上 | `tests/test_icon.py` |
| 新增模块必须进 spec 的 hiddenimports | `tests/test_packaging.py::TestSpecBundlesBaidu` |
| `--help` 文案要覆盖两个网盘 | `...::TestCliDescriptionMentionsBaidu` |
| dist 里的版本必须重新构建过 | 交差前比对 `dist/` 与源码时间；发版时由 release.yml 自检拦 |
| 单文件不超过 20KB | `.git/hooks/pre-commit` |

## 这个项目特有的坑

### 线程：Qt 控件只能在主线程
网络与子进程在后台，**一切 Qt 控件在主线程**。后台要弹窗就 `app.after(callback)`
把控制权交回主线程。后台 `exec()` 会报 `current thread's event dispatcher has already
been destroyed`，打包后直接崩进程且不抛 Python 异常（表现为「点了就闪退」）。
转主线程用信号 + 队列，不要用 `QMetaObject.invokeMethod(..., Q_ARG(object, func))`
（Qt 元系统没有 `object` 类型，异常被吞后回调静默丢失）。

### 图片：二维码要先解，别只指望 OCR
事故：用户选的分享截图里是二维码，而链路只有 OCR，OCR 眼中它就是黑白方块
（返回 `'??????'`），OpenCV 0.03 秒就解出了链接。现在 `extract_from_image` 先 `qr.py`
再退 OCR，两条都失败要给可读原因。夹具用 `tools/make_qr_fixture.py` 生成
（`cv2.QRCodeEncoder_create` 的码连 cv2 自己都解不出，别拿它做夹具）。

### 图片：选图不能弹模态框
窗口的「从图片识别…」曾经用 `QFileDialog.getOpenFileName`，它是模态的：
选完图后回调还在模态事件循环里，识别一慢界面就像死掉。现在走
`picker.ImagePicker`（非模态，内存选择器，无头环境也能测）。

### 几条一句话的坑（都实测踩过）

| 坑 | 正解 |
|---|---|
| 超过 100ms 的活不进 TaskRunner | 实测 2 秒阻塞期间 100ms 定时器只触发 1 次（正常约 20 次） |
| 只调 `app.quit()` 退出不干净 | 线程池不关会让进程挂住；`TrayApp._on_quit()` 停定时器、关池、清缓存 |
| 夸克 `fid_token` 与 `stoken` 绑死 | 解析与下载共用一次会话：`parse_share_only(..., return_session=True)` 带回 stoken，下载端 `adopt_session`，别重新取（否则 41020） |
| ghd 不去重、直链无 filename | 去重靠 `downloader.Ledger`；提交必须显式传 `--name`，否则变成 `66c6f167….bin` |
| 夸克 4 位数字提取码 | 别把 `2023` 当年份过滤；排除规则是「纯数字且长度 > 4」 |
| 百度 `/share/wxlist` 少一个 query 就 9019 | `channel/version/clienttype/web` 缺一不可；看着像风控其实是参数不全。`sharedownload` 的 clienttype 只能 0 或省略 |
| 百度完全不带 Cookie 也 9019 | 先 `GET pan.baidu.com` 取匿名 Cookie 再发请求，`BaiduClient._ensure_anon_cookie()` 负责 |

### 百度：大文件走「转存 + filemetas」
≥50MB 的分享必须走「转存到自己网盘再取链」，需 BDUSS+STOKEN。参数形态很容易写错
（曾把 `31021` 误判成会员限制，结论错了很久）。细节全在
[docs/decisions-baidu-transfer.md](docs/decisions-baidu-transfer.md)：target vs fsids、302 不是掉登录态、
errno=2 不是失败、速度上限。改这块先读那份。

### 界面高度别写死，提示别和按钮同排
写 `self.resize(620, 300)` 时布局装不下内容，Qt 会优先压缩 `QLineEdit`，
中文只剩上半截——测试全绿、`isVisible()` 为 True，但用户看到的是半截字。
同理提示 `QLabel` 和按钮放同一个 `QHBoxLayout` 时，这块按「单行」算高度，
提示换行后的第二行直接被裁掉（成功态那句「新开的程序会自动读到…」整段消失）。

这两条都是**只有截图才看得出来**的：断言高度、断言可见全都通过。
所以界面改动一律跑 `tools/verify/screenshot_login.py` 看图，别只信断言。
高度用 `max(380, sizeHint().height())` 算，提示单独占一行。

### 状态提示要跟着真实状态收敛
提示读的是 `runner.busy`，而任务结束不会主动通知界面。定时器兜底 + 订阅
`started/finished/failed` 两个都要有，否则任务早结束了提示还挂着。

### 窗口程序里 print 等于没输出，状态必须走 on_status
托盘是 windowed exe，**没有控制台**。曾经只 print，结果取链全失败时界面还显示
「正在下载 5 个文件」，用户白等。规则：「已解析 N 个」≠「正在下载 N 个」；
失败必须带原因报出去；后台改状态经 `app.after()` 转主线程。
`tests/test_status_honesty.py` 守这几条。

### 打包：三条只记结论，细节看 docs/packaging.md
- **别删「看着没用」的 DLL**：`libscipy_openblas` 是 numpy 的 BLAS 后端，删了 numpy 起不来，
  cv2/rapidocr 连锁 ImportError 并报「未安装 OCR 依赖」（误导）。托盘包 294MB 是 OCR 的必要代价。
- **新增模块要进 `hiddenimports`**：漏了不报错、只静默缺功能。
- **交付前比对产物与源码时间**：`dist/` 不会自动更新；早于源码就重跑 pyinstaller。
- CLI 版 doctor 报 OCR 缺失是**预期**（`_CLI_DROP_KEYWORDS` 刻意裁掉），验 OCR 用 `DownloadHelper.exe --doctor`。

细节（两个入口体积差异、验证命令、`mis_105` 自检）：[docs/packaging.md](docs/packaging.md)。

### 测试夹具必须入库（本地绿、CI 红的最典型形态）
`.gitignore` 的 `*.png` 会连 `tests/assets/*.png` 一起忽略（已放行 `!tests/assets/*.png`）。
事故：本地 283 passed、CI 上图片测试全挂，夹具根本没进仓库。
`tests/test_fixtures_committed.py` 自动拦「文件存在 + 被 git 跟踪」。

### 测试不要碰用户真实目录
配置路径一律走 `config.config_dir()`（内部读 `DLHELPER_HOME`），测试指向临时目录。

### 装 pyside6-essentials 而不是 pyside6
完整包带 webengine（125MB），本项目用不到，实测容易卡在下载。

## 改代码前

- **改解析逻辑**：先读 `docs/decisions-quark.md` 或 `docs/decisions-baidu.md`（每条行为都有 F 编号实测依据），
  改完用 `tools/probes/` 重新验证。
- **写新函数 / 新规则前**：先搜项目里有没有现成的，不要重复定义。
- **新增回归测试**：必须证明它会失败——注入 bug → 测试 FAILED → 恢复 → PASSED。
  参考 `tools/verify/prove_ui_fixes.py`。
- **提交被 pre-commit 拒了**：照报错说明把文件按功能拆开再提交。

## 目录

- `src/dlhelper/` 源码；`tray_main.py` 托盘入口，`main.py` 命令行入口
- `tests/` 只放**离线**测试（不联网）
- `tools/probes/` 接口探针（需联网）；`tools/verify/` 端到端验证、截图与 prove-it 脚本
  （`screenshot_*.py` 出截图，`prove_*.py` 注入 bug 验证测试有效）
- `docs/architecture.md` 结构；`docs/decisions-quark.md` / `docs/decisions-baidu.md` 实测事实；`docs/images/` 截图
- `assets/icon.ico` 应用图标（含 16~256 各档）；改图标跑 `tools/make_icon.py` 重新生成，
  不要手改 png。托盘与窗口都走 `tray.app_icon()`，缺资源时退回代码绘制。