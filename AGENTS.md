# AGENTS.md

夸克 / 百度网盘分享链接 → Ghost Downloader 下载任务。托盘常驻 + 命令行两套入口。

交差前：`uv run pytest tests -q`（应输出 256 passed）。
判据用 pytest 输出的 passed/failed 计数，**不要用进程退出码**（Qt 在 Windows 上不可靠）。

## 规则表

| 规则 | 由什么拦住 |
|---|---|
| 交差前跑通测试 | 测试套件 + CI |
| 按钮文案就是行为契约 | 改文案必须同步改行为 |
| 禁止模态对话框 | `tests/test_picker.py::test_no_modal_dialog_is_used` |
| 托盘下载链路必须真能跑通 | `tests/test_tray_download_path.py` |
| 解析与下载必须共用 stoken | `...::TestSessionTokenIsCarriedAcrossStages` |
| 状态提示不能撒谎 | `...::TestHintTracksRunnerState` + `tests/test_status_honesty.py` |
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

### 百度：大文件不给直链，与登录无关
约 50MB 以上的分享文件，`sharedownload` 只回加密串（`errno=0` 但 `list` 是 base64）。
转存能成（`/share/transfer` + `path=/`，需 BDUSS+STOKEN），但从自己网盘取链会被
非会员权限挡住（`errno=31021`）。所以大文件对免费账号就是走不通，不要试图「优化」它。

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