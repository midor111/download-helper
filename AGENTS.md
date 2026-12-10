# AGENTS.md

夸克 / 百度网盘分享链接 → Ghost Downloader 下载任务。托盘常驻 + 命令行两套入口。

交差前：`uv run pytest tests -q`（应输出 292 passed）。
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
真实事故（2026-12-10）：用户点「从图片识别…」选了一张分享截图，选完毫无反应。
那张图里是**二维码**，而当时链路只有 OCR。实测同一张图：OCR 返回 `'??????'`
（二维码在它眼里就是黑白方块），OpenCV 0.03 秒就解出
`https://pan.quark.cn/s/461684cceb53`。现在是 `extract_from_image` 先 `qr.py`
解二维码，再退回 OCR；两条都失败要给可读原因。
测试夹具用 `tools/make_qr_fixture.py` 生成（`cv2.QRCodeEncoder_create` 生成的码
连 cv2 自己的检测器都解不出来，别拿它做夹具）。

### 图片：选图不能弹模态框
窗口的「从图片识别…」曾经用 `QFileDialog.getOpenFileName`，它是模态的：
选完图后回调还在模态事件循环里，识别一慢界面就像死掉。现在走
`picker.ImagePicker`（非模态，内存选择器，无头环境也能测）。

### 阻塞：任何超过 100ms 的活都要进 TaskRunner
实测 2 秒阻塞期间 100ms 定时器只触发 1 次（正常约 20 次）。

### 退出：只调 `app.quit()` 不够
线程池不关，非守护线程会让进程挂住。`TrayApp._on_quit()` 负责停定时器、关池、清缓存。

### 夸克：`fid_token` 与 `stoken` 绑死
解析用一个 `QuarkClient`、下载再开一个，即使分享相同也会得到
`code=41020 转存文件token校验异常`。做法：`parse_share_only(..., return_session=True)`
带回 `stoken`，下载阶段 `client.adopt_session(stoken)`。别重新取 token。

### 夸克：ghd 不去重，直链没有 filename
同一 URL 提交两次会有两个任务（`xx(1).pdf`）。去重靠 `downloader.Ledger`。
提交必须显式传 `--name`，否则退化成 `66c6f167....bin`。

### 夸克：4 位数字是合法提取码
别把 `2023` 当成年份过滤。排除规则是「纯数字且长度 > 4」。

### 百度：三个 query 缺一个就 9019
`/share/wxlist` 少 `channel/version/clienttype/web` 任何一个，整体回 `errno=9019 need verify`，
看着像风控其实是参数不全。`sharedownload` 的 `clienttype` 只能 0 或省略，填 12/8 直接被拦。

### 百度：完全不带 Cookie 也会 9019
必须先 `GET pan.baidu.com` 拿一份匿名 Cookie（BAIDUID 等）再发请求，否则一律被拦。
这条是「百度能免登录解析」成立的原因，`BaiduClient._ensure_anon_cookie()` 负责。

### 百度：大文件走「转存 + filemetas」，已实测可下（这条曾长期判错）
约 50MB 以上的分享文件，`sharedownload` 只回加密串，**这条永远走不通**，
必须走「转存到自己网盘再取链」（`/share/transfer` + `/api/filemetas`，需 BDUSS+STOKEN）。

**重要：曾经把 `31021` 判成「非会员权限限制」，导致「大文件走不通」的错误结论写了很久。**
31021 官方定义是 `network error`，真正的错因是参数形态：
- `target` 要的是**路径数组**，且必须 POST 放 body
- `fsids` 要的才是 **fs_id 数组**，GET query

把 fs_id 递给 `target` 当 GET query 用，服务端拿它当路径查不到文件，回 31021/31066。
改成任一正确形态即可，实测 158MB 文件 `206` 下到字节（见 `decisions-baidu-transfer.md` F51）。

转存还有两个坑：`/disk/home` 登录正常时也会 302 到 `/disk/main`（不是掉登录态，
别只看状态码）；`errno=2 文件已存在` 不是失败，文件已在根目录直接取链即可。

**剩余限制只有速度**：免费账号约 100–300 KB/s，并发须为 1，单次 Range ≤5MB
（超了回 `errno=31326`）。是「慢」，不是「下不了」。

### 状态提示要跟着真实状态收敛
提示读的是 `runner.busy`，而任务结束不会主动通知界面。定时器兜底 + 订阅
`started/finished/failed` 两个都要有，否则任务早结束了提示还挂着。

### 窗口程序里 print 等于没输出，状态必须走 on_status
托盘打包成 windowed exe，**没有控制台**。`_handle_share_interactive` 曾经只 print，
于是解析成功但取链全失败时，界面一直显示「正在下载 5 个文件」——用户等了半天什么都没下。
（真实事故 2026-12-10，5 个 3.8GB 分卷，百度不签发直链。）

规则：
- 「已解析 N 个文件」不能写成「正在下载 N 个文件」，此时一个文件都没提交。
- 失败必须报出去，并带上原因（`_failure_hint` 从 events 里取）。
- 后台线程改状态要经 `app.after()` 转主线程，直接动 Qt 控件会崩。
- `tests/test_status_honesty.py` 守这几条，注入 bug 会精确失败 2 条。

### 不要在 spec 里删「看着没用」的 DLL（真实事故）
`_DROP_BINARY_KEYWORDS` 里有 `libscipy_openblas`，名字带 scipy 看着像科学计算残留，
**实际是 numpy 的 BLAS 后端**，是 `numpy/_core/_multiarray_umath` 的硬依赖。
删掉后 numpy 起不来，cv2 与 rapidocr 连锁 ImportError，
界面报「未安装 OCR 依赖，No module named 'rapidocr'」——这条报错完全是误导，
rapidocr 一直在包里，坏的是它脚下的 numpy。

```
DLL load failed while importing _multiarray_umath: 找不到指定的模块
```
看到这句就去查 `numpy.libs/` 里有没有 `libscipy_openblas64_*.dll`（19.6MB）。

同理 `onnxruntime/capi` 下的两个 DLL（`onnxruntime.dll` 21.6MB、
`onnxruntime_pybind11_state.pyd` 22.4MB）PyInstaller hook 不会自动收，
spec 里已显式收集。托盘包因此有 294MB，这是 OCR 能用的必要代价，**别去"优化"它**。

排障入口：`dl-helper doctor` 或 `DownloadHelper.exe --doctor`，
逐项报二维码 / OCR / 下载器状态，一眼分辨「模块缺」还是「DLL 缺」。

### 新增模块要同步打包配置
`dlhelper.spec` 的 `hiddenimports` 是手写清单，漏了就打不出可用的 exe。
**漏了不会报任何错**，只会静默缺少功能，所以靠 `tests/test_packaging.py` 拦住。

### dist 里的版本可能比源码老很多（真实踩过）
`dist/` 是构建产物，改源码**不会**自动更新它。实测踩坑：dist 里的 exe 是 11-23 构建的，
而百度支持 12-10 才加，结果源码测试全绿、发给用户的 exe 却对着百度链接回「分享不存在」。

交付 exe 前必查：
```powershell
(Get-ChildItem dist -Recurse -Filter *.exe).LastWriteTime   # 产物时间
(Get-ChildItem src/dlhelper -Filter *.py | Sort LastWriteTime -Desc)[0]  # 最新源码时间
```
产物早于源码就必须重跑 `uv run pyinstaller dlhelper.spec --noconfirm --clean`。
**发版时这条已经是自动的**：`release.yml` 的「校验产物」步骤会直接跑产物验百度能力，
不过就 exit 1 拦住发布。手动 release 前也可以用同一段命令自查。

验证产物**真的**带百度（别只 grep 字符串，PYZ 里是压缩的）：
```powershell
& dist/dl-helper/dl-helper.exe ls "https://pan.baidu.com/s/1xxxx"
# 期望：报 errtype=mis_105（百度专用字段），而不是「分享不存在」
& dist/dl-helper/dl-helper.exe --help   # 描述应是「夸克 / 百度网盘」
```

### 测试夹具必须入库（本地绿、CI 红的最典型形态）
`.gitignore` 里有 `*.png`（Typora 截图规则），新增的 `tests/assets/*.png` 会被一起忽略。
实测事故（2026-12-10）：v0.3.2 本地 283 passed，CI 上 4 条图片测试全挂，
报 `图片不存在：.../tests/assets/qr_quark.png`——夹具根本没进仓库，本地能过只是因为文件还在磁盘上。

`.gitignore` 已放行 `!tests/assets/*.png`。新增夹具后必须确认：
```powershell
git ls-tree -r HEAD --name-only | Select-String 'tests/assets'   # 必须有输出
```
`tests/test_fixtures_committed.py` 会自动拦：扫测试源码里引用的夹具，
要求「文件存在」且「被 git 跟踪」两件事同时成立。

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
- `tools/probes/` 接口探针（需联网）；`tools/verify/` 端到端验证与截图
- `docs/architecture.md` 结构；`docs/decisions-quark.md` / `docs/decisions-baidu.md` 实测事实；`docs/images/` 截图
- `assets/icon.ico` 应用图标（含 16~256 各档）；改图标跑 `tools/make_icon.py` 重新生成，
  不要手改 png。托盘与窗口都走 `tray.app_icon()`，缺资源时退回代码绘制。