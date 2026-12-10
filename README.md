# Download Helper

<img src="assets/icon_256.png" width="96" alt="Download Helper 图标">

把「夸克网盘分享链接 → 文件下载完成」从五步手动操作压缩成一步。

复制一条分享链接，剩下的交给它。

## 启动哪一个

打包后会得到两个 exe，**日常用 `DownloadHelper.exe`**：

| 程序 | 形态 | 什么时候用 |
|---|---|---|
| `DownloadHelper.exe` | 托盘常驻，无黑窗 | 日常使用：双击即启动，复制链接自动处理 |
| `dl-helper.exe` | 命令行 | 脚本、批处理、CI 里调用子命令 |

从源码运行时对应的两条命令：

```powershell
uv run python tray_main.py            # 托盘版，等同 DownloadHelper.exe
uv run dl-helper ls "分享链接"         # 命令行版，等同 dl-helper.exe
```

### 为什么发布的是 zip 而不是单个 exe

PyInstaller 的**目录模式**：exe 只有 7.7 MB，真正的运行库在旁边的 `_internal/`（266 MB）里。
所以发布的 zip 需要**整个文件夹一起解压**，只拿 exe 出来是跑不起来的。

之所以不做成单文件 exe，是实测过代价：

| 模式 | 首次启动 | 再次启动 | 说明 |
|---|---|---|---|
| 目录模式（当前） | 6.6 s | 0.2 s | 直接读文件（首次含 Windows 预读，偏慢） |
| 单文件 exe | **12.4 s** | 1.5 s | 每次都要把 266 MB 解压到 `%TEMP%` |

单文件看起来省事，但托盘程序每次开机首启都要等十几秒解压，
而且 `%TEMP%` 里会留一份副本。目录模式省这个开销，代价只是要解压一次文件夹。

## 界面

界面风格对齐 Ghost Downloader（Fluent Design），配色取自其真实窗口的像素采样：

![与 Ghost Downloader 对照](docs/images/compare_ui.png)

勾选窗口（默认全不选，避免误下）：

![勾选窗口](docs/images/picker_empty.png)

按类型过滤后「只选筛选结果」，底部统计与实际会下载的数量严格一致：

![按类型过滤](docs/images/picker_filtered_mkv.png)

## 这个工具解决什么

夸克网盘的分享内容通常要这样下载：

1. 转存到你自己的网盘（需要空间）
2. 在自己的网盘里选中文件
3. 生成一条新的分享链接
4. 粘到某个在线解析站，换出直链
5. 把直链丢进下载器

Download Helper 把 1~4 全部省掉：解析、取直链、推送下载器一步完成。
**不需要转存，因此不占用网盘配额；也不需要会员。**

## 工作原理

夸克的分享页有几个未公开接口，配合使用即可直接拿到文件直链：

```
分享链接
  └─ POST /share/sharepage/token            获取 stoken
     └─ GET  /share/sharepage/detail        列出文件树（fid / share_fid_token / size）
        ├─ GET  /share/sharepage/rich_text/preview  (fr=h5)
        │     → 公开 CDN 直链 dl-c-*.drive.quark.cn
        │       免鉴权、有效期 6~23 小时、不占配额  ← 主力路径
        └─ POST /file/download               访客直链（仅小文件，约 4 分钟有效）
  └─ ghd add <直链>                          推送到 Ghost Downloader
```

实测数据：

| 文件大小 | 取链方式 | 结果 | 有效期 | 占配额 |
|---|---|---|---|---|
| 任意 | `rich_text/preview` | ✅ 公开 CDN，Range 正常 | 6~23 小时 | 否 |
| ≤ 10 MiB | `/file/download` | ✅ 需同会话 Cookie | ≈ 4 分钟 | 否 |
| > 10 MiB | `/file/download` | ❌ 返回 23018 大小限制 | — | — |

大文件这条路是关键：3.66 GB 的视频、3.99 GB 的 mkv 都验证过可以正常断点续传下载。

## 环境要求

- Windows（下载器是 Windows 程序；解析层本身跨平台）
- Python 3.12+
- [uv](https://github.com/astral-sh/uv)
- [Ghost Downloader](https://github.com/XiaoYouChR/Ghost-Downloader-3)（提供 `ghd` 命令行）

## 安装

```powershell
git clone https://github.com/midor111/download-helper.git   # 私有仓库，需先登录 gh
cd download-helper
uv sync
uv pip install -e .
```

图形界面需要 Qt（可选，不装则自动使用终端勾选）：

```powershell
uv pip install pyside6-essentials
```

> 注意要装 `pyside6-essentials` 而不是 `pyside6`。
> 完整包会带上 webengine（125 MB），本项目完全用不到，实测还容易卡在下载。

图片识别需要 OCR（可选）：

```powershell
uv pip install rapidocr-onnxruntime
```

## 使用

### 托盘模式（推荐）

```powershell
uv run dl-helper tray
```

常驻托盘后：

- **复制夸克分享链接** → 自动解析，弹窗勾选，推送下载
- **截图里有链接** → 右键托盘「从图片文件识别」，或直接复制图片进剪贴板
- 右键菜单：立即解析剪贴板 / 打开输出目录 / 暂停监听 / 退出

### 命令行

```powershell
uv run dl-helper ls   "https://pan.quark.cn/s/xxxx"              # 列出文件树
uv run dl-helper link "https://pan.quark.cn/s/xxxx" --index 0    # 取单个直链
uv run dl-helper get  "https://pan.quark.cn/s/xxxx" --index 0,3  # 按序号下载
uv run dl-helper get  "https://pan.quark.cn/s/xxxx" --all --dry-run
uv run dl-helper pick "https://pan.quark.cn/s/xxxx"              # 勾选后下载
uv run dl-helper pick "https://pan.quark.cn/s/xxxx" --cli        # 强制终端勾选
```

带提取码：

```powershell
uv run dl-helper ls "https://pan.quark.cn/s/xxxx" --pwd abcd
```

### 终端勾选操作

没有图形环境时（或在服务器上）用这套：

| 操作 | 输入 |
|---|---|
| 选指定序号 | `0,3,5-8` |
| 全选 / 清空 | `all` / `none` |
| 按扩展名选 | `.mkv` |
| 搜索显示 | `/关键词` |
| 翻页 | `ls` / `ls 2` |
| 确认 / 取消 | `done` / `quit` |

## 打包成 exe

```powershell
uv pip install pyinstaller
uv run pyinstaller dlhelper.spec --noconfirm --clean
```

产出：

- `dist/dl-helper/dl-helper.exe` — 命令行版
- `dist/DownloadHelper/DownloadHelper.exe` — 托盘版，双击即用

## 配置

| 项 | 位置 / 变量 |
|---|---|
| ghd 路径 | 环境变量 `DLHELPER_GHD`，或自动探测 |
| 下载账本 | `.dlhelper/ledger.json` |
| 界面偏好 | `~/.dlhelper/ui.json` |
| 托盘日志 | `~/.dlhelper/tray.log` |

ghd 的并发上限、默认下载目录直接从 Ghost Downloader 的
`%LOCALAPPDATA%GhostDownloaderUserConfig.json` 读取，跟着你的设置走。

## 开发

```powershell
uv run pytest tests -q                     # 单元测试（176 项，离线）
uv run python tools/verify/verify_m1.py    # 联网：验证直链可下载
```

项目结构：

```
src/dlhelper/
  models.py      RemoteFile / ShareInfo / FileTree
  errors.py      分层异常
  quark.py       解析层：token → detail → preview/download
  ghd.py         Ghost Downloader 适配（含配置读取）
  downloader.py  调度：账本去重、轮询、失败重推
  extract.py     从文本/图片提取链接与提取码
  ocr.py         RapidOCR 封装
  picker.py      图形勾选窗口
  cli_picker.py  终端勾选
  tray.py        托盘与剪贴板监听
  cli.py         命令行入口
docs/
  architecture.md              结构、线程模型、模块职责
  decisions-quark.md / decisions-baidu.md 实测事实
tools/
  probes/   接口行为探针（需联网）
  verify/   端到端验证与截图
```

## 已知限制

- 仅支持夸克网盘。
- 归档文件（`.rar`/`.7z`）走 H5 路径尚未用真实样本验证，
  按 fid 签发、与文件类型无关，风险较低。
- 加密分享（提取码）的完整链路待更多样本验证。
- 依赖 Ghost Downloader；如果它改了 `ghd` 的 JSON 协议，适配层需要同步。

## 说明

本工具仅用于下载你自己有权访问的分享内容。请遵守网盘服务条款与当地法律。

## License

MIT