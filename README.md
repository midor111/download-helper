# Download Helper

<img src="win64/assets/icon_256.png" width="96" alt="Download Helper 图标">

把「网盘分享链接 → 文件下载完成」从五步手动操作压缩成一步。

支持夸克、百度、UC、蓝奏云、蓝奏云优享、小飞机盘六个网盘。

复制一条分享链接，剩下的交给它。

## 启动哪一个

打包后会得到两个 exe，**日常用 `DownloadHelper.exe`**：

| 程序 | 形态 | 什么时候用 |
|---|---|---|
| `DownloadHelper.exe` | 托盘常驻，无黑窗 | 日常使用：双击即启动，复制链接自动处理 |
| `dl-helper.exe` | 命令行 | 脚本、批处理、CI 里调用子命令 |

从源码运行时对应的两条命令：

```powershell
uv run python win64/tray_main.py       # 托盘版，等同 DownloadHelper.exe
uv run dl-helper ls "分享链接"         # 命令行版，等同 dl-helper.exe
```

### 为什么发布的是 zip 而不是单个 exe

PyInstaller 的**目录模式**：exe 只有约 5.4 MB，真正的运行库在旁边的 `_internal/` 里
（当前产物：托盘版整目录约 141 MB、命令行版约 26 MB；签名改为纯 Python AES 后不再打包 Crypto）。
所以发布的 zip 需要**整个文件夹一起解压**，只拿 exe 出来是跑不起来的。

之所以不做成单文件 exe，是实测过代价：

| 模式 | 首次启动 | 再次启动 | 说明 |
|---|---|---|---|
| 目录模式（当前） | 6.6 s | 0.2 s | 直接读文件（首次含 Windows 预读，偏慢） |
| 单文件 exe | **12.4 s** | 1.5 s | 每次都要把全部运行库解压到 `%TEMP%` |

单文件看起来省事，但托盘程序每次开机首启都要等十几秒解压，
而且 `%TEMP%` 里会留一份副本。目录模式省这个开销，代价只是要解压一次文件夹。

## 界面

界面风格对齐 Ghost Downloader（Fluent Design），配色取自其真实窗口的像素采样：

![与 Ghost Downloader 对照](win64/docs/images/compare_ui.png)

勾选窗口（默认全不选，避免误下）：

![勾选窗口](win64/docs/images/picker_empty.png)

按类型过滤后「只选筛选结果」，底部统计与实际会下载的数量严格一致：

![按类型过滤](win64/docs/images/picker_filtered_mkv.png)

## 手机版（安卓）

手机上也有一套轻壳，见 [android/README.md](android/README.md)：

| 项 | 值 |
|---|---|
| 产物 | `dist-android/DLHelper-0.8.0-arm64.apk`（约 24.6 MiB；每次构建自动同步）|
| 架构 | 仅 arm64-v8a，Android 8.0+（minSdk 26）|
| 分工 | 手机只做「解析 → 取直链」，**下载仍交给 Ghost Downloader 安卓版** |
| 推送方式 | 优先走 GD 的浏览器桥接 WebSocket（能带请求头，百度直链也能下）；连不上则退回系统分享 |

解析代码直接挂载仓库里的 `shared/dlhelper/` 与 `android/python/dlhelper/mobile.py`，**没有第二份实现**；界面是原生 Kotlin
（PySide6 在 Android 上跑不起来）。

构建：`pwsh -File android/build_apk.ps1`（构建完自动复制到 `dist-android/`，两处是同一份）。

> 手机版已做过离线、JVM 与 APK 构建验证；本地构建沿用 debug 签名。
> 本次新增的删除记录、应用内检查更新/下载/系统安装流程**尚未在真机上验证**；
> 正式 Release 的稳定签名需要仓库配置 Secrets（见 [android/README.md](android/README.md)）。
> 详见 [win64/docs/android-status.md](win64/docs/android-status.md)。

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

图片识别需要二维码 + OCR 依赖（可选）：

```powershell
uv pip install zxing-cpp tesserocr
```

> 二维码用 `zxing-cpp`（1.2 MB），文字兜底用 `tesserocr`（tesseract 5.x 静态链接，自带 DLL）。
> 中文语言包在 `win64/assets/tessdata/`，随仓库提供，不需要另外装。

## 使用

### 托盘模式（推荐）

```powershell
uv run dl-helper tray
```

常驻托盘后：

- **复制夸克分享链接** → 自动解析，弹窗勾选，推送下载
- **截图里有链接** → 右键托盘「从图片文件识别」，或直接复制图片进剪贴板
- 右键菜单：立即解析剪贴板 / 打开输出目录 / 暂停监听 / 退出
- **选定输出目录**：主窗口点「选择输出目录…」（或勾选窗口底部的「更改…」），选定后会记住并用于后续下载；不选则沿用下载器默认目录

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
uv run pyinstaller win64/dlhelper.spec --noconfirm --clean
```

产出：

- `dist/dl-helper/dl-helper.exe` — 命令行版
- `dist/DownloadHelper/DownloadHelper.exe` — 托盘版，双击即用

## 配置

| 项 | 位置 / 变量 |
|---|---|
| ghd 路径 | 环境变量 `DLHELPER_GHD`，或自动探测 |
| 百度登录态（可选） | `DLHELPER_BAIDU_BDUSS` + `DLHELPER_BAIDU_STOKEN` |
| 下载账本 | `.dlhelper/ledger.json` |
| 界面偏好 | `~/.dlhelper/ui.json` |
| 托盘日志 | `~/.dlhelper/tray.log` |

### 百度网盘：什么时候需要配、怎么配

**不配也能用**，分界线很清楚：

| 场景 | 不配凭证 | 配了凭证 |
|---|---|---|
| 夸克分享（任意大小） | ✅ | ✅ |
| 百度分享 ≤ 约 48MB | ✅ | ✅ |
| 百度分享 > 约 50MB | ❌ 报「未签发直链」 | ✅ 转存后取链 |

大文件走的是「转存到你自己的网盘再取链」，所以需要你的登录态。
**这两个值等同于你的百度账号密码，只存在你自己的环境变量里**，
本程序不写盘、不上传、不写日志。

**配置方法（任选一种）**：

最省事的是界面里点：**主窗口上的「配置百度登录态…」按钮**，或者托盘右键菜单里的同一项。
双击 exe 打开的就是主窗口，配完当次就能用。

也可以走命令行：

```powershell
# 托盘版（在解压目录里）
.\DownloadHelper.exe --login

# 或者命令行版
.\dl-helper.exe login
```

按提示粘贴两个值即可（整段 Cookie 直接粘也行，程序自己截取）。
程序会**当场验证登录态**是否真的完整
（能取到 bdstoken 才算通过），然后写进你的用户环境变量。

**取这两个值**：浏览器登录 [pan.baidu.com](https://pan.baidu.com) → 按 `F12` →
`Application`（Chrome/Edge）→ 左侧 `Cookies` → `https://pan.baidu.com` →
在列表里找 `BDUSS` 和 `STOKEN` 两行，复制 `Value` 列的内容。

也可以手动设（不推荐，值太长容易出错）：

```powershell
[Environment]::SetEnvironmentVariable('DLHELPER_BAIDU_BDUSS', '粘贴BDUSS', 'User')
[Environment]::SetEnvironmentVariable('DLHELPER_BAIDU_STOKEN', '粘贴STOKEN', 'User')
```

配好后自检一下：

```powershell
DownloadHelper.exe --doctor    # 逐项报告 二维码 / OCR / 下载器 是否可用
```

想取消配置就删掉这两个变量（值设为空字符串亦可）。

ghd 的并发上限、默认下载目录直接从 Ghost Downloader 的
`%LOCALAPPDATA%GhostDownloaderUserConfig.json` 读取，跟着你的设置走。

## 开发

```powershell
uv run pytest win64/tests -q               # 单元测试（593 项，离线）
uv run python win64/tools/verify/verify_m1.py    # 联网：验证直链可下载
```

项目结构：

```
shared/dlhelper/           两端共用的解析核心（唯一一份实现）
  core/                    纯数据与异常（零依赖）
  ports/                   Provider / DownloaderPort 等协议
  adapters/netdisk/        六个网盘适配器与注册表
  app/                     用例编排（parse_share / download_files）
  quark.py baidu*.py       网盘客户端实现
  extract.py ocr.py qr.py  文本/图片链接提取与识别
  models.py errors.py credential_store.py  共享数据/错误/凭据
win64/                     Windows 桌面端
  dlhelper/                桌面实现（分层见 win64/docs/architecture.md）
    ui/                    Qt 主窗口、勾选器、托盘、登录面板、主题
    adapters/download/     ghd 与 downloader 调度
    infra/                 config / task_runner / single_instance / console_bridge
    cli/                   命令行入口（包，公开 API 在 dlhelper.cli）
    app/flow.py            Windows 流程编排组合根
    <顶层薄转发>.py         旧公开模块名到新分层模块的兼容别名
  tray_main.py main.py     Windows 托盘与命令行入口
  dlhelper.spec            PyInstaller 配置（源码根 shared + win64）
  assets/ tests/ tools/ docs/   Windows 资源、测试、工具与文档
android/                   安卓工程（Kotlin + Chaquopy）
  app/src/                 Kotlin 源码与资源
  python/dlhelper/         mobile.py：Kotlin↔Python JSON 桥入口
  build_apk.ps1 prune_python_assets.py jvm_test.ps1 README.md
.github/                   CI 工作流（release 同时构建 Android 与 Windows）
tools/release/             两端共用的版本规则与安卓更新清单工具（CI/Gradle 调用）
pyproject.toml uv.lock     包配置与锁文件（hatch 包根 = shared/dlhelper）
```

### 迁移说明（v0.8.2 之后）

- 运行时 `dlhelper` 是一个合并包：`shared/dlhelper/__init__.py` 扩展 `__path__`，把 `win64/dlhelper/` 与 `android/python/dlhelper/` 纳入同一命名空间。
- `win64/dlhelper/` 顶层的旧名模块（如 `tray.py`、`picker.py`）是 `sys.modules` 别名，指向 `ui/` 等真实分层实现；保留旧 `import dlhelper.tray` 调用兼容。
- 新增代码请直接 import 分层路径（如 `dlhelper.ui.picker`、`dlhelper.adapters.download.downloader`、`dlhelper.infra.task_runner`）。
- 安卓与 Windows 共用 `shared/dlhelper`：网盘解析、模型、端口、适配器、编排与输入解析只有一份，不复制实现。

## 已知限制

- **支持六个网盘**：夸克、百度、UC、蓝奏云、蓝奏云优享、小飞机盘。
  其他网盘（阿里、115、天翼等）不支持。

  | 网盘 | 分享链接形态 |
  |---|---|
  | 夸克 | `https://pan.quark.cn/s/xxxx` |
  | 百度 | `https://pan.baidu.com/s/1xxxx` |
  | UC | `https://drive.uc.cn/s/xxxx` / `https://fast.uc.cn/s/xxxx` |
  | 蓝奏云 | `https://www.lanzou.com/xxxx`（也认 lanzoui / lanzoux / lanzoup / lanzn 等变体） |
  | 蓝奏云优享 | `https://www.ilanzou.com/s/xxxx` |
  | 小飞机盘 | `https://www.feijipan.com/s/xxxx` / `https://www.feijix.com/s/xxxx` |

  **UC 已用真实分享端到端验证**（5 个文件 / 5.75GB，完整下载落盘且大小一致）。
  蓝奏云 / 蓝奏云优享 / 小飞机盘已实现解析与取直链且能连通服务端，
  但尚未用真实分享跑通完整下载（见 `win64/docs/decisions-netdisks.md` 的「已知未验证项」）。
- **百度大文件需要配登录态**（见上面「百度网盘：什么时候需要配」）。不配只能下
  ≤ 约 48MB 的文件。
- **百度免费账号下载很慢**：约 100–300 KB/s，建议并发 1、单次分片 ≤5MB。
  3.8GB 的文件要数小时。这是百度的限速策略，不是本程序能改的。
- 归档文件（`.rar`/`.7z`）走 H5 路径尚未用真实样本验证，
  按 fid 签发、与文件类型无关，风险较低。
- 依赖 Ghost Downloader；如果它改了 `ghd` 的 JSON 协议，适配层需要同步。
- 命令行版 `dl-helper.exe` **不含 OCR**（控制体积），图片识别请用托盘版。
  跑 `doctor` 会明确报出来，不会假装可用。

## 说明

本工具仅用于下载你自己有权访问的分享内容。请遵守网盘服务条款与当地法律。

## License

MIT
