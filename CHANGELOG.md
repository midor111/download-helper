# Changelog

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