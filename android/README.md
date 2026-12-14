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
解析代码直接挂载仓库里的 `src/`，不复制第二份（复制的那份一定会漂移）。

## 装到手机上

```
dist-android/DLHelper-0.1.0-arm64.apk   # 直接装这个；它与 android/app/build/outputs/apk/debug/app-debug.apk 是同一份
```

> 注意：构建脚本 (`android/build_apk.ps1`) 每次都会把新包同步到 `dist-android/`，
> 两处 SHA256 一致（有测试 `test_dist_apk_is_synced_with_build_output` 兜底）。
> 2026-12-14 曾因为只有 build 目录在更新、分发包停在旧版，真机装到的还是旧界面。

- 只支持 **arm64** 设备（Chaquopy 3.12 只出 64 位），最低 **Android 8.0**（minSdk 26）
- 这是 **debug 签名**，装的时候系统会提示「未知来源」，属正常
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

## 构建

```powershell
pwsh -File android/build_apk.ps1
```

依赖：JDK 17、Android SDK（`android-sdk/`）、Gradle 8.13（`build/gradle/`）。
Python 3.12 用于 Chaquopy 的跨语言编译与 pip 安装。

## 一个必须记住的坑

`chaquopy.sourceSets` 里的 `srcDir` 相对路径是**相对 app 模块目录**（`android/app`）
解析的，不是仓库根。曾经写成 `../src`，结果指向不存在的 `android/src`：

- Gradle 输出 `BUILD SUCCESSFUL`
- APK 正常产出、能安装、能打开
- 只有点「解析」时才报 import 不到 `dlhelper`

`tests/test_android_packaging.py` 就是为这个坑写的：它不解包看构建日志，
而是直接检查 APK 里 `assets/chaquopy/app.imy` 是否真的含那些 `.pyc`。

## 还没验证的

见 `docs/android-status.md` 的「未验证」一节——那里列的是真机才能确认的事，
不要把它当成已经通过。自查与改进记录见 `docs/android-selfcheck.md`。