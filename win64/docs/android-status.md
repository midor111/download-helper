# 手机版状态：哪些验证过，哪些没有

> 这份文件的唯一职责是**不撒谎**。写了「已验证」的，都有能复跑的命令；
> 没写的，就是没验证过。

> **2026-12-31 本轮：端体积优化（Windows 同步去 pycryptodome）**
> - 纯 Python AES 合并进 `shared/dlhelper/core/signing.py`（保留 `core` 零依赖）；`pyproject.toml`/`uv.lock`/`win64/dlhelper.spec`/Gradle pip 都不再带 Crypto。
> - Chaquopy 资产裁剪：`android/prune_python_assets.py` 挂在 Gradle Python 资产生成任务的 `doLast` 上，`gradle assembleDebug` 与 `build_apk.ps1` 自动生效；产物可逆（删 `android/app/build/python` 由 Gradle 重建后再裁）。只保留静态可达 stdlib + arm64 扩展 + encodings/site 依赖；`requirements-common.imy` 去掉 Crypto/anyio/typing_extensions。
> - 去 appcompat/material：`MainActivity : ComponentActivity()`（`androidx.activity:activity:1.8.0`，排除 camera-view 的 appcompat 传递依赖，离线锁 `profileinstaller:1.3.1`、`collection:1.1.0`），`SettingsPage` 的开关改系统 `android.widget.Switch`，主题改 `android:Theme.Material.Light.NoActionBar`。
> - `android/python/dlhelper/mobile.py` 重依赖全部改为函数内导入，`ping()` 不再注册网盘或加载 httpx（宿主机实测冷导入 54→20 ms、`ping()` 从 12 ms→约 0 ms）。
> - `android/build_apk.ps1` 构建前清掉 debug 中间产物（旧增量缓存会多带 3.4 MB 对齐补零）。
> - **APK 实测**：32,659,571 → **25,766,051 字节（24.6 MiB，−21.1%）**；`dist-android/DLHelper-0.8.0-arm64.apk` 与 build 输出 SHA-256 一致（`BFFCF629…D9ED98`）；`apksigner verify` 通过；权限仍仅 INTERNET + CAMERA + REQUEST_INSTALL_PACKAGES；versionCode 升到 **800006**（3.12 迁入后重编）/ versionName 0.8.0。
> - **压缩大小明细**：`classes.dex` 4.40→**3.64 MB**、`resources.arsc` 1.03→**0.06 MB**（appcompat/material 移除）；`stdlib-common.imy` 4.33→**3.46 MB**、`stdlib-arm64-v8a.imy` 1.50→**1.33 MB**、`requirements-common.imy` 2.87→**0.62 MB**、`app.imy` 0.11 MB。
> - **验证**：`pytest win64/tests -q` → **593 passed**；`android/jvm_test.ps1` → **27 tests OK**；APK 内 `assets/chaquopy/build.json` 每条资产 SHA-1 与包内 `.imy` 逐项一致；宿主机测试验证 `from dlhelper import mobile; ping()` 不加载 adapters/extract，`extract()` 首次调用才注册；`signing.py` 固定向量测试通过。
> - **未真机验证**：没有真机/模拟器，Python 3.12（Chaquopy）在 Android 上实际 `import dlhelper.mobile`、解析、取签名是否正常，系统 `Switch` 在两个设置项里的外观，Material 主题换掉后状态栏/开关配色观感，以及冷启动真实耗时。静态可达性分析 + 宿主机运行不能替代真机。

> **2026-12-15 本轮**（较早轮次保留为历史记录）：
> - 新增最近解析/队列记录删除（单条/清空，非模态确认；仅本机记录，不影响 GD 任务与另一类记录）与设置页应用内检查更新 → 下载 → 系统安装器流程。
> - 离线验证：`android/jvm_test.ps1` 27 条全通过（纯 JVM 实际运行更新解析/HTTP 分页/重定向/摘要/截断/缓存与记录规则）；注入验证：路径拦截失效→1 failed、摘要校验失效→2 failed、队列 ID 水位失效→1 failed、单条删除误清空→1 failed、APK 漏安装权限→1 failed；恢复后均通过。
> - 构建验证：`build_apk.ps1` 成功；versionCode 800004 / versionName 0.8.0；APK `dist-android/DLHelper-0.8.0-arm64.apk` 与 build 输出一致；aapt2 权限为 INTERNET + CAMERA + REQUEST_INSTALL_PACKAGES；apksigner verify 通过；新类在 dex。
> - **未真机验证**：真机删除交互、真实 GitHub 更新下载、系统安装授权/覆盖安装、固定签名升级连续性（本机无 adb 设备，且测试密钥生成命令被环境安全策略拦截）。
> - **待仓库管理员配置**：`release.yml` 正式发布需配置四个 Android 签名 Secrets（见 android/README.md）；本地构建仍是 debug 签名。2026-12-15 核对 GitHub 仓库 Actions Secrets 为 0 项，因此固定签名发布暂被阻塞，未降级用 debug 签名发布。可运行 `pwsh -NoProfile -File tools/release/setup_android_signing.ps1` 一键生成并配置（密钥库保存在仓库外）。

## 2026-12-14 晚：界面重置落地与五轮真机反馈（已归档）

这一段（约 12.7 KB、五轮真机修复的细节与当轮构建哈希）已原文移入 [android-status-history.md](android-status-history.md)，避免主状态文件超过 20KB。

保留结论：当时只做了编译与静态测试，界面重置后的外观**从未经过第二张真机截图确认**；此后 2026-12-15 的记录见上文。

## 已验证（可在本机复跑）

| 项 | 证据 | 复跑方式 |
|---|---|---|
| APK 能构建 | `BUILD SUCCESSFUL`，24.6 MiB（25,766,051 字节） | `pwsh -File android/build_apk.ps1` |
| APK 签名有效 | `apksigner verify` 通过 | 见 `android/build_apk.ps1` 产物 |
| 包信息正确 | `io.github.downloadhelper.mobile`、minSdk 26、targetSdk 35、arm64-v8a | `aapt2 dump badging` |
| Python 运行时在包里 | `lib/arm64-v8a/libpython3.12.so` + `assets/chaquopy/*.imy` | 解包 APK |
| 解析代码在包里 | `app.imy` 110,784 字节、34 个 `.pyc`，六网盘齐全 | `win64/tests/test_android_packaging.py` |
| 依赖在包里 | `requirements-common.imy`（617,354 字节）含 httpx / h11 / httpcore / idna / certifi；不含 Crypto / anyio / typing_extensions | 解包 APK |
| 六网盘链接识别 | 六种真实链接形态逐一返回正确 key | `mobile.extract()` + 回归测试 |
| 桥接报文格式 | 桩（按 GD 源码逐字段实现）接受 `hello`→`create_task` | `win64/tests/test_android_bridge_protocol.py` |
| Kotlin 与协议一致 | 字段名/端口/顺序逐字断言 + 复制品行为验证 | `win64/tests/test_android_kotlin_parity.py` |
| 桌面无回归 | 593 passed（全量，含安卓静态测试） | `.venv/Scripts/python.exe -m pytest win64/tests -q` |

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

> 下面 5 条是 2026-12-14 早些时候列出的，其中「手机界面没有登录」已在当天晚些时候实现（设置 → 百度账号）；其余仍未有真机证据。本轮体积/启动优化的未验证项见文首 2026-12-31 块。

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