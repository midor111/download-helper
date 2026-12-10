# Changelog

## 0.3.0

新增**百度网盘分享解析**，除夸克外多支持一个网盘。同时修掉「产物比源码旧」这类
在二进制管道上没人发现的问题。

### 新增

- **百度网盘（pan.baidu.com）分享解析**：走原生协议，不依赖任何第三方解析站。
  链路是 `wxlist` → `tplconfig`（服务端签发 sign）→ `sharedownload` → 解 302 拿到直链。
  参考 `yuantuo666/baiduwp-php` 的实测实现，转存签名移植自 `qjfoidnh/BaiduPCS-Go`。
- **托盘与命令行都认两种链接**：复制 `pan.baidu.com/s/1xxxx` 或 `pan.quark.cn/s/xxxx`
  都能自动处理，提取码从链接文本里抽，不会串到相邻链接上。
- **免登录解析成立**：客户端先 `GET pan.baidu.com` 拿一份匿名 Cookie（BAIDUID 等），
  带上去之后才能通过百度的无状态拦截。不配任何凭证也能列出文件树。
- **可选的登录态增强**：`DLHELPER_BAIDU_BDUSS`（可填整段 Cookie 或 `BDUSS=xxx`）。
  配上之后中小文件的直链才真的能下下来。

### 修复

- **`--help` 文案漏写百度**：一直写着「夸克网盘分享解析」，用户第一眼看到会以为不支持百度。
  现在补成「夸克 / 百度网盘分享解析 Quark / Baidu」。
- **发版自检能拦住「产物比源码旧」**：dist 里曾出现过 11-23 构建的 exe，而百度支持
  12-10 才加，源码测试全绿、发出去的包却没有百度。现在 `release.yml` 构建完直接跑产物，
  验 `--help` 里的 ASCII 标识 `Baidu` 和 `errtype=mis_105`（百度专用字段），不过就拦下发布。
- **校验步骤漏 `exit 0`**：步骤内故意失败的命令会把退出码留给 PowerShell，
  即使检查通过也判失败。现在补上，并加了静态检查防止再犯（这个坑两年内踩过两次）。

### 已知限制

- **约 50MB 以上的文件下不了**：`sharedownload` 只回加密串，百度不向分享接口签发大文件直链，
  与登录与否无关。转存能成功，但从自己网盘取链会被非会员权限挡住（`errno=31021`）。
  这是百度侧的产品策略，第三方站点能下是因为它们自己养着会员账号池。
- **不配 BDUSS 时，匿名拿到的直链签名被标成「一小时前签发」**，CDN 判过期（`31360`）。
  能解析、下不动，所以「像夸克一样纯免登录下载」对百度不成立。

### 测试

- 252 passed。新增 `tests/test_packaging.py`：锁 spec 的 `hiddenimports` 必须含百度模块、
  锁 `--help` 文案、锁发版自检的存在、锁 pwsh 步骤以 `exit 0` 结尾。
  每条都注入 bug 验证过会失败。

## 0.2.3

修掉一个只在 CI 上偶发的测试失败（0.2.2 因此没能发出来）。

- **提示状态测试依赖时序**：跨线程信号要排队到主线程，CI 机器上比本地慢，
  「提交任务后立刻断言」会偶发失败。改为 `pump_until` 轮询到条件成立（带超时），
  语义不变，但不再依赖机器快慢。注入 bug 验证过：拆掉刷新逻辑仍是 2 failed。

## 0.2.2

修掉 release workflow 的门禁 bug（0.2.1 因此没能发出来）。

- **门禁步骤漏 `exit 0`**：`$output = uv run ... pytest` 这一行的退出码
  会变成整个 step 的退出码。Qt 在 offscreen 下可能返回 1，于是
  pytest 明确输出 `182 passed`，步骤仍被判 `exit code 1`，
  构建被自己挡住。`tests.yml` 的通过分支本来有 `exit 0`，这边漏了。

## 0.2.1

发布流程改为 tag 触发自动构建，并修掉一个会让 CI 与打包都失败的隐患。

### 修复

- **`dlhelper.spec` 从未入库**：`.gitignore` 的 `*.spec` 把它当 PyInstaller
  临时产物忽略了。后果是 clone 之后**无法打包**，release workflow 也会
  `FileNotFoundError`。现在用 `!dlhelper.spec` 放行。
  这个问题第一次跑 release workflow 就被门禁拦住了，没有把坏包发出去。
- **图标测试依赖工作目录**：`tests/test_icon.py` 用的是相对路径，
  从别的目录跑 pytest 会 FileNotFoundError。改为按 `__file__` 定位仓库根。

### 新增

- **`.github/workflows/release.yml`**：push `v*` tag 自动构建并发布。
  门禁解析 pytest 输出（Qt 在 offscreen 下退出码不可靠）；
  构建后校验两个 exe 都在、图标进包、CLI 能 `--help`，再压缩上传。
  手动 `workflow_dispatch` 只跑构建留 artifact，不会覆盖已有 release。

## 0.2.0

修复托盘下载从未真正生效的问题，并补上应用图标。

### 修复

- **托盘下载秒失败**：`download_tree()` 漏了 `from .downloader import Downloader`，
  而 `cli.py` 其余入口都在函数内 import、模块级没有这个名字，
  结果是推送下载器那一步直接 `NameError`，一个字节都没下。
  日志只有一行 `下载失败: name 'Downloader' is not defined`。
- **41020 转存文件token校验异常**：解析与下载各开一个 `QuarkClient`，
  而夸克的 `fid_token` 与 `stoken` 是同一次会话绑定的。现在把 stoken
  从解析阶段带到下载阶段（`parse_share_only(..., return_session=True)` +
  `client.adopt_session()`），不再重新取 token。
- **状态提示撒谎**：主窗口的「后台有任务在执行」读的是 `runner.busy`，
  而任务结束不会通知界面，只靠 `set_status` 刷新会让它一直挂着。
  现在订阅 `started/finished/failed` 信号，并用低频定时器兜底。
- **账本路径漂移**：托盘把账本写成相对路径 `.dlhelper/ledger.json`，
  打包后从任意目录启动就会写到各处，去重记录形同不存在。
  改为固定到配置目录（尊重 `DLHELPER_HOME`）。

### 新增

- **应用图标**：Fluent 风格，配色取自界面主色 `#0078D7`，
  含 16/24/32/48/64/128/256 各档。托盘、主窗口、两个 exe 均接入。
  图标由 `tools/make_icon.py` 程序生成，改配色重跑即可。
- **提交钩子**：`scripts/pre-commit` 拦下超过 20KB 的提交文件，
  提醒按功能拆分（agent 读文件是整份读进上下文的）。

### 工程

- 测试 165 → 182 项。新增 `tests/test_tray_download_path.py`
  （托盘下载链路、stoken 会话、状态提示、账本路径）与 `tests/test_icon.py`。
- 清理 47 个无引用的一次性脚本与 5 处死代码。
- `docs/architecture.md` 从 485 行压到 64 行，里程碑流水账并入测试与决策记录。

## 0.1.0

首个可用版本，完成从手动五步到一键的替换。

### 能力

- **解析层**：直接调用夸克网盘分享接口（token → detail → preview/download），
  无需转存、无需会员、不占用网盘配额。
- **大文件支持**：超过 10 MiB 的文件走 H5 预览路径获取公开 CDN 直链，
  实测 3.66 GB 视频可正常 Range 下载，有效期约 21 小时。
- **下载器集成**：封装 Ghost Downloader 的 `ghd` 命令行（probe/add/tasks/task/remove）。
- **调度层**：本地账本去重（ghd 本身不查重）、失败重解析重推、排队超时检测。
- **勾选界面**：PySide6 图形窗口与终端交互两套实现，能力一致。
- **托盘常驻**：复制链接即处理，支持 OCR 识别截图里的链接与提取码。
- **打包**：PyInstaller 产出 `dl-helper.exe`（命令行）与 `DownloadHelper.exe`（托盘）。

### 实测确认的技术事实

| 文件大小 | 取直链方式 | 结果 | 有效期 |
|---|---|---|---|
| 任意 | `rich_text/preview` (fr=h5) | 公开 CDN，免鉴权 | ≈ 6~23 小时 |
| ≤ 10 MiB | `/file/download` 访客 | 需同会话 Cookie | ≈ 4 分钟 |
| > 10 MiB | `/file/download` 访客 | 返回 23018 大小限制 | — |

### 已知限制

- 仅支持夸克网盘。
- 归档文件（.rar/.7z）走 H5 路径尚未用真实样本验证（按 fid 签发，风险较低）。
- 加密分享（提取码）的完整链路待更多样本验证。