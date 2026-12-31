# 手机版自查自纠记录

> 交付后按项目规则自查了一遍。下面每一条都是**本次真的改了**的东西，
> 附上它为什么算问题、以及现在由什么挡住复发。
> 未验证项另见 [android-status.md](android-status.md)，不要把两者混为一谈。

## 改掉的真问题

### 1. 桥接在 Android 9+ 上永远连不上（最严重）

桥接走的是 `ws://`，也就是**明文 WebSocket**。Android 9（API 28）起默认禁止明文流量，
连接会在握手前被系统掐断。而我们的目标 SDK 是 35、minSdk 26 —— 绝大多数设备都受影响。

症状会很气人：界面显示「连不上 Ghost Downloader」，用户去检查 GD、检查端口、检查令牌，
全都对，就是连不上。因为真正的原因在系统层，界面上看不到。

修法：清单加 `android:usesCleartextTraffic="true"`，并在注释里写清楚为什么需要它、
以及将来若支持局域网地址应收窄到域名级 `network-security-config`。

挡住复发：`win64/tests/test_android_project_rules.py::test_manifest_allows_cleartext_for_websocket_bridge`。

### 2. 启动时在主线程跑 Python 初始化

`reportPing()` 是启动后第一个动作，它直接调 `Python.getInstance()`，会触发 Chaquopy 解压
标准库、加载 `.imy`，首次通常要几秒。放在 UI 线程上就是「打开就白屏几秒」。

修法：改成 `suspend` + `withContext(Dispatchers.IO)`，与其它网络调用一致。

### 3. 文案过期：说百度「只能传纯链接」

`_link_report()` 里的说明写着「分享给 GD 只能传纯链接、带不了请求头」。这条在**系统分享**
通道下成立，但改成桥接（`create_task` 带 `headers`）之后就不成立了。结果是：界面上告诉用户
百度下不动，而实际上配好令牌是能下的。

修法：字段 `bridge_ok` 改名 `share_ok`（它回答的本来就是「系统分享能不能用」），
文案改成指向桥接这条真正的出路。

挡住复发：`win64/tests/test_android_mobile_bridge.py::TestShareChannelSemantics`。

### 4. 桥接失败退回分享时，没说清代价

原来失败只写「桥接失败」，然后悄悄改成系统分享。但分享传不了请求头，
需要头的文件会 403 —— 用户会以为推送成功了，等半天发现下不动。

修法：退回分享时数一下有几个文件带请求头，明确说「其中 N 个文件改走分享后会 403」。

### 5. 单文件超过 20KB，且余量已经不够

`MainActivity.kt` 一度到 22217 字节，超过仓库 pre-commit 的 20KB 规则。
只删注释凑到 19946 也不行——离上限只剩 534 字节，下次加功能立刻又超。

修法：按职责拆成四个文件，每个都留出真实余量：

| 文件 | 职责 |
|---|---|
| `MainActivity.kt` | 主流程（解析 → 勾选 → 推送）与状态栏 |
| `BridgeSettings.kt` | GD 地址/端口/令牌的配置面板与读取 |
| `FileRows.kt` | 文件清单行、限制提示行 |
| `GhostBridge.kt` / `PythonBridge.kt` | 两个对外通道 |

### 6. 多文件分享没有全选

分享常常几十个文件，原来只能一个一个点。加了「全选 / 清空」，且默认仍不勾选
（与桌面版同一约定，避免误下一整批）。

### 7. 复选框没有可读标签

读屏软件念到文件行只会说「复选框」。补了 `contentDescription = "选择 <文件名>"`。

### 8. 百度大文件的能力缺口只写在文档里

界面上什么也不提示，用户点完才知道失败。现在 `mobile.parse()` 会返回 `limit` 字段，
界面在文件列表顶部直接显示「百度大文件需要登录后转存，手机版暂不支持登录」。

## 顺手发现并修的测试问题（不是产品 bug）

### 9. 我的新测试污染了全局注册表

`mobile.extract()` 会注册六个内置网盘进全局 `registry`，而 `test_baidu.py` 里有一条
用例断言 `make_client` 在没有注册者时退回 `QuarkClient`。于是全量跑就红、单独跑就绿。

这暴露的其实是**那条老用例本身的脆弱性**：它隐含依赖「整个进程里注册表一直是空的」。
所以两边都改了 ——

- 我的测试用 fixture 显式还原注册表**与 bootstrap 钩子**（只清注册表不够：`ensure_bootstrap()`
  里有「谁来注册」的回调，一清就立刻被填回来，这个我踩了一遍才想明白）；
- 那条老用例自己显式清空并还原，测的是「兜底逻辑」，不再是「恰好没人注册过」这件巧合。

## 现在的结果

| 项 | 结果 |
|---|---|
| 桌面测试 | **462 passed, 4 skipped**（原基线 429）|
| APK 构建 | 成功，30.1 MB |
| APK 签名 | `apksigner verify` 通过 |
| 清单校验 | `PyApplication` 已声明、`usesCleartextTraffic=true` 已生效 |
| 包内 Python | `app.imy` 238496 字节、55 个 `.pyc`，六网盘齐 |
| 单文件大小 | 全部 ≤ 20KB，最大 18680 字节 |

## 还没解决的

> 本文件是 2026-12-14 早些时候那轮自查的历史记录；后续几轮（界面重置、扫码/登录/剪贴板落地）的进展与最新验证状态见 [android-status.md](android-status.md)，不在这里重复维护。

1. 真机验证状态以 android-status.md 为准（前几轮的真机结论与后续新增功能的未验证项都在那里）。
2. `usesCleartextTraffic` 仍是全局放开的。如果将来支持局域网 GD，应改成
   `network-security-config` 按域名白名单放行，而不是全局放开。