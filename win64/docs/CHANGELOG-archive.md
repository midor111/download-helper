# Changelog 归档（0.5.0 及更早）

为什么拆出来：CHANGELOG.md 有 20KB 硬上限（`.git/hooks/pre-commit`），
agent 每次都要整份读进上下文。主文件只留最近几个版本，更早的历史挪到这里。

## 0.5.0

**包体砍掉 43%，架构重写成分层，图片识别换成二维码优先。**
托盘包 269.6 → **154.1 MB**，命令行包 116.3 → **89.4 MB**。

### 变更（用户能感知的）

- **体积大幅下降**：OCR 栈从 `rapidocr + cv2 + onnxruntime`（189 MB）
  换成 `zxing-cpp + tesserocr`（13 MB）。二维码解码还快了 3~4 倍，
  缩小到 180×162 的截图仍能解。
- **托盘包也能当命令行用**：`DownloadHelper.exe --cli <子命令>` 具备完整
  CLI 能力（两个网盘分支、doctor 自检都已验证）。
  仍保留独立的 `dl-helper` 轻量包（89.4 MB），命令行用户不必下 154 MB 的托盘包。
- **启动更快**：不再加载 onnxruntime（原来 import 要 960ms）。

### 修复

- **打包产物里 27.6 MB 的垃圾**：spec 的 `excludes` 对 DLL 完全无效，
  `QtQuick/QtQml/QtPdf` 一个没少，还带着 99 个 .qm 翻译文件。
  改用 `_prune()` 的关键字表剔除，两个入口都生效。
- **`--cli` 输出与提示符错位**：`console=False` 打包时 Windows 不等待
  GUI 子系统进程，提示符先返回、输出后到。改成 `console=True`，
  托盘模式启动时 `ShowWindow(SW_HIDE)` + `FreeConsole()` 脱离。
- **测试会污染开发机**：`test_login.py` 走成功路径时真的执行了
  `setx DLHELPER_BAIDU_BDUSS fakebduss`，把百度登录态永久改掉。
  现在用 autouse fixture 拦死，并加了 `tests/conftest.py` 全局隔离。

### 重构（内部）

- 按 Ports & Adapters 分层：`core ← ports ← app ← adapters / ui / cli`。
  消除 4 处真实反向依赖（`flow → cli`、`main_window ↔ tray` 环、
  `downloader → QuarkClient`、`app → adapters`），由 `tests/test_layering.py`
  用 AST 解析强制，规则不再只写在文档里。
- 加网盘从「改 `client_factory` 的 if/else」变成
  「写一个 `ProviderFactory` + 注册一行」。
- 旧模块路径（`models` / `errors` / `client_factory` / `flow`）保留为转发垫片。

### 自检

- `doctor` 的二维码项改成**当场生成一张码再解它**，不再是「模块在就算 OK」。
  （原来查 `tests/assets/qr_quark.png`，打包后那个路径不存在，
  永远报「无夹具」，等于没验证。）
- release.yml 增加产物断言：不许残留 cv2/onnxruntime/numpy，
  必须有 zxing-cpp/tesserocr/tessdata，且 doctor 必须真的解出码。

### 文档

- `docs/decisions-packaging.md` / `docs/decisions-architecture.md`：
  拆分并记录本轮全部实测事实（F1~F14）与决策（D1~D11）。
- AGENTS.md 从 161 行压到 115 行，长段细节挪进 `docs/`。


更早的版本（0.3.6 及以前）见 [docs/CHANGELOG-archive.md](docs/CHANGELOG-archive.md)。
## 0.3.6

**配置百度登录态现在只要一条命令。** 同时修正 README 里一堆百度支持之前的旧信息。

### 新增

- **`DownloadHelper.exe --login`** / **`dl-helper login`**：弹出输入框收 BDUSS 与
  STOKEN，**当场验证登录态是否真的完整**（能否取到 bdstoken），然后写进用户级
  环境变量。不用再开环境变量面板手敲一长串。
- **`credential_store.py`**：验证与保存逻辑只有一份，CLI 与托盘共用，
  避免两处各写一份以后漂移。

### 修复（文档）

- README 的「已知限制」还写着「**仅支持夸克网盘**」——百度支持早就加了，
  这条会让人以为百度不能用。已改成同时支持两种网盘，并写清大文件的凭证要求与限速。
- README 补上「什么时候需要配凭证 / 怎么配 / 怎么取消」完整一节，
  含取 BDUSS/STOKEN 的具体步骤（F12 → Application → Cookies）。
- README 的项目结构补上 `baidu.py` / `flow.py` / `qr.py` 等新模块。

### 修复（代码，都是实测撞出来的）

- `login` 验证时用 `BaiduClient("1")` 会在 `parse_share_link` 里炸掉，
  必须给合法占位链接。
- `sys.stdin` 为 `None` 时 `input()` 抛的是 `RuntimeError` 而不是 `EOFError`，
  整个命令会崩；两种都兜住。
- 空输入时退出码错。

### 测试

- 297 passed。新增 `win64/tests/test_login.py` 5 条，注入 bug 精确失败。

## 0.3.5

**修复打包后图片识别完全不可用**——这是我之前"体积优化"造成的。

### 修复

- **numpy 的 BLAS 后端被误删**：`dlhelper.spec` 的 `_DROP_BINARY_KEYWORDS` 里有
  `libscipy_openblas`，但那个 19.6MB 的 DLL 名字虽带 scipy，**实际是 numpy 的
  BLAS 后端**，是 `numpy/_core/_multiarray_umath` 的硬依赖。删掉后 numpy 直接起不来：
  ```
  DLL load failed while importing _multiarray_umath: 找不到指定的模块
  ```
  于是 cv2 和 rapidocr 连锁 ImportError，界面报的是
  「未安装 OCR 依赖，No module named 'rapidocr'」——**极具误导性**，
  因为 rapidocr 明明在包里。
- **onnxruntime 的 DLL 没被打包**：PyInstaller 的 hook 只建了空目录，
  缺 `onnxruntime.dll`(21.6MB) 与 `onnxruntime_pybind11_state.pyd`(22.4MB)。
  现在 spec 显式收集 `onnxruntime/capi` 下的 DLL。

### 新增

- **`dl-helper doctor`** 与 **`DownloadHelper.exe --doctor`**：逐项报告
  二维码 / OCR / 下载器是否可用。打包后出问题时，一眼能分辨是「模块缺失」
  还是「DLL 缺失」，不用再猜。

### 说明

- 托盘包体积从 110MB 增至 **294MB**，这是 OCR（含 onnxruntime 与 numpy BLAS）
  能正常工作的必要代价。
- 命令行版 `dl-helper.exe` 仍然不带 OCR（spec 刻意裁剪以控制体积），
  这是设计意图；`doctor` 会明确把它报出来，不会假装可用。

### 测试

- 292 passed。新增 `win64/tests/test_doctor.py` 5 条。

## 0.3.4

修复图片识别丢提取码（真实场景必踩）。

### 修复

- **二维码给链接、OCR 给提取码，两者要合并**：分享截图里二维码通常只放链接
  （`https://pan.baidu.com/s/1xxxx`），提取码印在旁边的文字上（`pwd: rh5v`）。
  旧逻辑二维码一命中就返回，OCR 明明已经读出提取码也会被丢掉，
  用户拿到的是「有链接但没提取码」，还得自己手输。
- **`extract_from_text` 没有链接时不抽提取码**：它是「先找链接再找提取码」，
  没有链接就整个返回空。OCR 读到的正是一段没有链接的 `pwd:rh5v`，
  于是提取码被彻底丢弃。新增 `find_loose_password` 处理这种情况。

实测（模拟真实分享截图：二维码 + `pwd: rh5v` 文字）：
```
netdisk=baidu  key=1wefrFWVGb7XtGiEtlAP2vg  pwd='rh5v'
```

### 测试

- 287 passed。新增 2 条：提取码合并、孤立提取码抽取。注入 bug 会精确失败。

## 0.3.3

修掉 v0.3.2 发布失败的原因（测试夹具没入库），同时把这类问题在本地拦住。

### 修复

- **测试夹具没进仓库**：`.gitignore` 里的 `*.png` 把 `win64/tests/assets/qr_quark.png`
  一起忽略了。本地跑 283 passed，CI 上 4 条图片识别测试全挂
  （`图片不存在：.../win64/tests/assets/qr_quark.png`），发布门禁因此拦下了 0.3.2。
  现在放行 `!win64/tests/assets/*.png` 并让夹具入库。
- **新增 `win64/tests/test_fixtures_committed.py`**：扫测试源码里引用的
  `win64/tests/assets/` 文件，逐个确认「存在」**且**「被 git 跟踪」。
  「存在但没入库」正是这次事故的形态——本地绿、CI 红，最难查。

> 0.3.2 的 tag 因为发布失败留在了失败提交上，没有生成 release 记录；
> 内容等价于 0.3.3，用 0.3.3 即可。

## 0.3.2

**百度大文件现在真的能下了。** 之前判定「大文件对免费账号走不通」是错的，这次实测推翻。

### 修复（重大）

- **打通百度大文件下载**：50MB 以上的分享文件走「转存到你自己的网盘 + 取直链」，
  实测 158MB 文件拿到真实直链并 `206` 下到字节。
  曾经的错误结论「被非会员权限挡住（errno=31021）」是参数形态导致的误判——
  `31021` 官方定义是 `network error`，错在把 fs_id 递给了要求「路径」的 `target`。
- **转存链路三个真坑**：
  - `/disk/home` 登录**正常**时也会 302 到 `/disk/main`（站内跳转）。旧代码只看
    状态码就抛「没登录」，把整条路径挡死。现在跟随跳转后判断是否落在 passport。
  - 302 的响应体是空的，sign 在跳转后的页面里。新版页面可能已无 sign，
    此时不带 sign 也能转存（不能传空串）。
  - `errno=2 文件已存在` 不是失败。之前转存过同一文件就会这么回，
    现在直接用文件名拼路径取链。

### 说明

- **剩余限制只有速度**：免费账号约 100–300 KB/s，建议并发 1、单次 Range ≤5MB
  （超了回 `errno=31326`）。3.8GB 分卷在此速度下要数小时。这是「慢」，不是「下不了」。
- 大文件需要先配 `DLHELPER_BAIDU_BDUSS` 与 `DLHELPER_BAIDU_STOKEN`（两者都要）。

### 测试

- 283 passed。新增 `win64/tests/test_baidu_transfer_path.py` 6 条，覆盖 302 站内跳转、
  passport 判断、缺 sign、文件已存在。注入 bug 会精确失败。

## 0.3.1

修掉「界面说正在下载、实际一个文件都没下」的假状态。

### 修复

- **状态不再把「已解析」说成「正在下载」**：真实事故（2026-12-10）——用户贴了
  5 个 3~4GB 的百度分卷，文件树解析成功，但每个文件取直链都失败（百度不对
  >50MB 的文件签发直链）。界面上却一直显示「正在下载 5 个文件」，而 Ghost
  Downloader 任务列表是空的，用户等了半天什么也没下。
  根因：`_handle_share_interactive` 只把进展 `print` 到控制台，而托盘是
  windowed exe，根本没有控制台，失败完全不可见。
  现在：解析完成只说「已解析 N 个文件，等待勾选」；只有真正提交到下载器
  才说「正在下载」；失败时明确报出原因（例如「百度未签发直链（3.21GB）」）。
- **失败原因会传到界面**：`download_tree` 的 events 原来只记文件名，
  现在带上错误信息，`_failure_hint` 才能取到一句话说明。

### 内部调整

- 流程编排从 `cli.py` 拆到 `flow.py`，`make_client` 拆到 `client_factory.py`
  （`cli.py` 超过项目 20KB 上限，且拆开可打断 cli ↔ flow 的循环导入）。
  旧的 `cli.parse_share_only` / `cli.download_tree` 调用点全部照常工作。

### 测试

- 256 passed。新增 `win64/tests/test_status_honesty.py` 4 条：全部失败时不能说
  「正在下载」、解析完成只能说「已解析」、真提交了才能说「正在下载」、
  解析失败要报给界面。注入 bug 会精确失败 2 条。

## 0.3.0

新增**百度网盘分享解析**，除夸克外多支持一个网盘。同时修掉「产物比源码旧」这类
在二进制管道上没人发现的问题。

### 新增

- **百度网盘（pan.baidu.com）分享解析**：走原生协议，不依赖任何第三方解析站。
  链路是 `wxlist` → `tplconfig`（服务端签发 sign）→ `sharedownload` → 解 302 拿到直链。
  参考 `yuantuo666/baiduwp-php` 的实测实现，转存签名移植自 `qjfoidnh/BaiduPCS-Go`。
- **托盘与命令行都认两种链接**：复制 `pan.baidu.com/s/1xxxx` 或 `pan.quark.cn/s/xxxx`
  都能自动处理，提取码从链接文本里抽，不会串到相邻链接上。
- **免登录解析成立**：客户端先 `GET pan.baidu.com` 拿一份匿名 Cookie（BAIDUID 等），
  带上去之后才能通过百度的无状态拦截。不配任何凭证也能列出文件树。
- **可选的登录态增强**：`DLHELPER_BAIDU_BDUSS`（可填整段 Cookie 或 `BDUSS=xxx`）。
  配上之后中小文件的直链才真的能下下来。

### 修复

- **`--help` 文案漏写百度**：一直写着「夸克网盘分享解析」，用户第一眼看到会以为不支持百度。
  现在补成「夸克 / 百度网盘分享解析 Quark / Baidu」。
- **发版自检能拦住「产物比源码旧」**：dist 里曾出现过 11-23 构建的 exe，而百度支持
  12-10 才加，源码测试全绿、发出去的包却没有百度。现在 `release.yml` 构建完直接跑产物，
  验 `--help` 里的 ASCII 标识 `Baidu` 和 `errtype=mis_105`（百度专用字段），不过就拦下发布。
- **校验步骤漏 `exit 0`**：步骤内故意失败的命令会把退出码留给 PowerShell，
  即使检查通过也判失败。现在补上，并加了静态检查防止再犯（这个坑两年内踩过两次）。

### 已知限制

- **约 50MB 以上的文件下不了**：`sharedownload` 只回加密串，百度不向分享接口签发大文件直链，
  与登录与否无关。转存能成功，但从自己网盘取链会被非会员权限挡住（`errno=31021`）。
  这是百度侧的产品策略，第三方站点能下是因为它们自己养着会员账号池。
- **不配 BDUSS 时，匿名拿到的直链签名被标成「一小时前签发」**，CDN 判过期（`31360`）。
  能解析、下不动，所以「像夸克一样纯免登录下载」对百度不成立。

### 测试

- 252 passed。新增 `win64/tests/test_packaging.py`：锁 spec 的 `hiddenimports` 必须含百度模块、
  锁 `--help` 文案、锁发版自检的存在、锁 pwsh 步骤以 `exit 0` 结尾。
  每条都注入 bug 验证过会失败。

## 0.2.3

修掉一个只在 CI 上偶发的测试失败（0.2.2 因此没能发出来）。

- **提示状态测试依赖时序**：跨线程信号要排队到主线程，CI 机器上比本地慢，
  「提交任务后立刻断言」会偶发失败。改为 `pump_until` 轮询到条件成立（带超时），
  语义不变，但不再依赖机器快慢。注入 bug 验证过：拆掉刷新逻辑仍是 2 failed。

## 0.2.2

修掉 release workflow 的门禁 bug（0.2.1 因此没能发出来）。

- **门禁步骤漏 `exit 0`**：`$output = uv run ... pytest` 这一行的退出码
  会变成整个 step 的退出码。Qt 在 offscreen 下可能返回 1，于是
  pytest 明确输出 `182 passed`，步骤仍被判 `exit code 1`，
  构建被自己挡住。`tests.yml` 的通过分支本来有 `exit 0`，这边漏了。

## 0.2.1

发布流程改为 tag 触发自动构建，并修掉一个会让 CI 与打包都失败的隐患。

### 修复

- **`dlhelper.spec` 从未入库**：`.gitignore` 的 `*.spec` 把它当 PyInstaller
  临时产物忽略了。后果是 clone 之后**无法打包**，release workflow 也会
  `FileNotFoundError`。现在用 `!dlhelper.spec` 放行。
  这个问题第一次跑 release workflow 就被门禁拦住了，没有把坏包发出去。
- **图标测试依赖工作目录**：`win64/tests/test_icon.py` 用的是相对路径，
  从别的目录跑 pytest 会 FileNotFoundError。改为按 `__file__` 定位仓库根。

### 新增

- **`.github/workflows/release.yml`**：push `v*` tag 自动构建并发布。
  门禁解析 pytest 输出（Qt 在 offscreen 下退出码不可靠）；
  构建后校验两个 exe 都在、图标进包、CLI 能 `--help`，再压缩上传。
  手动 `workflow_dispatch` 只跑构建留 artifact，不会覆盖已有 release。

## 0.2.0

修复托盘下载从未真正生效的问题，并补上应用图标。

### 修复

- **托盘下载秒失败**：`download_tree()` 漏了 `from .downloader import Downloader`，
  而 `cli.py` 其余入口都在函数内 import、模块级没有这个名字，
  结果是推送下载器那一步直接 `NameError`，一个字节都没下。
  日志只有一行 `下载失败: name 'Downloader' is not defined`。
- **41020 转存文件token校验异常**：解析与下载各开一个 `QuarkClient`，
  而夸克的 `fid_token` 与 `stoken` 是同一次会话绑定的。现在把 stoken
  从解析阶段带到下载阶段（`parse_share_only(..., return_session=True)` +
  `client.adopt_session()`），不再重新取 token。
- **状态提示撒谎**：主窗口的「后台有任务在执行」读的是 `runner.busy`，
  而任务结束不会通知界面，只靠 `set_status` 刷新会让它一直挂着。
  现在订阅 `started/finished/failed` 信号，并用低频定时器兜底。
- **账本路径漂移**：托盘把账本写成相对路径 `.dlhelper/ledger.json`，
  打包后从任意目录启动就会写到各处，去重记录形同不存在。
  改为固定到配置目录（尊重 `DLHELPER_HOME`）。

### 新增

- **应用图标**：Fluent 风格，配色取自界面主色 `#0078D7`，
  含 16/24/32/48/64/128/256 各档。托盘、主窗口、两个 exe 均接入。
  图标由 `tools/make_icon.py` 程序生成，改配色重跑即可。
- **提交钩子**：`scripts/pre-commit` 拦下超过 20KB 的提交文件，
  提醒按功能拆分（agent 读文件是整份读进上下文的）。

### 工程

- 测试 165 → 182 项。新增 `win64/tests/test_tray_download_path.py`
  （托盘下载链路、stoken 会话、状态提示、账本路径）与 `win64/tests/test_icon.py`。
- 清理 47 个无引用的一次性脚本与 5 处死代码。
- `docs/architecture.md` 从 485 行压到 64 行，里程碑流水账并入测试与决策记录。

## 0.1.0

首个可用版本，完成从手动五步到一键的替换。

### 能力

- **解析层**：直接调用夸克网盘分享接口（token → detail → preview/download），
  无需转存、无需会员、不占用网盘配额。
- **大文件支持**：超过 10 MiB 的文件走 H5 预览路径获取公开 CDN 直链，
  实测 3.66 GB 视频可正常 Range 下载，有效期约 21 小时。
- **下载器集成**：封装 Ghost Downloader 的 `ghd` 命令行（probe/add/tasks/task/remove）。
- **调度层**：本地账本去重（ghd 本身不查重）、失败重解析重推、排队超时检测。
- **勾选界面**：PySide6 图形窗口与终端交互两套实现，能力一致。
- **托盘常驻**：复制链接即处理，支持 OCR 识别截图里的链接与提取码。
- **打包**：PyInstaller 产出 `dl-helper.exe`（命令行）与 `DownloadHelper.exe`（托盘）。

### 实测确认的技术事实

| 文件大小 | 取直链方式 | 结果 | 有效期 |
|---|---|---|---|
| 任意 | `rich_text/preview` (fr=h5) | 公开 CDN，免鉴权 | ≈ 6~23 小时 |
| ≤ 10 MiB | `/file/download` 访客 | 需同会话 Cookie | ≈ 4 分钟 |
| > 10 MiB | `/file/download` 访客 | 返回 23018 大小限制 | — |

### 已知限制

- 仅支持夸克网盘。
- 归档文件（.rar/.7z）走 H5 路径尚未用真实样本验证（按 fid 签发，风险较低）。
- 加密分享（提取码）的完整链路待更多样本验证。