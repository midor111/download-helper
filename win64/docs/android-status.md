# 手机版状态：哪些验证过，哪些没有

> 这份文件的唯一职责是**不撒谎**。写了「已验证」的，都有能复跑的命令；
> 没写的，就是没验证过。

> **2026-12-15 本轮**（较早轮次保留为历史记录）：
> - 新增最近解析/队列记录删除（单条/清空，非模态确认；仅本机记录，不影响 GD 任务与另一类记录）与设置页应用内检查更新 → 下载 → 系统安装器流程。
> - 离线验证：`android/jvm_test.ps1` 27 条全通过（纯 JVM 实际运行更新解析/HTTP 分页/重定向/摘要/截断/缓存与记录规则）；注入验证：路径拦截失效→1 failed、摘要校验失效→2 failed、队列 ID 水位失效→1 failed、单条删除误清空→1 failed、APK 漏安装权限→1 failed；恢复后均通过。
> - 构建验证：`build_apk.ps1` 成功；versionCode 800004 / versionName 0.8.0；APK `dist-android/DLHelper-0.8.0-arm64.apk` 与 build 输出一致；aapt2 权限为 INTERNET + CAMERA + REQUEST_INSTALL_PACKAGES；apksigner verify 通过；新类在 dex。
> - **未真机验证**：真机删除交互、真实 GitHub 更新下载、系统安装授权/覆盖安装、固定签名升级连续性（本机无 adb 设备，且测试密钥生成命令被环境安全策略拦截）。
> - **待仓库管理员配置**：`release.yml` 正式发布需配置四个 Android 签名 Secrets（见 android/README.md）；本地构建仍是 debug 签名。2026-12-15 核对 GitHub 仓库 Actions Secrets 为 0 项，因此固定签名发布暂被阻塞，未降级用 debug 签名发布。可运行 `pwsh -NoProfile -File tools/release/setup_android_signing.ps1` 一键生成并配置（密钥库保存在仓库外）。

## 2026-12-14 晚：界面重置落地（v2 设计稿 → 代码）

按已确认的 v2 设计稿落地了首页 / 文件选择 / 设置 三屏 + 底部导航（下载 / 队列 / 设置）；视觉 token 与组件工厂见 `ViewKit.kt` / `Widgets.kt`（示意图草稿已删除，代码是唯一出处）。
**这版只做了编译与静态测试，还没有第二张真机截图**；下面的真机证据来自重置之前的旧界面。

| 项 | 结果 |
|---|---|
| 新代码编译打包 | `BUILD SUCCESSFUL`，APK 32.3 MB，`apksigner verify` 通过（debug 签名） |
| 新界面类在包里 | `classes3.dex` 含 HomePage / FilePickerPage / QueuePage / SettingsPage / LocalStore / WidgetsKt / ViewKitKt |
| 矢量图标在包里 | 16 个 `ic_*.xml` 均已编进 APK |
| 静态测试 | `pytest win64/tests/test_android_*.py` 66 passed；全量 `uv run pytest tests -q` → **490 passed, 4 skipped** |
| 单文件大小 | 全部 ≤ 20KB（最大 MainActivity.kt 18.8KB） |
| 真机外观与交互 | **未验证**——需要装机截图核对 |

新增但尚未真机验证的行为：最近解析/队列本地记录（SharedPreferences）、带令牌的「测试连接」（hello→hello_ack）、
筛选用非模态 PopupMenu、系统返回键回首页。

### 第一轮真机反馈后的修复（2026-12-14 20:12，用户截图）

- **顶部**：标题压进状态栏、状态栏图标白字看不清 → 新增 `SystemBars.kt` 的 `applyEdgeToEdge`：
  系统栏透明 + 深色图标 + 容器按 systemBars/displayCutout 加 padding（状态栏区域显示页面底色）。
- **底部**：手势导航条过底部 Tab 错位 → 同一处 inset 适配 + Tab 栏改自适应高度（不再写死 78dp）。
- **按钮**：「改地址和令牌」被折成两行并裁切 → 改为 `pillButton`（图标+文字单行居中一组、等宽平分）。
- 以上已构建验签通过；修复后的真机外观**仍待用户装机截图确认**。
扫码识别、相册识别、百度登录、剪贴板自动监听仍**未实现**，对应按钮是占位（用 Toast 说明）。

### 第二轮真机反馈：两个按钮不在同一条线上（2026-12-14 20:33）

用户截图显示「测试连接」「改地址和令牌」一高一低、右侧仍折成两行。核对发现：
- 截图里蓝按钮图标贴着左边缘、文字居中，是**旧包**（`secondaryButton` compound drawable）的形态；
  但 20:19:37 构建的 APK 里已编入 `PillButton`，说明截图来自安装前的版本 → 请确认装的是最新包。
- 新代码也有隐患：360dp 窄屏下每枚按钮仅约 133dp，右侧 6 字 + 图标 + 内边距按旧尺寸会超出，仍可能裁字。

修复（`Widgets.kt` / `SettingsPage.kt`）：
- 两个按钮统一走新常量：高度 46dp、内边距 6dp、图标 16dp、图标间距 6dp、字号 13sp（可自动缩到 10sp）、右侧等宽占位让图标+文字一组严格居中；去掉权重，宽度由父容器 `weight=1` 等分。
- 承载行显式 `gravity = Gravity.CENTER_VERTICAL` + `isBaselineAligned = false`，两按钮同高、同宽、顶底对齐。
- 回归测试：`test_settings_action_buttons_share_one_baseline`（同一行/同高/等宽/垂直居中）与
  `test_settings_action_buttons_fit_narrow_screen_on_one_line`（按真实常量复算 360dp 下文案预算）。
  已做注入验证：去掉垂直居中/基线对齐 → failed；去掉 weight → failed；字号调到 17sp → failed；恢复后 6 passed。
- 全量 `uv run pytest tests -q` → **491 passed, 4 skipped**；APK 重建 32.3 MB、`apksigner verify` 通过、`PillButton` 在 `classes3.dex`。
- 修复后的真机外观**仍待用户装机截图确认**（本机无 adb 设备，无法替你截图）。

### 第三轮：按钮字号调小 + 四个占位功能落地（2026-12-14 20:55）

用户真机截图确认按钮仍然错位、右侧折成两行，要求「字号改小一号」并「继续做接下来的功能」。
根因确认：截图里蓝按钮图标贴左、文字居中，仍是旧界面（`BridgeSettings` 时代）的样式；
仓库里 `dist-android/DLHelper-0.1.0-arm64.apk` 停在 16:36，README 指向的正是它——之前几轮
重建只更新了 `android/app/build/...`，分发包一直是旧包，所以装上去看不到任何新修复。
**已修**：`android/build_apk.ps1` 构建后自动复制到 `dist-android/` 并校验两份 SHA256 一致。

本轮改动：
- **字号**：`PILL_LABEL_SP` 13sp → **12sp**（可自动缩到 9.5sp），字号余量更足；测试预算同步。
- **扫码**：首页「扫二维码」→ `ScanPage`（CameraX Preview + ImageAnalysis，`setOutputImageRotationEnabled(true)`），
  `QrDecoder` 用 ZXing core 纯 Java 离线解码；命中后填回首页输入框并提示「点解析」。
  权限只加 `CAMERA`，没有用依赖 GMS 的 ML Kit。
- **相册/分享识别**：首页「从相册识别」走系统选择器（GetContent，无存储权限）；
  Manifest 增 `ACTION_SEND image/*`；两者都经 `ImageRecognition` 后台解码二维码，失败给可读原因。
- **百度登录**：设置页「去登录」→ `BaiduLoginPage`（整页非模态）：粘贴 BDUSS/STOKEN（或整段 Cookie）
  → Python 侧 `verify_baidu_login`（复用桌面端同一判据：能取到 bdstoken）→ 通过后
  `SecurePrefs` 用 Android Keystore AES-256-GCM 加密落盘 → 注入 `DLHELPER_BAIDU_BDUSS/STOKEN`
  进程环境（`BaiduClient` 原本就读这两个变量，解析层一行未改）；可退出登录清除。
  已登录时 `limits_of("baidu")` 不再提示「暂不支持登录」。
- **剪贴板监听**：设置页开关可用并持久化；事件驱动（`OnPrimaryClipChangedListener`，不轮询），
  只在首页且复制内容像网盘分享链接时自动填入并提示「点解析」；界面如实写明仅前台生效。
- **解析层**：只在 `mobile.py` 追加 4 个组装函数与登录态判断，解析层未改。

验证（离线/静态，本机）：
- 全量 `uv run pytest tests -q` → **518 passed, 4 skipped**；其中 `test_android_features.py` 12 条、
  `test_android_mobile_login.py` 6 条为新增；注入验证：去掉 CAMERA 权限 / 去掉 image 分享过滤 /
  凭据明文 putString / 剪贴板出现 Timer 字样 各 1 failed，恢复后 12 passed；
  mobile.py 去掉注入或去掉环境恢复各 2 failed，恢复后 6 passed。
- APK 重建：33,613,026 字节；`apksigner verify` 通过；`build` 与 `dist-android` 哈希一致
  `3CC27F93…236EF`；dex 含 PillButton / BaiduLoginPage / ScanPage / QrDecoder / SecurePrefs /
  ClipWatcher / ImageRecognition / MainFeaturesKt 及 ZXing、CameraX 类；`aapt2` 权限只有
  INTERNET 与 CAMERA；`app.imy` 的 `mobile.pyc` 含 4 个新登录函数。
- 单文件 ≤20KB（最大 MainActivity.kt 19.4KB）。

**未验证（需真机）**：CameraX 实际取帧/旋转/连续扫码、Keystore 加解密落盘、Python 验证真实百度凭据、
剪贴板事件在具体 ROM 上的行为、系统选择器返回 Uri 的读取——本机无安卓设备（`adb devices` 为空），
以上只做了编译与静态/离线验证，不声称真机可用。

### 第四轮：真机确认按钮与扫码正常；修百度账号点「去登录」不出表单（2026-12-14 21:04）

用户真机截图（20:57，装的是 20:53 的分发包）确认：
- **设置页两个按钮已正常**：同一水平线、等高、图标+文字居中、单行不换行——前几轮问题的根因就是装了停在 16:36 的旧分发包，现构建脚本已自动同步，此问题关闭。
- **扫码功能用户确认可用**（"二维码扫描功能我试过了也能使用"）。
- **百度账号还无法登录**：百度账号页能看到状态卡与说明卡，但点「去登录」后没有出现 BDUSS/STOKEN 输入框。

根因：`BaiduLoginPage.showForm()` 末尾调 `refresh()`，而 `refresh()` 里写着
`if (!logged) formBox.removeAllViews()`——刚建好的表单被当场清掉，看起来毫无反应。
修复（`BaiduLoginPage.kt` / `MainFeatures.kt`）：
- `refresh()` 只更新状态徽标、说明文案与按钮文字，**不再清空表单**；表单只在退出登录 / 保存成功时清空。
- 新增 `onShown()`：进入页面时未登录就直接展示表单（不用再点一次）；设置页入口 `openBaiduLogin()` 先切页再调 `onShown()`。
- 已登录时页内按钮文字变「重新登录」，点击仍可再次唤出表单。
- 回归测试 `test_android_features.py::test_login_form_survives_refresh_and_opens_on_entry`：
  做过注入验证——把清空语句塞回 `refresh()` → failed；`onShown()` 不调 `showForm()` → failed；
  入口改回只调 `refresh()` → failed；恢复后 13 passed。
- 全量 `uv run pytest tests -q` → **519 passed, 4 skipped**；APK 重建于 21:04:59，
  33,613,026 字节，`apksigner verify` 通过，build 与 dist-android 哈希一致
  `4068338B…5ADB4`。
- 真机表单显示与真实百度凭据验证**仍待用户装机确认**（本机无 adb 设备）。

### 第五轮：一批体验收尾（2026-12-14 21:12，一次装包统一测）

用户确认按钮正常、扫码可用后，要求"继续完善功能我一次测试完"。这一批：
- **百度退出登录真正退出**：以前登录页退出只清 Keystore 存储，没清 Python 进程环境
  （本进程里 `DLHELPER_BAIDU_BDUSS/STOKEN` 还在，取链仍算已登录）。现在统一走
  `logoutBaidu()`：清 SecurePrefs + 调 `clear_baidu_login()` 清进程环境 + 刷新两处界面。
- **整段 Cookie 自动拆开**：以前界面文案说"整段 Cookie 也可以直接粘，会自动拆开"，
  但前端 `if (b.isEmpty() || s.isEmpty())` 就把只贴一框的用户拦死了。新增 Python 侧
  `normalize_baidu_login()`（复用桌面端 `_normalize_bduss/_normalize_cookie_value` 的同一规则），
  两个框任意一个贴整段 Cookie 都能拆出 BDUSS 与 STOKEN，缺项给出缺哪个；`verify_baidu_login`
  先规范化再验证，并把规范化后的值回传，Kotlin 用返回的值加密保存与注入（两边口径一致）。
  登录页 STOKEN 框标「可留空」；未登录时不再显示无意义的「退出登录」。
- **冷启动注入兜底**：`reportPing()` 确认 Python 就绪后再调 `restoreBaiduLoginNow()` 注入一次，
  避免 Activity 启动时 Python 还没起来导致注入丢失。
- **扫到/选到二维码自动解析**：`handleRecognizedText()` 填回输入框后直接 `startParse()`，
  不用再手动点「解析」；提示改为「已识别分享内容，正在解析…」。剪贴板监听与文本分享仍然
  只填入并提示（那个场景确实要用户确认）。
- **扫码页可用性**：新增顶部栏「返回 + 对准分享二维码」与底部取景提示；不再整屏压暗；
  权限被拒时给「重新授权」按钮与「去系统设置开启相机」入口；`onShown()` 幂等、`release()` 幂等。
- **生命周期**：`onResume()` 按开关挂载剪贴板监听、`onPause()` 卸载；
  `onDestroy()` 释放相机、剪贴板监听、`baiduScope` 与 `scope`。

验证（离线/静态）：
- 全量 `uv run pytest tests -q` → **528 passed, 4 skipped**。
- `test_android_mobile_login.py` 10 条（新增整段 Cookie 拆分、缺项报错且不回显凭据、
  verify 返回规范化值、缺项不发起网络）；`test_android_features.py` 18 条（新增退出清进程环境、
  保存用规范化值、自动解析、扫码页返回/权限重试、剪贴板前后台生命周期与 onDestroy 释放）。
- 注入验证：normalize 不拆整段 Cookie → 2 failed；verify 不返回规范化值 → 1 failed；
  logout 不清 Python 环境 → 1 failed；识别后不自动解析 → 1 failed；onPause 不卸载监听 → 1 failed；
  保存用用户原文 → 1 failed；扫码页返回无动作 → 1 failed；恢复后全部通过。
- APK clean 重建并同步 dist：**21:12:07，32,608,364 字节（31.1 MB），SHA256 `4F06AFDB…A90239`**，两处哈希一致，`apksigner verify` 通过；权限仅 INTERNET + CAMERA；
  dex 含 `logoutBaidu` / `restoreBaiduLoginNow` / `onResume` / `onPause` / `bottomTip` 与系统设置 Intent；
  `app.imy` 里 `mobile.pyc` 含 `normalize_baidu_login`。

**仍未真机验证**：整段 Cookie 在真机上的拆解与真实百度凭据验证/转存、权限被拒后的重新授权流程、
扫码页新顶部栏在刘海/手势条下的观感、onPause/onResume 切换时剪贴板监听的实测行为——本机无 adb 设备。

## 已验证（可在本机复跑）

| 项 | 证据 | 复跑方式 |
|---|---|---|
| APK 能构建 | `BUILD SUCCESSFUL`，29.9 MB | `pwsh -File android/build_apk.ps1` |
| APK 签名有效 | `apksigner verify` 通过 | 见 `android/build_apk.ps1` 产物 |
| 包信息正确 | `io.github.downloadhelper.mobile`、minSdk 26、targetSdk 35、arm64-v8a | `aapt2 dump badging` |
| Python 运行时在包里 | `lib/arm64-v8a/libpython3.12.so` + `assets/chaquopy/*.imy` | 解包 APK |
| 解析代码在包里 | `app.imy` 238 KB、55 个 `.pyc`，六网盘齐全 | `win64/tests/test_android_packaging.py` |
| 依赖在包里 | `requirements-common.imy` 含 httpx / Crypto / h11 / httpcore | 解包 APK |
| 六网盘链接识别 | 六种真实链接形态逐一返回正确 key | `mobile.extract()` + 回归测试 |
| 桥接报文格式 | 桩（按 GD 源码逐字段实现）接受 `hello`→`create_task` | `win64/tests/test_android_bridge_protocol.py` |
| Kotlin 与协议一致 | 字段名/端口/顺序逐字断言 + 复制品行为验证 | `win64/tests/test_android_kotlin_parity.py` |
| 桌面无回归 | 466 passed, 4 skipped | `uv run pytest tests -q` |

## 真机已验证（2026-12-14，用户截图举证）

| 项 | 结论 |
|---|---|
| APK 能安装并启动 | ✅ 装上了、打开正常，界面渲染无误 |
| Python 运行时能初始化 | ✅ 状态栏显示「已注册 6 个网盘」，说明 `ping()` 真的执行了 Python |
| 真实网盘解析 | ✅ 夸克分享解析成功，列出「夸克网盘使用指南.pdf」1004.67KB |
| 链接识别 | ✅ 整段「我用夸克网盘给你分享了…」文案被正确抠出 url |
| **GD 安卓端在 14370 监听** | ✅ 截图确认「正在端口 14370 上等待扩展连接」——这就是之前最大的未知，**已销** |
| 配对令牌可取 | ✅ GD 设置里能复制令牌（形如 `LrgPPHF…`）|

## 已修复的真机缺陷

**发送按钮在真机上完全不可见（P0）。** 用户勾选文件后找不到「取直链并推给
Ghost Downloader」——因为 `primaryButton` 把宽度写成了 `0` 并依赖 `weight`，
而它被 addView 到**竖直**的 `fileList` 里：weight 在竖直容器里分配的是高度，
宽度保持 0，按钮成了 0 宽。

构建绿、单元测试绿、装上也能开，**只有真机截图看得出来**。已改为 `MATCH_PARENT`，
并加 `win64/tests/test_android_layout.py` 静态盯住这种写法（做过 prove-it：注入回退写法
会 2 failed，恢复后 3 passed）。

## 桥接端到端已验证（2026-12-14，用户真机截图）

**「填令牌 → 点发送 → GD 建了任务」整条链路真的跑通了。**

界面状态行显示「已推送给 Ghost Downloader：已提交 1 个下载任务」，
文件（夸克「夸克网盘使用指南.pdf」1004.67KB）已作为任务进入 GD。

这一条的意义：桥接不只是「报文按协议写对了」，而是**本机 GD 真的收到了
create_task 并建了任务**。14370 监听、token 鉴权、headers 透传、draft=false
直接入队，这些环节在真实设备上串通了一次。

> 留一句限定：这是**一次**成功样本（夸克、单文件、小文件）。
> 多文件、其他五个网盘、大文件没有同样跑过，别把这一次当成全覆盖。

## 仍未验证

1. **系统分享兜底**——没配令牌时唤起选择器、GD 接住链接，未真机验证。
2. **百度全链路**——直链需要 UA/Cookie，桥接能带；但真实百度链接在手机上
   没跑通过。
3. **百度大文件**（≥50 MB）需要登录转存，手机界面**没有做登录**，这类会失败。
   这不是 bug，是尚未实现（界面上会提前提示）。
4. **其他五个网盘**（UC / 蓝奏云 / 优享 / 小飞机盘 / 百度）在真机上没逐个试过，
   只有夸克有真机证据。
5. **多文件批量推送**——只验证了单文件；多个 create_task 连发时的行为未确认。

## 界面对「做不到」的处理

按任务卡 C4，凡是没把握的一律显式说明，不显示成功：

- 桥连不上 → 提示「此路径尚未在真机验证」+ 退回系统分享
- 没填 token → 说明「已改用系统分享」，并说明填了能带请求头
- 百度这类需要请求头的网盘 → `share_ok=false` + 具体原因文案（字段名回答的是「系统分享能不能用」），并引导用户去配桥接
- 桥接失败退回分享时 → 数出「其中 N 个文件需要请求头，改走分享后会 403」
- Python 起不来 → 直接把异常文案显示在状态栏，不吞掉

## 已知的下一步

1. 拿到一台 arm64 安卓机（Android 8+），装上去跑 `ping`，确认第 1、2 项。
2. 在手机上开 GD，看它有没有监听端口（`adb shell netstat` 或 GD 设置里找）。
   如果没监听，桥接路线要改成「只做系统分享」，并把百度那条如实标成不可用。
3. 根据 2 的结果决定是否给百度补登录（BDUSS/STOKEN）。