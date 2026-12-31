# 架构分层：决策记录

> 本文是 `docs/decisions-packaging-refactor.md` 拆出来的一半，
> 专讲**代码结构与依赖方向**。打包体积那部分见 `decisions-packaging.md`。
> 每条 F 编号是实测事实，每条 D 编号是已确定的决策（含理由）。

## 一、重构前的实际状况

### F4. 源码结构与依赖方向（27 文件 / 4943 行 / 274 个 test）

实测出的**反向依赖与环**：

| 问题 | 证据 |
|---|---|
| 编排层依赖入口层 | `flow.py` → `from .cli import _choose_files` |
| 循环依赖 | `main_window.py` → `tray.py`(app_icon)，`tray.py` → `main_window.py`(MainWindow) |
| 调度层硬编码解析器 | `downloader.py` → `from .quark import QuarkClient` |
| 凭据层依赖解析层 | `credential_store.py` → `from .baidu import BaiduClient` |
| 文件贴上限 | `baidu.py` 20203B / `tray.py` 19958B / `cli.py` 16441B（限 20KB）|

→ 「没有体系」有确凿证据：**没有端口抽象，依赖方向混乱，编排层反向依赖入口层。**


## 二、目标架构

### D3. 参考架构：Ports & Adapters（六边形），照搬 yt-dlp 的 extractor 模式
结论：目录按职责分层，依赖方向单向向内。核心是 **Provider 端口 + 注册表**。

```
win64/dlhelper/
  core/        models.py errors.py           # 零依赖，纯数据与异常
  ports/       provider.py downloader.py credentials.py notifier.py   # Protocol 定义
  adapters/
    netdisk/   quark.py baidu*.py  registry.py   # 实现 Provider，_VALID_URL 正则自注册
    download/  ghd.py                              # 实现 Downloader
    creds/     store.py
    notify/    status.py
  app/         parse_share.py download_files.py    # 用例编排，只依赖 ports
  ui/          theme.py file_row.py main_window.py login_panel.py picker.py tray.py
  cli/         cli.py cli_picker.py commands_ops.py
  infra/       config.py task_runner.py single_instance.py logging.py
```

依赖规则（必须由测试强制）：`core` ← `ports` ← `app` ← `adapters`/`ui`/`cli`。
`ui` 与 `cli` **互相不可见**；`app` 不可 import 任何 adapter。

理由：yt-dlp 的 `InfoExtractor` + `_VALID_URL` + `suitable()` 是被 1000+ 站点验证过的
插件式解析器范式，加新网盘 = 新增一个文件 + 一行注册，不动编排层。当前 `client_factory.py`
的 if/else 正是这个模式的退化版。


## 三、重构结果（2026-12-11）

## 四·五、P5 架构重构结果（2026-12-11）

### 目标与做法

用户选择「完整分层」（方案 B）。参考 **yt-dlp 的 extractor 范式**：
`_VALID_URL` 正则 + `suitable()` 判断 + 注册表，被 1000+ 站点验证过。

关键决策：**保留旧路径作为兼容垫片**，不一次性改 170 处 import。
理由：重构必须能分步验证，一把梭改完后测试挂一片，无法判断是哪一步错的。

### 新目录结构

```
win64/dlhelper/
  core/          models.py errors.py           零依赖：纯数据与异常
  ports/         provider.py downloader.py     协议定义（Protocol）
                 credentials.py notifier.py
  app/           parse.py download.py          用例编排，只认 ports
  adapters/      netdisk/ registry.py          端口实现
                    quark_adapter.py
                    baidu_adapter.py
  ui/            choose.py                     默认 Qt 实现
  app_icon.py                                  图标（打破 main_window↔tray 环）
  ---- 以下是兼容垫片，逻辑已搬走 ----
  models.py errors.py client_factory.py flow.py
```

分层规则（`win64/tests/test_layering.py` 强制）：

```
core ← ports ← app ← adapters / ui / cli / infra
```

### 消除的 4 个真实反向依赖

| 问题 | 原来 | 现在 |
|---|---|---|
| 编排层依赖入口层 | `flow.py → from .cli import _choose_files` | 回调注入 `choose` 参数 |
| 循环依赖 | `main_window → tray.app_icon` 且 `tray → main_window` | 图标独立成 `app_icon.py` |
| 调度层硬编码解析器 | `downloader.py → QuarkClient` | 只认 `Provider` 协议 |
| 内层依赖外层 | `app/*.py → adapters.netdisk` | ports 提供 `set_bootstrap` 钩子，注册由入口做 |

### 重构中暴露的三个真实问题（都是测试抓到的，不是我预判的）

**1. Provider 协议定义不完整**
第一次写的协议漏了 `share_key` / `get_direct_link` / `download_headers`。
测试一跑就 `AttributeError: 'FakeProvider' object has no attribute 'share_key'`。
→ 补全协议，并新增 `test_downloader_client_attributes_are_in_protocol`：
用正则从 `downloader.py` 里抽出所有 `self.client.xxx`，逐个断言协议里有定义。

**2. 测试靠 monkeypatch 旧路径，重构后静默失效**
`test_status_honesty.py` 用 `monkeypatch.setattr(cli, "_choose_files", ...)`，
依赖的是「flow 反向 import cli」这个坏结构。断掉后测试真的去弹 Qt 对话框，
**整个测试进程挂死**（不是失败，是挂住）。
→ 改成注入 `choose=lambda tree, folder: ...`。这正好证明重构是有价值的：
旧的耦合让测试依赖实现细节。

**3. 端口测试无法注入**
`test_tray_download_path.py` monkeypatch 的是 `client_factory.QuarkClient`，
但 `download_tree` 改走注册表后不再经过它。
→ 在 `app/parse.py` 和 `app/download.py` 各加一个模块级 `make_provider()`，
作为**唯一的测试注入点**。比直接替换全局注册表安全（不会在用例间泄漏）。

### 分层守卫测试

`win64/tests/test_layering.py` 共 10 个用例，四类：

1. **方向检查**：AST 解析所有相对 import，任何「内层 import 外层」都失败
2. **零依赖检查**：`core` 不许有任何 dlhelper 依赖；`ports` 只许依赖 `core`
3. **具体环检查**：`flow` 不许 import `cli`；`main_window` 与 `tray` 不许互 import
4. **协议完整性**：`downloader` 用到的 `self.client.*` 必须在协议里有定义

写这个测试时它**立刻抓到了 4 个我还没修的问题**，包括我自己刚引入的
`app → adapters` 反向依赖。这是「规则由测试强制」而不是「写在文档里」的价值。

### 测试基线

```
P1 之后：324 passed
P2 之后：333 passed
P5 之后：343 passed（+10 分层守卫）
```

