# Changelog

## 未发布（2026-12-19）：仓库目录重组与 Windows 端极限优化

**按平台拆分代码并完成分层梳理，行为与入口保持不变。**

- 顶层代码分为 `shared/dlhelper/`（两端共用的解析核心）、`win64/`（Windows 桌面端、入口、资源、测试、工具、文档）与 `android/`（Kotlin 工程 + `python/dlhelper/mobile.py` 桥入口）；`tools/release/` 保留为两端共用的发布工具。
- `shared/dlhelper/`：`core/` 纯数据与异常、`ports/` 协议、`adapters/netdisk/` 网盘适配、`app/` 用例编排，以及共享顶层模块（`quark.py` `baidu*.py` `extract.py` `ocr.py` `qr.py` `models.py` `errors.py` `credential_store.py`）。
- `win64/dlhelper/`：UI 移入 `ui/`、ghd 与下载调度移入 `adapters/download/`、配置/线程/单实例/控制台桥移入 `infra/`、CLI 合并为 `cli/` 包、`flow.py` 在 `app/`；旧顶层模块名保留为 `sys.modules` 别名（不是重复实现），兼容旧 import。
- 运行时仍是同一个 `dlhelper` 合并命名空间（`shared/dlhelper/__init__.py` 扩展 `__path__`）。PyInstaller spec 在 `build/_merged/dlhelper` 合并两源根并避开同名别名覆盖；Android Gradle 的 Chaquopy `srcDirs` 同时挂载 `shared/` 与 `android/python/`。
- 同步更新测试/工具/文档/CI 路径与 `.gitignore` 放行规则；新增 `win64/tests/test_project_layout.py` 守卫目录分区、共享实现唯一性与两端构建挂载；`test_layering.py` 适配双源根与新导入写法。

### Windows 端极限优化：目标与实测

目标是「代码量减半、体积减小、启动提速 80 倍」。实际：CLI 包 −72%，导入级/命令行启动提速约 1.9–4.2 倍，代码约 −38%，GUI 包 −10.5%，托盘 GUI 启动基本持平（瓶颈是 Qt/shiboken 导入）。

- **代码**：26 个顶层别名压成 3 行 `sys.modules` 垫片；`models/netdisks/extract/theme/downloader` 去 dataclass 改手写 `__slots__`，正则预编译缓存；清理 57 个源文件的冗余 docstring、注释与空行，`tray.py`、`tray_main.py`、`cli/*`、`ui/*`、`infra/*` 重写压缩（保留测试断言的符号与文案）。`win64/dlhelper` + `shared/dlhelper` + `win64/tray_main.py` 约 9,593 → **5,895 行**（约 −38.5%，未严格减半）。
- **启动（延迟导入，中位数）**：`QuarkClient` 经 `__getattr__` 懒加载；登录面板、勾选器、主题只在打开时导入；`load/save_last_folder` 移入轻量 `infra/config.py`；网盘注册延迟到托盘分支。`import dlhelper.cli` 105 → **24.9 ms**（约 4.2×）；打包 `dl-helper --help` 181 → **82.8 ms**（约 2.2×）；打包 `DownloadHelper --cli --help` 186 → **149.9 ms**；源码 `main.py --help` 141 → **76.0 ms**。托盘 GUI 约 212 → **211 ms**（基本持平；`PySide6/shiboken6` 导入约 110 ms、纯 Python 空进程约 33 ms，80 倍不可达）。
- **体积（重写 `win64/dlhelper.spec` 并重建 dist）**：CLI 包剔除 `PySide6/shiboken6/PIL/tesserocr/zxingcpp/tessdata/Qt 插件/qrcode`，`Crypto` 只留 AES 所需 7 个扩展，`dist/dl-helper` 93 → **26.1 MB（−72%）**。GUI 包剔除未用 Qt 插件（tls、networkinformation、generic、platforminputcontexts、qsvg/qgif/qtiff 等）与 `PIL` 的 `_avif/_imagingft/_imagingcms/_imagingtk`，`Crypto` 同样只留 AES 扩展，`optimize=2`；`dist/DownloadHelper` 158 → **141.4 MB（−10.5%）**（`tesserocr.libs` 约 56 MB 为 OCR 必需，Qt 主 DLL 约 48 MB 保留）。
- **验证**：`pytest win64/tests -q` → **590 passed**（最终源码与构建后）；`DownloadHelper.exe --cli doctor` 全部 `[OK]`（二维码实测解出、OCR、下载器、6 个网盘）；`dl-helper --help` 正常、`ls` 百度分支返回 `mis_105`。新增基准脚本 `win64/tools/bench/bench_startup.py`，README 过时包体数字已更新。
- **未验证**：GUI 仅 offscreen/单元/打包 smoke，未做真实桌面人工视觉验收；安卓端本次未改（下一步）。

## 0.8.2（2026-12-19）

**Windows 托盘主窗口支持选定输出目录；文件勾选窗口共用非模态选择器。**
安卓应用版本与构建号保持 `0.8.0` / `versionCode 800005`，本次不改安卓功能。

### 新增

- 主窗口显示当前「输出目录」，新增「选择输出目录…」按钮；文件勾选窗口的「更改…」也使用同一个非模态目录选择器，不阻塞界面。
- 选定后立即保存并用于后续下载；取消保留原目录，未选择时继续使用下载器默认目录。
- 配置的起始目录不存在时，从最近的已有上级目录（或系统下载目录）开始选择。

### 修复

- 命令行托盘入口提交时使用界面最新选定的输出目录，不再被启动时的旧目录覆盖。
- 后台更新输出目录后，通过主线程刷新界面目录标签；已在提交的下载保持原目的地。

### 发布与验证

- Windows portable 包版本递增到 `0.8.2`，由 `release` 工作流重新构建、校验并发布；两个 Windows 包为独立版本号。
- 新增 13 项目录选择回归测试；离线全量测试 578 passed。已用真实 Windows 渲染截图核对主窗口与目录选择框。

## 0.8.1（2026-12-17）

**修复 Windows 托盘版无法提交下载任务、失败原因不可见，以及百度失效分享被误报为接口错误。**
安卓 APK 与两个 Windows portable 包一起发布在 `v0.8.1` 下。APK 的安卓应用版本保持 `0.8.0`，
构建号递增到 `versionCode 800005`；Windows 便携版独立使用 `0.8.1` 版本号，不再沿用安卓发布版本。

### 修复

- **Windows 托盘版能真正提交下载**：托盘脱离控制台后，原先进程句柄失效，
  `ghd` 会在提交前因 `[WinError 50]` 失败。现在给子进程显式提供有效的标准输入句柄，
  不再继承已经失效的控制台句柄；启动下载器失败时也会带上可读原因。
- **失败原因可见**：托盘通知与状态栏显示实际的失败原因，日志不再只有失败数量；
  失败后不再立即把状态改回「就绪」。
- **百度失效分享正确归类**：接口返回 `errno=-130`、`errtype=0` 且没有文件数据时，
  明确提示分享已失效或取消；`data` 中确实有文件的兼容响应仍可正常列出。
  APK 与桌面版共用同一份解析代码，因此安卓包也包含这项修复。
- **后台任务的完成时序**：`TaskRunner` 改为在任务真正结束后再发出完成/失败信号，
  窗口隐藏时提示也能在收到信号后清掉，不再把回归测试偶发卡在发布门禁。

### 发布与验证

- 新增回归测试覆盖未配置标准输入时传 `DEVNULL`、启动异常转换、托盘失败提示、百度 `-130` 的失效/有效响应，
  以及任务结束信号到达时 `runner.busy` 已为 `false`。
- 离线全量测试：565 passed；正式包由 GitHub Actions 的 `release` 工作流重新构建与校验，
  同一 Release 除要求的 APK 与两个 Win64 portable zip 外，还附带供安卓应用内更新使用的 `android-update.json`。
- 安卓与 Windows 的版本独立：本次 `BASE_ANDROID_REVISION` 为 5、`versionCode` 为 `800005`；
  Windows 发布门禁使用 `android_version.py --windows-version` 输出 `0.8.1`，不再从安卓修订 tag 推导。
- 安卓沿用固定发布签名；Windows 包是 PyInstaller 目录模式的完整压缩包。

## 0.8.0-android.4（2026-12-15）

**安卓手机版：最近解析/队列记录可删除，设置页应用内检查更新、下载并交给系统安装。** 桌面端行为不变。

### 新增（手机版）

- **删除记录**：首页「最近解析」每条右侧有「删除」，标题右侧有「清空」；队列页每条记录有「删除」，标题旁有「清空」。
  都使用行内二次确认（非模态）。只清本机历史记录，不取消 Ghost Downloader 中已提交的下载，也不影响另一类记录。
  队列记录 ID 使用持久化自增水位，删除或清空后不会复用。
- **应用内更新**：设置页新增「软件更新」卡片，可检查 GitHub 正式 Release、下载并校验安装包，
  再交给 Android 系统安装器确认。更新器校验版本清单、包名、大小与 SHA-256，只允许本仓库可信 GitHub 下载地址及重定向；
  签名不一致会明确提示。不申请存储权限，不静默安装。

### 发布与验证

- Windows 与安卓发布共用同一套更新清单：`tools/release/android_version.py` 管理版本（`0.8.0` / `versionCode 800004` / tag `v0.8.0-android.4`），
  `tools/release/android_manifest.py` 从最终 APK 生成并回验 `android-update.json`，工作流把 APK、更新清单与 Windows 便携包一起发布。
- 离线 Python 回归与纯 JVM 更新/记录行为测试通过；APK 经本地构建、`apksigner verify`、`aapt2` 权限与更新清单摘要校验。
- **尚未真机验证**：真机界面截图与删除交互、真实 GitHub 检查/下载/安装授权、覆盖安装与固定签名升级连续性。
  正式发布工作流需要仓库配置四个固定签名 Secrets（见 `android/README.md`），缺少时会失败而不是退回临时 debug 签名。

## 0.7.0-android.3（2026-12-14）

**安卓手机版界面重置 + 扫码/相册识别/百度登录/剪贴板监听落地。** 桌面端行为不变。

### 新增与改进（手机版）

- **界面重置**：首页/文件选择/队列/设置四屏改为原生 Kotlin 重绘（收件台首页、底部 Tab、卡片式设置页、
  主题色 token 集中在 `ViewKit.kt` / `Widgets.kt`）；修复 Android 15 edge-to-edge 下状态栏与手势条遮挡问题。
- **扫二维码**：首页「扫二维码」进入相机扫描页（CameraX + ZXing core 纯离线解码，不依赖 GMS）；
  扫到分享二维码自动填回并解析。仅新增 CAMERA 权限，不申请存储权限。
- **相册/分享图片识别**：首页「从相册识别」走系统选择器，其他应用 `ACTION_SEND image/*` 也能接住，
  离线解码图片里的二维码，识别失败给可读原因。
- **百度账号登录**：设置页「去登录」进入登录页，粘贴 BDUSS/STOKEN（或整段 Cookie，自动拆开），
  验证通过后用 Android Keystore AES-256-GCM 加密保存并注入 Python 进程，供百度大文件转存取链；
  支持退出登录并同时清除存储与进程内登录态；冷启动在 Python 就绪后补注一次。
- **剪贴板监听**：设置页开关（持久化），事件驱动不轮询，仅应用在前台时生效；只对像网盘分享链接的内容提示。
- **设置页按钮对齐**：修复「测试连接」「改地址和令牌」高低错位/折行，统一 12sp 字号、同高 46dp、等宽平分。
- **构建同步**：`android/build_apk.ps1` 构建后自动同步 `dist-android/` 并校验两处哈希一致；
  修复之前分发目录停在旧包导致装了旧界面的问题。

### 修复

- 百度账号页点「去登录」不出表单（`showForm()` 调用的 `refresh()` 把刚建好的表单清掉）。
- 退出百度登录只清了加密存储、没清 Python 进程环境的问题。
- 单框粘贴整段 Cookie 被前端拦截、与界面文案「会自动拆开」不符的问题。
- 识别到二维码后还需手动点「解析」；扫码页缺可见返回按钮与权限被拒后的重新授权入口。
- 剪贴板监听未严格跟随前后台生命周期、Activity 销毁未释放相机/监听/协程。

### 验证与已知限制

- 离线/静态测试全量通过（528 passed, 4 skipped）；APK 经 clean 重建、`apksigner verify` 通过、
  包内类与 `mobile.pyc` 新入口已核对。
- 真机已验证：界面、扫码、GD 桥接建任务（一次夸克样本）。
- **尚未真机验证**：真实百度凭据的验证/保存/转存、整段 Cookie 拆解、相机权限被拒后的重授权流程、
  剪贴板前后台实测行为、相册/分享图片识别。详见 `docs/android-status.md`。

## 0.7.0

**新增手机版（安卓轻壳 APK）。** 桌面端行为不变。

### 新增（用户能感知的）

- **安卓 APK**（arm64，Android 8.0+）：在手机上解析网盘分享链接，把取到的直链
  推给 Ghost Downloader 安卓版下载。手机端只做「解析 → 取直链」，
  下载仍由 GD 负责，所以不需要文件写入权限。
- 支持从别的应用**分享文本**给 DL Helper，链接自动填入。
- 六网盘链接识别与桌面端**共用同一份代码**（`src/` 直接挂载进 APK，
  没有第二份实现）。
- 推送方式：优先走 GD 的**浏览器桥接 WebSocket**（协议版本 2），
  `create_task` 报文带 `headers`，百度这类需要 UA/Cookie 的直链也能下；
  没配令牌或连不上时退回系统分享，并在界面上说明代价。

### 已知限制（如实记录，未验证的不算通过）

- **尚未在真机上验证**：APK 能构建、能验签、包内容已逐项核对，
  但「装上去能否启动」与「GD 安卓端是否监听 14370」都还没确认。
- 百度大文件（约 50MB+）需要登录后转存，手机界面**未做登录**，这类会失败；
  界面上会提前提示，不会让用户白等。
- 详见 `docs/android-status.md`（已验证 / 未验证）与
  `docs/android-selfcheck.md`（自查记录）。

### 内部

- 新增 `src/dlhelper/mobile.py`：Kotlin 与 Python 之间的唯一入口，
  返回值一律 JSON，异常在 Python 侧兜住、绝不跨边界抛出。
- 新增 `tools/verify/gd_bridge_stub.py`：按 Ghost Downloader 的
  `browser_service.py` 逐字段实现的协议桩。没有真机时，「报文对不对」
  靠它证明，而不是靠肉眼看。
- CI 增加安卓静态检查（协议报文、Kotlin 字段一致性、清单硬约束、20KB 限制），
  不安装 Android SDK；另加 `android.yml`，打 tag 时构建 APK 并作为
  Release 附件发布。
- `tests/test_baidu.py` 拆出 `test_baidu_integration.py`，回到 20KB 以内。

## 0.6.0

**新增四个网盘：UC、蓝奏云、蓝奏云优享、小飞机盘。** 现在共支持六个网盘。

### 新增（用户能感知的）

- **UC 网盘**：认 `drive.uc.cn/s/xxxx` 与 `fast.uc.cn/s/xxxx`。
  先走 H5 预览签发免鉴权直链，失败才退回 `file/download`（与夸克同策略）。
- **蓝奏云**：认 `lanzou.com` / `lanzoui` / `lanzoux` / `lanzoup` / `lanzn` 等域名变体，
  路径是一层（`/iABC123`）。自动处理 `acw_sc__v2` 反爬挑战页。
- **蓝奏云优享**（`ilanzou.com`）与 **小飞机盘**（`feijipan.com` / `feijix.com`）：
  两家接口逐字相同，共用一套实现，差异只有域名与 AES 密钥。
- 主窗口副标题、输入框占位符、托盘启动提示、`--help` 都同步列出六个网盘。
- `doctor` 新增「网盘」一项：逐个验证六家的链接都能被注册表认领。

### 内部

- 新增 `core/netdisks.py`：链接形态的**唯一**定义处，注册表与输入解析共用。
  之前 `extract.py` 自己写了一份正则，出现过「解析器支持了、输入解析没跟上」。
- 新增 `core/signing.py`：AES 签名与 `acw_sc__v2`。密钥惰性解，
  且测试断言解出的明文（抄错一位不会报错，只会让签名全错）。
- 加网盘只动三处，`app/` / `downloader.py` / `flow.py` 一行没改——
  这次是第一次真正按 `docs/architecture.md` 的承诺扩展，验证了那个承诺成立。
- 接口事实与踩坑：`docs/decisions-netdisks.md`。

### 修复

- **取消勾选后，再解析同一条链接没有反应**（真实缺陷，用户实测反馈）。
  现象：第一次解析弹出「选择要下载的文件」，关掉；30 秒内再解析同一个链接，
  选择窗口不再出现，界面停在「已从图片识别到 1 个链接」不动。
  根因：`TrayApp._dispatch` 的 30 秒去重闸门本来是给「剪贴板轮询重复触发」
  兜底的，却把**用户主动发起**的入口（点解析 / 选图识别 / 拖文件 / 菜单
  「立即解析剪贴板」）也一起拦了，直接 `return` 掉，界面什么都不发生。
  现在去重只作用于自动轮询；取消勾选时 `forget()` 清掉该链接的记录。
  由 `tests/test_redispatch.py` 守住（11 条，含「自动轮询仍须去重」的反向断言）。
- **CLI 把新网盘链接全当夸克**（真实缺陷，已修）：`client_factory.make_client`
  是重构前的兼容垫片，只认百度、其余一律 `QuarkClient`。于是
  `dl-helper ls/link/get <UC 链接>` 回「分享已失效: 分享不存在」，
  而同一个链接直接走 Provider 能正常列出文件。现在统一走注册表，
  由 `tests/test_cli_routing.py` 逐家守住。

### 验证

- **UC 已端到端跑通**：真实分享（5 个 rar / 5.75GB）→ 解析 → H5 预览签发直链
  → 推给 Ghost Downloader → **落盘 105,060,795 字节，与声明大小一致**。
- 蓝奏云 / 优享 / 小飞机盘已实现且能连通服务端，尚未用真实分享跑通完整下载。
  详见 `docs/decisions-netdisks.md` 的「已知未验证项」。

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