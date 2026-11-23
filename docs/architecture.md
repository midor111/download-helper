# 夸克网盘 → Ghost Downloader 自动下载助手 · 架构方案

> 本文档中的每条结论都对应 `docs/decisions-download-helper.md` 中的 F 编号实测事实。
> 目标：一个托盘常驻的 Windows 小工具，把「分享链接 → 下载完成」从 5 步手动压缩成 1 步。

## 一、核心结论：不需要账号、不需要会员、不需要转存

实测（F11/F17/F18/F19）：

| 文件大小 | 取直链方式 | 实测结果 | 有效期 | 需要 Cookie |
|---|---|---|---|---|
| 任意大小 | `rich_text/preview` (fr=h5) | ✅ `dl-c-*.drive.quark.cn`，206 Range 正常 | **≈21.3 小时** | **不需要** |
| ≤10MiB | `/file/download` 访客 | ✅ 200 | ≈4 分钟 | 需同会话 `__sdid+__pugs` |
| >10MiB | `/file/download` 访客 | ❌ `23018 size limit` | — | — |

**最终采用：一律走 `rich_text/preview`。** 它同时满足小文件与大文件、免鉴权、21 小时有效，这直接消灭了三类复杂度：
- 不需要保存/刷新夸克登录 Cookie（不需要 `__puus` 55 分钟刷新那套）
- 不需要判断会员档位
- 不需要转存 → **10G 空间限制在本方案中基本不生效**

> 保留「转存」作为可选的最后兜底（当 `rich_text` 对某些归档文件失效时），但这属于 v2，且默认关闭。

## 二、总体架构

```
┌──────────────────────────────────────────────────────────┐
│  tray.py  托盘图标 + 气泡通知                              │
│    · Ctrl+V 截图 / 拖入图片 / 粘贴文本                     │
└───────────────┬──────────────────────────────────────────┘
                │ InputEvent(文本 | 图片)
┌───────────────▼──────────────────────────────────────────┐
│  extract.py  输入解析                                     │
│    · 正则抠 pan.quark.cn/s/<key>、提取码                  │
│    · 图片 → RapidOCR → 再走一次正则                       │
└───────────────┬──────────────────────────────────────────┘
                │ ShareRef(key, pwd)
┌───────────────▼──────────────────────────────────────────┐
│  quark.py  解析层（核心，纯 HTTP）                         │
│    token → detail(递归+翻页) → 文件树                     │
│    rich_text/preview(每个 fid) → dl-c 公开直链            │
└───────────────┬──────────────────────────────────────────┘
                │ list[RemoteFile]
┌───────────────▼──────────────────────────────────────────┐
│  picker  文件勾选（GUI 列表）                              │
└───────────────┬──────────────────────────────────────────┘
                │ list[RemoteFile] (已选)
┌───────────────▼──────────────────────────────────────────┐
│  ghd.py  下载器适配层                                     │
│    probe → add → task 轮询                               │
└───────────────┬──────────────────────────────────────────┘
                │ taskId
┌───────────────▼──────────────────────────────────────────┐
│  queue.py  调度与重试                                     │
│    · 并发槽位检查                                        │
│    · 直链过期/失败 → 重新解析重推                          │
└──────────────────────────────────────────────────────────┘
```

## 三、模块职责与关键实现点

### 3.1 `quark.py` —— 解析层
三个接口，全部只用 UA/Referer，不需要登录：

```python
TOKEN  = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"
PREVIEW= "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"
```

要点（每条都有实测依据）：
1. **递归 + 翻页**：`detail` 单层 `_size=50` 会截断（F15），必须按 `_page` 翻页；根目录常是文件夹，需按 `pdir_fid` 递归（实测 3 层）。
2. **`rich_text` 必须用 H5 的请求头**（F13）：`Referer: https://vt.quark.cn/`、`Origin: https://vt.quark.cn`、`x-clouddrive-st: null`、`fr=h5`；用夸克 PC 的 Referer 会失败。
3. **直链不可缓存**：21 小时有效，但落地时仍按「用时才取」处理，队列里不存 URL，只存 `(share_key, fid, fid_token)`。
4. **提取码**：`token` 接口 body 里的 `passcode` 字段（代码已就位，待真实加密分享验证）。

### 3.2 `ghd.py` —— 下载器适配层
```python
GHD = r"E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe"
```
- `probe` 校验直链可用并拿到真实文件名/大小（F14 实测能认到 3925963838）。
- `add <url> -o <folder> --name <safe_name>` 提交任务，返回 `taskId`。
- `task <id>` 轮询状态：`waiting / running / completed / failed`（F14）。
- 大文件走公开直链时**不需要 `-H Cookie`**，命令更简单。

### 3.3 `queue.py` —— 调度（针对实测到的排队陷阱，F16）
```
对每个待下文件:
    1. 取直链（21h 有效）
    2. ghd add → taskId
    3. 轮询 task 状态
         completed  → 记录成功，发气泡
         failed     → 重新解析一次直链并重推（最多 N 次）
         waiting 超过 X 分钟 → 检查是否槽位满，继续等（直链够久）
```
- **不主动暂停/终止用户已有任务**（用户明确要求）。
- 并发槽位可在配置里设「空闲 ≥1 才推下一个」，避免把用户的下载挤满。
- 重推是幂等的：同名文件用 `--conflict keep` 或先查 `ghd tasks` 去重。

### 3.4 `extract.py` —— 输入与 OCR
- 文本正则：`pan\.quark\.cn/s/([A-Za-z0-9]+)`，以及 `码[:：]\s*([a-zA-Z0-9]{4})` / `提取码`。
- 图片：RapidOCR 识别 → 对识别文本再跑同一条正则（K5）。
- 三种入口：剪贴板截图（Ctrl+V）、拖入图片、直接粘贴文本（D10）。

### 3.5 `tray.py` —— 托盘与通知
- pystray + Pillow 画图标；气泡通知开始/完成/失败（D15）。
- 勾选窗口用 PySide6 的 `QDialog`（表格 + 复选框 + 全选/反选 + 按类型筛选）。

## 四、技术栈（按你的选择）

- **uv 管理环境**（已在本仓库跑通）：`uv add httpx pyside6 rapidocr-onnxruntime pystray pillow`
- 语言：Python 3.12（`uv venv --python 3.12`）
- HTTP：`httpx`（同步 + 连接复用）
- GUI：PySide6；托盘：pystray（或直接用 PySide6 的 QSystemTrayIcon，少一个依赖，**推荐后者**）
- OCR：rapidocr-onnxruntime（离线）
- 打包：PyInstaller onefile（后续）

## 五、里程碑

| 阶段 | 内容 | 验收 |
|---|---|---|
| M1 | `quark.py` 解析层 + CLI 打印文件树 | 任意分享能列出完整文件树（含递归/翻页） |
| M2 | `ghd.py` + 单文件端到端 | 一条分享下单个文件，`ghd` 完成 |
| M3 | 勾选界面 + 多文件串行 | GTA5 分卷场景跑通 |
| M4 | 托盘 + 剪贴板 + 拖图 | 复制链接即触发 |
| M5 | OCR 图片识别 | 截图能扣出链接和提取码 |
| M6 | 打包 + 开机自启（可选） | 脱离 uv 运行 |

## 六、已知未验证项
1. `.rar/.7z` 归档文件走 `rich_text` 是否同样签发地址（按 fid 签发、与类型无关，风险低但未实测）。
2. 转存兜底所需的 `/file/delete` 参数未验证（v2 才用）。
3. 加密分享（提取码）未用真实样本验证。
4. 超大分享（数百文件、多级目录）的递归深度与请求量控制。

---

## 七、M1 实施记录（已完成）

### 落地结构
```
src/dlhelper/
  models.py   RemoteFile / ShareInfo / FileTree / human_size
  errors.py   异常分层 + 夸克错误码常量
  quark.py    QuarkClient：token → list_files(递归+翻页) → get_direct_link(preview→download)
  cli.py      dl-helper ls / link
```

### 实现中确认的事实（补充 F 系列）
- **F20 分页上限**：`_size` 最大 100，传 200/500/1000 都只返回 100。
- **F21 翻页终止**：`code=0` 但 `list` 为空即结束；不依赖 `metadata._total`（实测为 null）。
- **F22 目录元信息位置**：在 `data.share`（含 title / file_num / first_fid）；顶层 `metadata` 存在但为空。
- **F23 直链有效期因文件而异**：同一接口，3.99GB mkv 得 83590 秒（23.2 小时），1MB pdf 得 21600 秒（6 小时）。说明 TTL 由服务端按文件决定，不能写死；程序从 `auth_key` 动态解析。

### 验收结果
| 场景 | 结果 |
|---|---|
| 文件夹分享（1213 文件 / 227 目录 / 2.93GB） | ✅ 全部递归列出 |
| 大文件直链（mkv 3.99GB） | ✅ preview，HTTP 206，magic `\x1aE\xdf\xa3` |
| 小文件直链（pdf 1MB） | ✅ preview，HTTP 206，magic `%PDF-1.3` |
| 离线单元测试 | ✅ 34 项全通过 |

### 设计取舍
- **取直链默认走 preview，失败才退回 download**：preview 免鉴权、寿命长、大小通吃；download 只在极端情况下兜底（且小文件要同会话 Cookie）。
- **不缓存 URL**：直链寿命虽长，但队列里只存 `(share_key, fid, fid_token)`，用时才取，避免拿到过期地址。
- **异常分层而非返回码**：调度层可以按异常类型决定重试（NetworkError）还是放弃（ShareExpiredError）。

---

## 八、M2 实施记录（已完成）

### 落地结构
```
src/dlhelper/
  ghd.py        GhostDownloader：probe / tasks / task / add / start / pause / remove
  downloader.py Downloader + Ledger：去重、提交、轮询、重试、汇总
tests/
  test_downloader.py  离线状态机测试
```

CLI 新增：
```powershell
uv run dl-helper get "https://pan.quark.cn/s/xxxx" --index 0 --folder D:/Downloads
uv run dl-helper get "https://pan.quark.cn/s/xxxx" --all --dry-run
```

### 实施中发现的三个真实缺陷（均已修复）

#### 缺陷 1：ghd 不去重
实测：同一 URL 连续 `add` 两次，得到**两个不同 taskId**，第二个文件名自动变成 `dup_test_a(1).pdf`；
`--conflict overwrite` 也无法阻止重复任务产生。
→ 对策：自建 `Ledger`，以 `share_key:fid` 为键记录提交与完成状态，提交前先查。

#### 缺陷 2：直链没有 filename，ghd 会退化命名
`dl-c-*` 直链的 URL 中不含 `filename=` 参数，`ghd add` 退化成取 URL 末段，
实测得到 `66c6f1678b79470241cc41dabb2122b762374ee3.bin`，扩展名和可读性都丢了。
→ 对策：`add` 时显式传 `--name`，并做 Windows 文件名清洗（非法字符、保留名 CON/PRN/COM1…、长度截断）。

#### 缺陷 3：Ledger.put 关键字与位置参数冲突
`put(share_key, fid, **{"fid": ...})` 会抛 `got multiple values for argument 'fid'`。
→ 对策：签名改成 `put(share_key, fid, fields: dict | None)`，并加回归测试锁死。

### 并发与排队（F16 的工程化）
- 实测下载器并发恒为 3：`running` 长期 3，其余堆积为 `waiting`。
- 直链 6~23 小时有效（F23），所以「排队等空位」是安全的。
- 实现选择：**不主动 pause/remove 用户已有任务**，只按序提交并轮询；
  任务失败才 `remove` 自己的残任务后重新解析重推。

### 验收
| 项 | 结果 |
|---|---|
| 离线测试总数 | 47 项全通过（含 3 个缺陷的回归用例）|
| `--dry-run` 选择表达式 | ✅ `0,3,7` → 3 个文件 / 11.49GB |
| 真实提交 | ✅ 任务带正确文件名 `夸克网盘使用指南.pdf` 入队 |
| 排队行为 | ✅ 在 16 个 waiting 任务后正常等待，未抢占用户任务 |

### M2 补充：并发上限来自配置，不是硬编码
`%LOCALAPPDATA%\GhostDownloader\UserConfig.json` → `GeneralDownload.MaxTaskNum = 3`。
同文件里还有 `DownloadFolder`、`NameConflict=keepBoth`、`DeleteFilesOnRemove=True` 等。

工程含义：
- 并发槽位数应当**读取该配置**而非写死 3，用户改了设置程序要跟着变。
- `NameConflict=keepBoth` 解释了为什么重复 add 会得到 `xxx(1).pdf`（缺陷 1 的成因）。
- `DeleteFilesOnRemove=True` 解释了 `ghd remove` 会连未完成文件一起删除 —— 这正是我们重推前需要的行为。

### 新增：排队过期检测（缺陷 4）
实测观察到真实风险：用户在下的 14 个 3.81GB 分卷，每 4 分钟只推进约 0.3%，
单个分卷要跑数小时；我们的任务排在后面时，可能等到直链（6~23 小时）失效。
→ 对策：`Job` 记录 `submitted_at` 与 `link_ttl`；
轮询时若任务仍是 `waiting` 且已等待超过 `ttl × 0.7`（下限 5 分钟），
视为直链可能失效，移除残任务并重新解析重推。已有回归测试覆盖。

---

## 九、M3 实施记录（勾选界面）

### 落地结构
```
src/dlhelper/
  picker.py      PySide6 图形勾选窗口（表格 + 搜索 + 类型过滤 + 批量选择）
  cli_picker.py  终端勾选（无 GUI 环境的降级方案）
  cli.py         pick 命令：自动在两者之间选择
tests/
  test_picker.py     图形层离线测试（QT_QPA_PLATFORM=offscreen）
  test_cli_picker.py 终端层测试
```

### 设计决策

#### D17. 图形 + 终端双实现，而不是只做图形
理由：PySide6 体积大（完整包 242MB，其中 webengine 125MB 对本项目完全无用），
安装受网络影响大。若只依赖 GUI，装不上就等于功能不可用。
→ 终端版覆盖同样的能力（序号表达式 / 全选 / 按扩展名 / 搜索 / 翻页），
`pick` 默认「有 GUI 用 GUI，没有就用终端」，`--cli` / `--gui` 可强制。

#### D18. 先解析、后开窗
理由：最初把解析塞进 QThread + 嵌套 `app.exec()`，既复杂又容易取不到结果。
改成「解析阶段纯文本输出 → 解析完再启动 Qt」，代码短一半，行为可预测。
代价：解析期间没有进度条（但解析本身通常只要几秒）。

#### D19. 默认全不选
理由：资源分享动辄上千文件（实测一个分享 1213 个），默认全选极易误下几十 GB。
配合「只选当前筛选结果」按钮，可以做到「搜 .rar → 一键选中 → 开始」。

#### D20. 记住上次输出目录
写进 `~/.dlhelper/ui.json`。理由：每次重新选目录很烦，且默认目录来自
下载器配置 `GeneralDownload.DownloadFolder`，用户改下载器设置后需能覆盖。

### 界面能力
| 功能 | 说明 |
|---|---|
| 大小/文件名/所在目录 | 三列可排序查看 |
| 搜索框 | 匹配文件名与目录路径 |
| 类型下拉 | 按扩展名过滤，按数量排序 |
| 全选 / 全不选 / 反选 | |
| 只选当前筛选结果 | 搜索 + 类型过滤后一键全选 |
| 实时统计 | 「已选 N 项，共 X GB」 |
| 输出目录 | 显示并可更改，自动记忆 |
| 未选禁用开始按钮 | 防止空提交 |

### 验收
| 项 | 结果 |
|---|---|
| 终端勾选逻辑 | ✅ 序号/区间/全选/反选/扩展名/取消/EOF 全覆盖 |
| 表达式解析 | ✅ `0,3,5-6`、`4-2` 反向、中文逗号、越界过滤 |
| 未选就 done | ✅ 被拒绝并要求重选 |
| 图形层 | 线上镜像安装受限，待 PySide6 就绪后跑 offscreen 测试 |

### 缺陷 5（M3）：模态弹窗把程序卡死
现象：`_accept()` 在未选文件时调用 `QMessageBox.information(...)`，
随后整个进程永久挂起；pytest 只输出一个点就再无响应。
排查过程：
1. 先怀疑多次构造 QDialog —— 写脚本连建 6 个对话框，每个 0.00s，排除。
2. 再怀疑 `save_last_folder` —— 单独调用瞬间返回，排除。
3. 定位到 `_accept()` 的空选择分支 → `QMessageBox` 是**模态**的，
   在 offscreen / 无交互环境里会一直等用户点「确定」，永远等不到。
修复：改为在窗口底部状态行就地提示（`_flash()`），不弹任何模态框。
同时移除 `cmd_pick` 里成功/失败时的 `QMessageBox`，改为终端输出。

**通用规则**：凡是可能在无人值守环境运行的 GUI 代码，禁止使用模态对话框
（`QMessageBox`、`QFileDialog.getExistingDirectory` 之外的阻塞式调用）。
需要提示就写进界面控件，需要收集输入就用非模态窗口。

### 安装教训：PySide6 要用 essentials
- 完整 `pyside6` 会拉 `pyside6-webengine`（125.6MB）+ addons（38.6MB）+ essentials（78.3MB）≈ 242MB，
  实测卡在下载且缓存零增长。
- 只装 `pyside6-essentials`（78.3MB，含 QtWidgets）→ 6 秒完成。
- 镜像选择：`pypi.org` 直连可用；清华索引可达；阿里云索引可达但其 `/packages/` 直链返回 403。

---

## 十、M4 实施记录（托盘 + 剪贴板 + OCR）

### 落地结构
```
src/dlhelper/
  extract.py  从文本/图片/剪贴板提取分享链接与提取码
  ocr.py      RapidOCR 封装（延迟加载）
  tray.py     托盘常驻 + 剪贴板监听 + 菜单
  cli.py      tray 命令
tests/
  test_extract.py  提取逻辑测试
```

### 关键实现

#### 提取规则（D21）
只认 `pan.quark.cn/s/<key>`，不猜测其他网盘 —— 实测把百度/阿里云盘链接放进去都应被拒绝，
避免误判后拿一个错链接去解析。

提取码的三级查找顺序：
1. 链接自身 query 的 `?pwd=`（最可信）
2. 链接后 64 字符（最常见的「链接：xxx 提取码：abcd」）
3. 链接前 48 字符（「提取码 abcd 链接：xxx」的倒装写法）
超出这个窗口的「提取码」不认 —— 防止抓到全文里无关的数字。

#### 提取码合理性判断（D22）
排除「纯数字且长度 > 4」的候选。
理由：夸克常见 4 位数字提取码（如 `2023`）**必须保留**，但 `20241123` 这种
8 位数字更像是年份或分辨率，误判会导致解析失败。这条规则的边界来自实测：
一开始我把 4 位也排除了，结果把合法的 `2023` 也丢掉了。

#### 托盘设计（D23）
- 剪贴板轮询 900ms：够快且不烧 CPU；只在内容变化时处理。
- 同链接 30 秒内不重复触发：复制一次触发一次，避免重复下载。
- **全程零模态对话框**：延续 M3 的教训，提示一律走气泡通知。
- 启动时先记住当前剪贴板内容，避免把历史内容当成新输入。
- 菜单含「暂停剪贴板监听」：某些场景（复制大量文本）需要临时关掉。

#### OCR 延迟加载（D24）
RapidOCR 首次初始化约 4 秒并占用较多内存，因此只在真正识别图片时才加载。
没装依赖时返回明确原因（提示 `uv add rapidocr-onnxruntime`），不影响文本链路。

### 验收
| 项 | 结果 |
|---|---|
| 提取逻辑（真实夸克文案） | ✅ `e7e9d4847ff7` |
| 中文/URL/倒装提取码 | ✅ ab12 / zz99 / abcd |
| 4 位数字保留、超长数字排除 | ✅ `2023` 保留，`20241123` 排除 |
| 多链接各自匹配密码 | ✅ |
| 非夸克链接拒绝 | ✅ 百度/阿里云盘 |
| 托盘图标、菜单、去重 | ✅ 7 项菜单，30s 去重 |
| **OCR 端到端** | ✅ 真实图片识别中文 4.5s，正确提取 `9f8e7d6c5b4a` + `k7m2` |
| 单元测试 | ✅ 25 项（extract） |

---

## 十一、M5 实施记录（打包与发布）

### 落地结构
```
dlhelper.spec      PyInstaller 配置（双目标：CLI + 托盘）
tray_main.py       托盘版入口（无控制台，日志写 ~/.dlhelper/tray.log）
main.py            CLI 版入口
.github/workflows/tests.yml  CI
```

### 打包产物
| 目标 | 路径 | 用途 |
|---|---|---|
| `dl-helper.exe` | `dist/dl-helper/` | 命令行版，五个子命令 |
| `DownloadHelper.exe` | `dist/DownloadHelper/` | 托盘版，双击即用，无黑窗 |

体积从初版 332.7 MB 优化到 **254.2 MB**。

### 体积优化（D25）
分析出前几大占用后逐项裁掉：

| 文件 | 大小 | 处理 |
|---|---|---|
| `cv2.pyd` | 86.3 MB | 保留（OCR 必需） |
| `opencv_videoio_ffmpeg510_64.dll` | 39.3 MB | **剔除**（不做视频解码） |
| `opencv_videoio_ffmpeg` | 39.3 MB | **剔除** |
| `libscipy_openblas64` | 19.6 MB | **剔除**（没用到 scipy） |
| `opengl32sw.dll` | 19.7 MB | **剔除**（界面只有表格，用系统 GDI） |

做法：在 Analysis 之后按文件名关键字过滤 `analysis.binaries`，
比 `excludes` 更精确（`excludes` 只作用于 Python 模块，管不到 DLL）。
剔除后重新验证 OCR 仍正常 —— 裁剪的是视频编解码与科学计算库，OCR 只做图像预处理。

### 可移植性修复（D26）
原代码把 ghd 路径硬编码为 `E:\Application\...`，别人机器上必然失效。
改为四级探测：
1. 环境变量 `DLHELPER_GHD`
2. `PATH` 里的 `ghd`
3. 配置里记住的上次路径（`~/.dlhelper/ui.json`）
4. 常见安装位置（Program Files / 便携版目录）

命中后写回配置，下次直接秒开。

### 打包踩的坑（缺陷 6）
`SPECPATH` 在本机 PyInstaller 6.22.3 下指向的是**父目录**而非 spec 所在目录，
导致 `ROOT / "main.py"` 解析成 `E:\Code\main.py` 而报 "script not found"。
修复：以「能找到 main.py」为准逐级回退（SPECPATH → 其父目录 → cwd）。

### 验收
| 项 | 结果 |
|---|---|
| `dl-helper.exe --help` | ✅ 五个子命令齐全 |
| exe 真实解析（联网） | ✅ 正确列出 `夸克网盘使用指南.pdf` |
| exe 取直链 | ✅ preview 路径，6 小时有效期 |
| 裁剪后 OCR | ✅ 仍能识别并提取 `9f8e7d6c5b4a` / `k7m2` |
| 体积 | 332.7 MB → 254.2 MB |
| 单元测试 | ✅ 109 项 |

## 十二、发布

仓库：<https://github.com/midor111/download-helper>（MIT）
CI：Windows runner 上跑 pytest（Python 3.12 / 3.13）

### D27. 仓库可见性：私有
结论：<https://github.com/midor111/download-helper> 设为 **private**。
理由：按用户要求。代码本身不包含任何凭据或令牌（`~/.dlhelper/` 与 `.venv` 均在忽略列表），
私有化只是使用者的选择，不影响仓库内容的完整性。

---

## 十三、第二轮优化（线程模型与资源管理）

第二轮集中处理「界面好看了但用得难受」的问题。以下每个问题都有实测证据。

### 缺陷 7：托盘收到分享后会卡死界面

现象：托盘的 `share_detected` 直接调用 `_handle_share_interactive`，
而该函数内部 `Downloader.run` 会轮询下载任务**直到结束**（大文件可达数小时）。

实测方式：在主线程里 sleep 2 秒，同时观察 100ms 定时器的触发次数
（`tools/verify/check_tray_blocking.py`）：

```
阻塞时长: 2.00s
期间定时器触发次数: 1      ← 正常应约 20 次
❌ 确认：主线程被完全阻塞
```

修复：新增 `task_runner.TaskRunner`，用线程池执行耗时工作，
结果通过 Qt 信号回主线程。托盘入口改为 `runner.submit(...)`。

回归测试 `TestTaskRunnerDoesNotBlock::test_ui_stays_responsive_during_long_task`
在 0.9 秒内统计定时器触发次数，必须 > 3。
用 `tools/verify/prove_ui_blocking.py` 注入「同步执行」后验证：5 failed，恢复后 6 passed。

### 缺陷 8：退出时后台线程残留

现象：退出菜单只调 `app.quit()`，线程池未关闭，非守护线程会让进程挂住。

修复：`TrayApp._on_quit()` 停定时器、关线程池、清去重缓存；
退出菜单改为调用 `self.quit()`（先清理再结束事件循环）；
同时挂接 `app.aboutToQuit` 兜底。

### 缺陷 9：输出目录「记住」只是单次生效

现象：`TrayApp.folder` 只在构造时赋值，用户在勾选窗口里改了目录，
下一次处理仍然用旧目录。

修复：
- 构造时优先读 `load_last_folder()`，其次才是调用方默认值
- `_handle_share_interactive` 增加 `on_folder_chosen` 回调
- 托盘提供 `sync_folder()` 同步并持久化

优先级已验证（`tools/verify/check_folder_priority.py`）：
用户上次选的 > 调用方传入的默认值。

### 缺陷 10：测试污染真实配置

现象：`test_sync_folder` 把临时路径写进了用户真实的 `~/.dlhelper/ui.json`，
导致后续测试互相干扰，也会改掉用户的实际设置。

修复：配置路径支持 `DLHELPER_HOME` 环境变量覆盖，
测试统一指向临时目录。验证：跑完整套件后真实配置文件不存在。

### 缺陷 11：打包配置缺新模块

`dlhelper.spec` 的 hiddenimports 在新增 `task_runner` / `theme` / `file_row`
后没有同步，打出的 exe 会缺这些模块。已补齐。

### 第二轮验收
| 项 | 结果 |
|---|---|
| 单元测试 | 146 项通过 |
| UI 阻塞证明 | 注入后 5 failed / 恢复后 6 passed |
| 真实托盘启动 | 未崩溃，菜单 5 项，链接识别与拖放正常 |
| 真实配置污染 | 跑完套件后不存在 |
| 打包 | 重新构建成功 |

### 缺陷 12：命令行版托盘同样会卡死

修完 `tray_main.py` 后遗漏了 `cli.py` 的 `cmd_tray` —— 它同样在
`share_detected` 里直接调 `_handle_share_interactive`。
修一个入口时要 grep 全部入口，不能只看主路径。

修复：`cmd_tray` 也改用 `TaskRunner`；`--once` 路径刻意保持同步
（它是给脚本/CI 用的，需要按顺序返回）。

回归测试：`TestCliTrayUsesRunner` 检查 `cmd_tray` 函数体内有
`TaskRunner` 与 `runner.submit`，且耗时调用包在 `work()` 里。

### 缺陷 13：两个打包目标的裁切不一致

观察到 `dist/dl-helper` 273.9MB 而 `dist/DownloadHelper` 103.5MB。
原因：`cli.py` 用函数内导入引入 PySide6 与 OCR，
PyInstaller 为命令行版额外收进了 cv2(86MB)、onnxruntime(44MB)、
Qt6Quick/Qml/Pdf 等只在图形界面才需要的资产。

修复：spec 里给命令行版额外加一层关键字裁剪（`_CLI_DROP_KEYWORDS`），
明确「要图形界面用 DownloadHelper.exe，要纯命令行用 dl-helper.exe」。

### 缺陷 14：打包时文件被占用
重新打包时报 `PermissionError: [WinError 5]` 于 `qgif.dll`，
原因是上一轮启动的托盘进程还在运行、锁住了 DLL。
打包前必须先结束 `DownloadHelper` / `dl-helper` 进程。

### 第二轮最终验收
| 项 | 结果 |
|---|---|
| 单元测试 | 148 项通过 |
| UI 阻塞证明 | 注入同步执行后 5 failed / 恢复后 6 passed |
| cmd_tray 检查 | 5/5 项通过 |
| 真实托盘启动 | 未崩溃，菜单 5 项，识别与拖放正常 |
| 真实配置污染 | 跑完套件后不存在 |

---

## 十四、用户反馈修复：双击无界面 + 闪退

### 反馈原文
> 为什么双击打不开它的ui界面，点立刻解析才会出来，并且还会闪退

### 根因分析（两条独立的缺陷）

#### 缺陷 15：托盘程序根本没有主窗口
`tray_main.py` 只创建了 `QSystemTrayIcon` 并进入事件循环，
没有任何窗口。用户双击 exe 后，程序确实启动了（日志有记录），
但界面上只在通知区域多一个小图标 —— 极易被当成「没打开」。
「点立即解析才出来窗口」正是因为那一刻弹的是**勾选对话框**，
不是主窗口。

#### 缺陷 16（闪退直接原因）：后台线程创建 Qt 控件
第二轮为了修「界面卡死」，把 `_handle_share_interactive` 整体丢进
`TaskRunner` 的后台线程。而该函数内部会执行：
```
_choose_files -> QApplication.instance() + FilePickerDialog.exec()
```
Qt 要求所有控件只能在主线程创建与运行。实测证据：
```
[后台] 即将 exec()
QObject::startTimer: current thread's event dispatcher has already been destroyed
QWaitCondition: Destroyed while threads are still waiting
```
后台线程**没有事件分发器**，`exec()` 进去就出不来；在打包后的 Qt 上
这会直接崩进程，且不抛 Python 异常 —— 所以日志里只有「任务开始」没有下文。

#### 缺陷 17：after() 的回调根本没执行
修复过程中发现 `TrayApp.after()` 用了
`QMetaObject.invokeMethod(..., Q_ARG(object, func))`，
实测抛 `Unable to find a QMetaType for "object"`，
异常被吞掉，回调静默丢失。若不发现这点，「解析完回主线程弹窗」的链路依旧断。

### 修复方案

**职责重新划分**（核心）：
| 阶段 | 线程 | 原因 |
|---|---|---|
| 解析分享（token/detail/preview） | 后台 | 纯网络，避免卡 UI |
| 弹勾选窗口 | **主线程** | Qt 控件只能主线程 |
| 提交下载 + 轮询 | 后台 | 调 ghd.exe 子进程 + 长等待 |

为此把 `_handle_share_interactive` 拆成三个可独立调用的函数：
`parse_share_only` / `_choose_files`（保持原样）/ `download_tree`。

**其他修复**：
- 新增 `main_window.MainWindow`：双击启动即显示，含输入框、快捷操作、状态区；
  关闭时收进托盘不退出；双击托盘图标可重新唤出。
- `after()` 改用「信号 + 队列」：`_call_requested` 信号跨线程发射时
  自动排队到主线程执行，不再依赖 `Q_ARG(object)`。
- 新增 `single_instance.InstanceLock`：防止重复双击启动多个进程
  （多实例会争抢托盘图标、复制一次触发两次下载）；
  第二个实例会写信号文件，已有实例检测到后把窗口唤到前台。

### 验收（真实 Windows 平台，非 offscreen）
| 项 | 结果 |
|---|---|
| 启动后主窗口可见 | ✅ 标题 Download Helper，状态「就绪」 |
| after() 回调线程 | ✅ MainThread |
| 双击托盘唤起窗口 | ✅ 隐藏后双击恢复可见 |
| 文件拖放识别 | ✅ 提取出 dragtest2 |
| 单元测试 | 165 项通过 |
| prove-it | 后台碰 Qt：注入后 1 failed / 恢复 4 passed；after 失效：注入后 1 failed / 恢复 1 passed |
