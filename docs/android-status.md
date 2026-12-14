# 手机版状态：哪些验证过，哪些没有

> 这份文件的唯一职责是**不撒谎**。写了「已验证」的，都有能复跑的命令；
> 没写的，就是没验证过。

## 已验证（可在本机复跑）

| 项 | 证据 | 复跑方式 |
|---|---|---|
| APK 能构建 | `BUILD SUCCESSFUL`，29.9 MB | `pwsh -File android/build_apk.ps1` |
| APK 签名有效 | `apksigner verify` 通过 | 见 `android/build_apk.ps1` 产物 |
| 包信息正确 | `io.github.downloadhelper.mobile`、minSdk 26、targetSdk 35、arm64-v8a | `aapt2 dump badging` |
| Python 运行时在包里 | `lib/arm64-v8a/libpython3.12.so` + `assets/chaquopy/*.imy` | 解包 APK |
| 解析代码在包里 | `app.imy` 238 KB、55 个 `.pyc`，六网盘齐全 | `tests/test_android_packaging.py` |
| 依赖在包里 | `requirements-common.imy` 含 httpx / Crypto / h11 / httpcore | 解包 APK |
| 六网盘链接识别 | 六种真实链接形态逐一返回正确 key | `mobile.extract()` + 回归测试 |
| 桥接报文格式 | 桩（按 GD 源码逐字段实现）接受 `hello`→`create_task` | `tests/test_android_bridge_protocol.py` |
| Kotlin 与协议一致 | 字段名/端口/顺序逐字断言 + 复制品行为验证 | `tests/test_android_kotlin_parity.py` |
| 桌面无回归 | 440 passed, 4 skipped | `uv run pytest tests -q` |

## 未验证（需要真机，别当成通过）

1. **APK 在真机上能否启动**——没有设备，没装过，没跑过。
2. **Python 运行时在 Android 上能否初始化**——Chaquopy 的理论行为 + 包内容已核对，
   但 `ping()` 的真实返回没在手机上看到过。
3. **Ghost Downloader 安卓端是否真的监听 14370 等待端口**——官方文档只说
   「安卓端也能接收扩展推送的任务」，**没有写端口**。这是目前最大的未知。
4. **GD 在手机上监听的地址**——是 `127.0.0.1` 还是局域网地址，未知。
5. **真实网盘的端到端解析**——本机没有在 Android 环境里发过真实请求；
   接口事实来自桌面端的实测（docs/decisions-*.md），但没在手机上重跑。
6. **百度大文件**——≥50 MB 需要 BDUSS/STOKEN 转存，手机界面目前**没有做登录**，
   所以大文件这条在手机上会失败。这不是 bug，是尚未实现。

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