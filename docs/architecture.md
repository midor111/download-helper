# 架构

> 接口行为的实测依据见 `docs/decisions-quark.md` 与 `docs/decisions-baidu.md`（F 编号）。
> 本文只讲结构：谁负责什么、为什么这么切。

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
extract.py   正则抠链接与提取码；图片走 OCR 后再走同一条正则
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
| `ocr.py` | 图片识别 | RapidOCR 延迟加载（首次约 4 秒），没装依赖时明确报错 |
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