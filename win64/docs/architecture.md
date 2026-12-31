# 架构

> 接口行为的实测依据见 `win64/docs/decisions-quark.md` 与 `win64/docs/decisions-baidu.md`（F 编号）。
> 打包决策见 `win64/docs/packaging.md` 与 `win64/docs/decisions-packaging.md`。
> 本文只讲结构：谁负责什么、为什么这么切。

## 仓库顶层与合并包（v0.8.2 后的目录梳理）

```
shared/dlhelper/          两端共用：core/ ports/ adapters/netdisk/ app/ + quark/baidu/extract/ocr/qr/models/errors/credential_store
win64/                    Windows：dlhelper/ui/ adapters/download/ infra/ cli/ + app/flow.py + 入口/spec/测试/工具/文档/资源
android/                  安卓：app/src Kotlin 工程、python/dlhelper/mobile.py 桥入口、构建脚本、README
tools/release/            两端共用发布版本/清单工具（CI 与 Gradle 调用）
```

运行时它们是**同一个 `dlhelper` 包**：`shared/dlhelper/__init__.py` 扩展 `__path__`，
把 `win64/dlhelper/` 与 `android/python/dlhelper/` 纳入命名空间；`win64/dlhelper/` 顶层的
旧名模块（如 `tray.py`）只是 `sys.modules` 别名，指向 `ui/` 等真实分层实现。


## 分层（2026-12-11 重构）

按 Ports & Adapters 分成六层，依赖方向单向向内：

```
core ← ports ← app ← adapters / ui / cli / infra
```

| 层 | 目录 | 职责 | 允许依赖 |
|---|---|---|---|
| core | `core/` | 纯数据与异常（`RemoteFile` / `QuarkError`）| **无** |
| ports | `ports/` | 协议定义（`Provider` / `DownloaderPort`）| core |
| app | `app/` | 用例编排（`parse_share` / `download_files`）| core, ports |
| adapters | `adapters/netdisk/` | 端口实现（六个网盘）| core, ports |
| ui | `ui/` | Qt 控件 | core, ports, infra |
| cli | `android/python/dlhelper/mobile.py`（安卓桥入口） | `cli/` 包（Windows 命令行入口） | 全部 |

**规则由 `win64/tests/test_layering.py` 强制**（AST 解析所有 `dlhelper.*` 导入），
不是写在文档里靠自觉。任何「内层 import 外层」都会让测试失败。

迁移后的分层落点：

| 层 | shared（共用） | win64（Windows） |
|---|---|---|
| core | `core/` | — |
| ports | `ports/` | — |
| app | `app/parse.py`（纯共享用例） | `app/download.py`（Windows 下载编排）`app/flow.py`（组合根） |
| adapters | `adapters/netdisk/`（ports 实现） | `adapters/download/`（ghd、downloader 调度） |
| infra | — | `infra/`（config / task_runner / single_instance / console_bridge） |
| ui | — | `ui/`（Qt 控件、主题、图标、文件行、选择器、主窗口、登录面板、托盘） |
| cli | — | `cli/`（命令行入口包，含 cli_picker、commands_ops） |
| 共享顶层 | `quark.py` `baidu*.py` `extract.py` `ocr.py` `qr.py` `models.py` `errors.py` `credential_store.py` | 旧名兼容别名（`sys.modules` 指向真实实现） |


### 加一个新网盘

1. 在 `adapters/netdisk/` 写一个 `ProviderFactory`（含 `url_pattern` / `suitable` / `create`）
2. 在 `registry.py` 里 `registry.register(...)` 一行
3. 在 `core/netdisks.py` 补一条链接形态（输入解析与注册表**共用那张表**）

**不需要改编排层、不需要改 `cli`、不需要改 `downloader`。**
这是参考 yt-dlp 的 `InfoExtractor` + `_VALID_URL` 范式。

第 3 步是 2026-12-11 加网盘时才显式化的：之前 `extract.py` 里自己写了一份
正则，和注册表那份各改各的，于是出现过「解析器支持了、输入解析没跟上」——
用户粘链接，界面回「没有找到网盘分享链接」。

### 当前支持的六个网盘

| 网盘 | 标识 | 入口文件 |
|---|---|---|
| 夸克 | `quark` | `quark_adapter.py` → `quark.py` |
| 百度 | `baidu` | `baidu_adapter.py` → `baidu.py` |
| UC | `uc` | `uc.py` |
| 蓝奏云 | `lanzou` | `lanzou.py` |
| 蓝奏云优享 | `ilanzou` | `ilanzou.py` → `panshare.py` |
| 小飞机盘 | `feijipan` | `feijipan.py` → `panshare.py` |

优享与飞机盘接口逐字相同，共用 `panshare.py` 一个基类，
两个子类各自只声明 `name` 与 `site`——**不复制第二份实现**（复制的那份会漂移，
由 `test_provider_ports.py::test_ilanzou_and_feijipan_differ_only_in_site` 守着）。

接口事实与踩坑见 [decisions-netdisks.md](decisions-netdisks.md)。

### 兼容垫片

`models.py` / `errors.py` / `client_factory.py` / `flow.py` 现在是转发层，
真实逻辑在分层目录里。保留是为了不让 170 处旧 import 一次性全改——
重构要能分步验证。**新代码请直接 import 分层路径，不要往垫片里加逻辑。**

## 核心结论：不需要账号、不需要会员、不需要转存

一律走 `rich_text/preview`（F13/F18/F19）：对任意大小文件按 fid 签发
`dl-c-*` 公开直链，免鉴权，有效期 6~23 小时（F17）。这消灭了三类复杂度：
不用保存/刷新登录 Cookie、不用判断会员档位、不用转存（10G 空间限制不生效）。

`/file/download` 只在极端情况兜底：≤10MiB 可用但需同会话 Cookie（F12），
>10MiB 直接返回 `23018`（F11）。

## 数据流

```
tray.py      托盘图标 / 剪贴板监听 / 拖图 / 菜单
   |  ShareRef(key, pwd)
extract.py   正则抠链接与提取码；图片先解二维码、OCR 兜底，再走同一条正则
   |
quark.py     token → detail(递归+翻页) → 文件树
   |         preview(每个 fid) → dl-c 公开直链
   |  list[RemoteFile]
picker.py    勾选窗口（GUI） / cli_picker.py（终端降级）
   |  list[RemoteFile] (已选)
ghd.py       Ghost Downloader 的 CLI 适配：add / task 轮询 / remove
   |  taskId
downloader.py Ledger 去重 → 提交 → 轮询 → 重试 → 汇总
```

## 线程模型（最容易出错的地方）

| 阶段 | 线程 | 原因 |
|---|---|---|
| 解析分享（token/detail/preview） | 后台 | 纯网络，避免卡 UI |
| 弹勾选窗口 | **主线程** | Qt 控件只能在主线程创建与 exec |
| 提交下载 + 轮询 | 后台 | 调 ghd 子进程 + 长等待（可能数小时） |

`TaskRunner` 用线程池跑后台活，结果经 Qt 信号回主线程；
后台要碰界面一律走 `TrayApp.after()`（信号 + 队列，不是 `Q_ARG(object)`）。

## 模块职责

| 模块 | 职责 | 关键点 |
|---|---|---|
| `quark.py` | 解析层，纯 HTTP | `detail` 单层 `_size` 上限 100，必须翻页（F15）；
| | | `preview` 必须用 H5 请求头（`Referer: vt.quark.cn`、`fr=h5`），用 PC 头会失败（F13）；
| | | 直链不缓存，队列只存 `(share_key, fid, fid_token)`，用时才取；
| | | `fid_token` 与 `stoken` 同会话绑定，跨阶段要带 stoken（F20） |
| `ghd.py` | 下载器适配 | ghd 路径四级探测（env → PATH → 配置 → 常见安装位置）；
| | | 提交必须显式 `--name`，直链 URL 里没有 filename |
| `downloader.py` | 调度 | ghd 不去重，靠 `Ledger` 以 `share_key:fid` 为键；
| | | 排队超 `ttl×0.7` 视为直链将失效，移除残任务重新解析重推（F16） |
| `extract.py` | 输入解析 | 只认 `pan.quark.cn/s/<key>`；提取码三级查找窗口；4 位数字必须保留 |
| `ocr.py` / `qr.py` | 图片识别 | 先 `qr.py`（zxing-cpp）解二维码，OCR（tesserocr）只做兜底；两者都延迟加载、调用加锁，没装依赖时明确报错 |
| `tray.py` | 托盘常驻 | 剪贴板 900ms 轮询；同链接 30 秒去重；全程零模态对话框 |
| `main_window.py` | 主窗口 | 双击即见；关闭收进托盘不退出 |
| `theme.py` / `file_row.py` | 视觉 | 对齐 Ghost Downloader，样式只在这两处 |

## 两个纯函数式切分

`_handle_share_interactive` 被拆成三段，是为了让「后台网络」与「主线程 Qt」分得开：

- `parse_share_only(share, pwd, return_session=True)` —— 纯网络，可在后台线程跑
- `_choose_files(tree, folder, args)` —— 会创建 Qt 控件，只能在主线程
- `download_tree(tree, share, pwd, files, folder, args, stoken=...)` —— 网络 + 子进程，可在后台

托盘走 `parse_share_only` → `_choose_files` → `download_tree`；
命令行 `--once` 路径反而刻意保持同步（给脚本/CI 用，需要按顺序返回）。

## 已知未验证项

1. `.rar/.7z` 归档走 `preview` 是否同样签发（按 fid 签发、与类型无关，风险低但未实测）。
2. 加密分享（提取码）未用真实样本验证。
3. 超大分享（数百文件、多级目录）的递归深度与请求量控制。

## 里程碑

M1 解析层 → M2 下载器集成 → M3 勾选界面 → M4 托盘与 OCR → M5 打包发布，均已完成。
每个阶段的验收结论已固化为 `tests/` 里的用例，不再单独留档；
过程中发现的接口事实并入了 `docs/decisions-quark.md` 与 `docs/decisions-baidu.md`，
实现陷阱并入了 `AGENTS.md`。