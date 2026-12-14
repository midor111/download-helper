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
并加 `tests/test_android_layout.py` 静态盯住这种写法（做过 prove-it：注入回退写法
会 2 failed，恢复后 3 passed）。

## 仍未验证

1. **桥接端到端推送**——按钮已修，但「填令牌 → 点发送 → GD 真的建了任务」这条
   完整链路还没有真机复现记录。这是下一步最该确认的事。
2. **系统分享兜底**——没配令牌时唤起选择器、GD 接住链接，同样未真机验证。
3. **百度全链路**——直链需要 UA/Cookie，桥接能带；但真实百度链接在手机上
   没跑通过。
4. **百度大文件**（≥50 MB）需要登录转存，手机界面**没有做登录**，这类会失败。
   这不是 bug，是尚未实现（界面上会提前提示）。
5. **其他五个网盘**在真机上没逐个试过，只有夸克有真机证据。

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