# 手机版（安卓轻壳 APK）

把「网盘分享链接 → 直链」这一段搬到手机上，下载仍然交给
[Ghost Downloader 的安卓版](https://gd.xychr.com/zh/docs/network/android/) 做。

## 为什么是轻壳，而不是把桌面版整个移植过去

| 事实 | 后果 |
|---|---|
| 桌面界面是 PySide6/Qt | Android 上跑不起来，界面只能用原生 Kotlin 重写 |
| 解析层（`quark.py` 等）是纯 HTTP + httpx | 可以原样复用，一行不改 |
| Ghost Downloader 已有官方安卓 APK（arm64、Android 9+） | 下载引擎不用自己写，也不必移植 |

于是这个 APK 只做一件事：**解析 → 取直链 → 推给 GD**。
解析代码直接挂载仓库里的 `shared/dlhelper/`（另有 `android/python/dlhelper/mobile.py` 作为 Python 桥入口），不复制第二份（复制的那份一定会漂移）。

## 装到手机上

```
dist-android/DLHelper-0.8.0-arm64.apk   # 直接装这个；它与 android/app/build/outputs/apk/debug/app-debug.apk 是同一份
```

> 注意：构建脚本 (`android/build_apk.ps1`) 每次都会把新包同步到 `dist-android/`，
> 两处 SHA256 一致（有测试 `test_dist_apk_is_synced_with_build_output` 兜底）。
> 2026-12-14 曾因为只有 build 目录在更新、分发包停在旧版，真机装到的还是旧界面。
> 当前包约 **24.6 MiB（25,766,051 字节）**（2026-12-31 优化后；此前 31.1 MiB）。

- 只支持 **arm64** 设备（Chaquopy 3.12 只出 64 位），最低 **Android 8.0**（minSdk 26）
- 本地 `build_apk.ps1` 产物是 **debug 签名**；正式发布工作流使用固定签名密钥，更新才可覆盖安装
- 首次打开会显示 `Python 3.12 就绪，已注册 6 个网盘`——这句是现场执行 Python 得出的，
  不是写死的文案；如果显示别的，说明 Python 运行时没起来

## 怎么用

1. 复制网盘分享链接（或整段「我用夸克网盘给你分享了…」的文字）
2. 打开 DL Helper → 粘贴 → 解析；也可以点「扫二维码」用相机扫分享码，或「从相册识别」选带二维码的截图
3. 勾选文件 → 「取直链并推给 Ghost Downloader」

也支持从别的应用**分享文本或图片**给 DL Helper：文本自动填进输入框，图片会离线识别其中的二维码。

- **百度账号**：设置 → 百度账号 → 去登录，粘贴 BDUSS / STOKEN（或整段 Cookie），验证通过后
  用 Android Keystore 加密保存在本机，并注入本次进程供取链使用；可随时退出登录清除。
  大文件（约 50MB 以上）登录后才能转存取链。
- **扫码**：CameraX + ZXing core，纯离线、不依赖 GMS；只申请相机权限，相册走系统选择器不需要存储权限。
- **剪贴板监听**：设置 → 自动处理 → 监听剪贴板；事件驱动不轮询，仅在本应用前台时生效。
- **删除记录**：首页「最近解析」每条右侧有「删除」，标题右侧「清空」；队列页每条有「删除」、标题旁有「清空」。删除/清空都为行内二次确认（非模态）；只清本机记录，**不会取消 GD 中已提交的下载**，也不影响另一种记录。

## 与 Ghost Downloader 的两种接法

### 1. 浏览器桥接（推荐，能带请求头）

GD 的桌面端和安卓端都有一个 WebSocket 服务，浏览器扩展就是通过它推送任务的：

| 项 | 值 |
|---|---|
| 协议版本 | 2 |
| 端口 | 14370 / 24370 / 34370 / 44370 / 38370（依次尝试）|
| 鉴权 | `hello` 报文里带 `token`；不对会回 `unauthorized` 并断开 |

在 GD 里取 token：设置 → 浏览器扩展 → 复制配对令牌，填进本应用的「GD 设置」。

**为什么值得配**：桥接的 `create_task` 报文里有 `headers` 字段，能把取链时拿到的
UA/Cookie 一起交给 GD。百度网盘的直链不带这些头会直接 403——这一点是系统分享做不到的。

### 2. 系统分享（兜底）

没配 token、或桥接连不上时，会把直链复制到剪贴板并唤起系统分享选择器，
选 Ghost Downloader 即可（GD 安卓端会从分享文本里自动提取链接建任务）。

这种情况下 URL 是裸的，**带不了请求头**：夸克/UC/蓝奏云/优享/小飞机盘没问题，
百度直链会 403。界面上会如实说明，不会假装成功。

## 设置 → 软件更新

- 点「检查更新」查询本仓库 GitHub 正式发布（`releases/latest`），版本比较用递增的 `versionCode`。
- 有新版本时点「下载更新」：只允许 `github.com` 本仓库 release 下载地址及其可信 GitHub 资源重定向；限制大小；边下边算 SHA-256，校验失败/截断会删除临时文件，校验成功才放入应用私有缓存。
- 点「安装更新」交 Android 系统安装器确认（首次需要「安装未知应用」授权）。安装前还会核对包名、版本号和签名与当前应用一致；不一致会明确提示，不会假装成功。
- 仅支持系统安装确认，不静默安装；不申请存储权限。

### 正式发布需要配置的签名 Secrets

应用内更新只有在**连续版本使用同一签名**时才能覆盖安装。仓库管理员需要生成一次发布密钥并配置到 GitHub Secrets：

| Secret | 内容 |
|---|---|
| `DLHELPER_ANDROID_KEYSTORE_BASE64` | PKCS12/JKS 密钥库的 base64（`[Convert]::ToBase64String([IO.File]::ReadAllBytes('release.jks'))`）|
| `DLHELPER_ANDROID_KEYSTORE_PASSWORD` | 密钥库口令 |
| `DLHELPER_ANDROID_KEY_ALIAS` | 密钥别名 |
| `DLHELPER_ANDROID_KEY_PASSWORD` | 密钥口令 |

缺少任意一项时 `release.yml` 会失败，不会悄悄退回不同的 debug 证书让所有用户升级失败。
旧版发布使用的是每次 CI 生成的 debug 签名：**从旧版切到第一个固定签名正式版时，可能需要先卸载旧版再装一次**（会清本机记录）；此后的新版本可在应用内覆盖安装。

**首次配置（Windows 一键脚本）**：在已登录 `gh` 的本机运行一次：

```powershell
pwsh -NoProfile -File tools/release/setup_android_signing.ps1
```

脚本用 JDK 17 的 keytool 生成固定发布密钥库，保存到 `~/.dlhelper/android-release.jks`（仓库外），
同时把口令存到同目录仅供本机保管；随后通过 `gh secret set` 写入上述四个仓库 Secrets，并触发当前版本 tag 的 release 工作流。
它不会把私钥写进仓库。**请把密钥库与口令备份到密码管理器**；以后所有正式版都必须用同一把发布密钥，丢了无法覆盖升级。
已有密钥库时加 `-ReuseExisting` 只上传现有材料，不重新生成。

`tools/release/android_version.py` 管理安卓 `versionCode`（`800006`）与独立的 Windows 发布版本（`0.8.3`）；发版时按 Windows 版本打 tag，例如 `v0.8.3`。工作流用 `android_version.py --windows-version` 生成 Windows portable 包名；安卓 `BASE_ANDROID_REVISION` 递增不改变 Windows 版本。工作流会按 `tools/release/android_manifest.py` 从最终 APK 生成并回验 `android-update.json`，与固定文件名的 APK、Windows 包一起发布。

## 构建

```powershell
pwsh -File android/build_apk.ps1
```

依赖：JDK 17、Android SDK（`android-sdk/`）、Gradle 8.13（`build/gradle/`）。
Python 3.12 用于 Chaquopy 的跨语言编译与 pip 安装。

构建流程（`build_apk.ps1` 与直接 `gradle assembleDebug` 都会执行）：Chaquopy 生成 `.imy` 资产 →
`android/prune_python_assets.py` 挂在生成任务的 `doLast` 上自动裁剪（只留从 Android 入口静态可达的 stdlib /
依赖；删 `android/app/build/python` 后 Gradle 会重新生成，裁剪是可逆的）→ merge / compress / package。
`build_apk.ps1` 还会先清掉 debug 的打包中间产物，避免旧增量缓存把 4K 对齐补零带进 APK（实测多 3.4 MB）。
依赖里已去掉 `appcompat` / `material`（界面是纯自绘 View，只用 `androidx.activity` 的 `ComponentActivity` 提供
`registerForActivityResult`）与 `pycryptodome`（签名改为 `shared/dlhelper/core/signing.py` 的纯 Python AES）。

离线行为测试（需要本机 Gradle 缓存里的 Kotlin 编译器与 JUnit；不把第三方 jar 入库）：

```powershell
pwsh -NoProfile -File android/jvm_test.ps1   # 27 tests
```

## 一个必须记住的坑

`chaquopy.sourceSets` 里的 `srcDir` 相对路径是**相对 app 模块目录**（`android/app`）
解析的，不是仓库根。曾经写成 `../src`，结果指向不存在的 `android/src`：

- Gradle 输出 `BUILD SUCCESSFUL`
- APK 正常产出、能安装、能打开
- 只有点「解析」时才报 import 不到 `dlhelper`

`win64/tests/test_android_packaging.py` 就是为这个坑写的：它不解包看构建日志，
而是直接检查 APK 里 `assets/chaquopy/app.imy` 是否真的含那些 `.pyc`。

## 还没验证的

见 `win64/docs/android-status.md` 的「未验证」一节——那里列的是真机才能确认的事，
不要把它当成已经通过。自查与改进记录见 `win64/docs/android-selfcheck.md`。
