# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

产出两个可执行文件：
  dl-helper.exe  命令行版（ls / link / get / pick / tray 全部子命令）
  DownloadHelper.exe  无控制台版本，直接启动托盘（双击即用）

要点：
- 隐藏导入：zxing-cpp / tesserocr 是 C 扩展，必须显式声明。
- 排除模块：PySide6 里我们没用到的大件（webengine、pdf、multimedia 等）全部剔除，
  能把体积从 200MB+ 压到几十 MB。
- 不打包 ghd.exe：它是 Ghost Downloader 的一部分，运行时按 PATH/配置查找。
"""

import sys
from pathlib import Path

# 2026-12-11：rapidocr 换成 zxing-cpp + tesserocr 后，
# 不再需要 collect_data_files / collect_submodules（那是给 rapidocr 收模型的）。
# tesseract 的 DLL 由 PyInstaller 的 hook 自动带（实测会收进 _internal/）。

# SPECPATH 在不同 PyInstaller 版本下指向不一致（实测指向了父目录），
# 因此以 spec 文件自身位置为准。
ROOT = Path(SPECPATH)
if not (ROOT / "main.py").exists():
    ROOT = Path(SPECPATH).parent
if not (ROOT / "main.py").exists():
    ROOT = Path.cwd()
SRC = ROOT / "src"

# ---- 隐藏导入 ----
hiddenimports = [
    "dlhelper",
    "dlhelper.cli",
    "dlhelper.flow",
    "dlhelper.client_factory",
    "dlhelper.credential_store",
    "dlhelper.commands_ops",
    "dlhelper.quark",
    "dlhelper.baidu",
    "dlhelper.baidu_parse",
    "dlhelper.baidu_transfer",
    "dlhelper.ghd",
    "dlhelper.downloader",
    "dlhelper.picker",
    "dlhelper.cli_picker",
    "dlhelper.extract",
    "dlhelper.config",
    "dlhelper.tray",
    "dlhelper.ocr",
    "dlhelper.qr",
    "dlhelper.task_runner",
    "dlhelper.theme",
    "dlhelper.file_row",
    "dlhelper.main_window",
    "dlhelper.login_panel",
    "dlhelper.single_instance",
    "dlhelper.console_bridge",
    "dlhelper.app_icon",
    # 分层后的新模块：漏一个打包后就静默缺功能（不报错）
    "dlhelper.core",
    "dlhelper.core.models",
    "dlhelper.core.errors",
    "dlhelper.ports",
    "dlhelper.ports.provider",
    "dlhelper.ports.downloader",
    "dlhelper.ports.credentials",
    "dlhelper.ports.notifier",
    "dlhelper.app",
    "dlhelper.app.parse",
    "dlhelper.app.download",
    "dlhelper.adapters",
    "dlhelper.adapters.netdisk",
    "dlhelper.adapters.netdisk.registry",
    "dlhelper.adapters.netdisk.quark_adapter",
    "dlhelper.adapters.netdisk.baidu_adapter",
    # 2026-12-11 新增：UC / 蓝奏云 / 蓝奏云优享 / 小飞机盘
    "dlhelper.adapters.netdisk.uc",
    "dlhelper.adapters.netdisk.lanzou",
    "dlhelper.adapters.netdisk.panshare",
    "dlhelper.adapters.netdisk.ilanzou",
    "dlhelper.adapters.netdisk.feijipan",
    "dlhelper.core.signing",
    "dlhelper.core.netdisks",
    "Crypto",
    "Crypto.Cipher",
    "Crypto.Cipher.AES",
    "Crypto.Util",
    "Crypto.Util.Padding",
    "dlhelper.ui",
    "dlhelper.ui.choose",
]
# 二维码 + OCR：2026-12-11 从 rapidocr 换成 zxing-cpp + tesserocr。
# 不再收集 rapidocr / onnxruntime 的子模块。
hiddenimports += ["zxingcpp", "tesserocr", "qrcode"]

# ---- 数据文件（图标，OCR 模型与配置）----
# 图标必须进包：托盘与窗口运行时从 _MEIPASS/assets 读，
# 缺了会退回代码绘制的兜底图标（能跑，但难看）。
datas = []
if (ROOT / "assets" / "icon.ico").is_file():
    datas.append((str(ROOT / "assets" / "icon.ico"), "assets"))
    datas.append((str(ROOT / "assets" / "icon.png"), "assets"))

# Tesseract 语言包：chi_sim（中文）+ eng（URL/提取码里的拉丁字符）。
# 合计 6.28MB。**必须进包**，否则打包后 OCR 报「找不到 tessdata」。
# 源码运行时 ocr.tessdata_dir() 从仓库 assets/tessdata 读；
# 打包后从 _MEIPASS/assets/tessdata 读，所以这里放进 assets 子目录。
_tessdata = ROOT / "assets" / "tessdata"
if _tessdata.is_dir():
    for _f in _tessdata.glob("*.traineddata"):
        datas.append((str(_f), "assets/tessdata"))

# onnxruntime 已随 rapidocr 一起移除（2026-12-11），不再需要手工收集它的 DLL。

# ---- 排除：体积大户里没用的部分 ----
excludes = [
    "tkinter",
    "matplotlib",
    "pandas",
    "scipy",
    # 2026-12-11：OCR 换成 zxing-cpp + tesserocr 后，这条链上一个都不需要了。
    # numpy 尤其要排除：它只是 pytest 的 dev 依赖，运行时零引用，
    # 但 PyInstaller 会把 26MB 的 numpy.libs 一起收进去。
    "numpy",
    "numpy.libs",
    "cv2",
    "onnxruntime",
    "rapidocr_onnxruntime",
    "rapidocr",
    "shapely",
    "pyclipper",
    "IPython",
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech",
    "PySide6.QtUiTools",
    # OpenGL 软件渲染后端（19.7MB）只在没有显卡驱动的机器上才需要，
    # 而本工具界面只有一张表格，用系统 GDI 即可。
    "PySide6.QtOpenGL",
    # OCR 只用图像预处理，不需要视频编解码与科学计算
    "cv2.videoio_registry",
]

# 体积优化：opencv 自带的 ffmpeg（39MB）与 scipy 的 openblas（19.6MB）对本项目无用。
# 在 Analysis 之后按文件名剔除，比 excludes 更精确（excludes 只作用于 Python 模块）。
_DROP_BINARY_KEYWORDS = (
    "opencv_videoio_ffmpeg",
    # 2026-12-11 起 cv2 / onnxruntime 已不在依赖里，这几条是兜底：
    # 万一某个间接依赖又把它们拉进来，这里直接剔掉。
    "cv2",
    "onnxruntime",
    # 不要删 libscipy_openblas：它虽然叫 scipy，实际是 numpy 的 BLAS 后端，
    # 是 numpy/_core/_multiarray_umath 的硬依赖。删掉后 numpy 直接起不来，
    # 表现为「DLL load failed while importing _multiarray_umath」，
    # 进而 cv2 和 rapidocr 全部 ImportError——报错说「没装 OCR 依赖」，
    # 极具误导性（实测 2026-12-10，打包后图片识别全废）。
    "opengl32sw",
    "vulkan-1",
    "d3dcompiler",
    # ---- Qt：excludes 对 DLL 完全无效，必须在这里剔 ----
    # 实测 2026-12-11：excludes 里写了 QtQuick/QtQml/QtPdf/QtOpenGL，
    # 产物里这些 DLL 一个不少（21.2MB）。原因是 excludes 只作用于 Python 模块导入，
    # 而它们是 QtWidgets.pyd 的二进制依赖，PyInstaller 按 DLL 依赖图无条件收集。
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6virtualkeyboard",
    # QtOpenGL 保留：Qt6Gui 的软件渲染路径会用到，删了可能黑屏/崩溃
    # （本项目界面只有一张表格，但 Qt6Gui 内部仍可能加载 OpenGL 上下文）
)


def _prune(analysis) -> None:
    """剔除用不到的二进制与翻译文件，减小产物体积。"""
    kept = []
    for entry in analysis.binaries:
        name = (entry[0] or "").lower()
        if any(key.lower() in name for key in _DROP_BINARY_KEYWORDS):
            continue
        kept.append(entry)
    analysis.binaries = kept

    # Qt 翻译：PySide6/translations 下 99 个 .qm 共 6.7MB，
    # 而本项目界面是纯中文自绘文案，真正需要的只有 qtbase_zh_*（0.26MB）。
    # 其余 98 个语言文件对用户没有任何作用。
    kept_datas = []
    for entry in analysis.datas:
        name = (entry[0] or "").replace("\\", "/").lower()
        if "pyside6/translations/" in name:
            base = name.rsplit("/", 1)[-1]
            if not base.startswith("qtbase_zh"):
                continue
        kept_datas.append(entry)
    analysis.datas = kept_datas


common = dict(
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# ---- 入口 1：命令行 ----
# 命令行版会按需导入 GUI/OCR，但 PyInstaller 会把它们全收进来。
# 为了不让 CLI 包膨胀到 270MB，这里额外裁掉仅在托盘/图形界面才需要的重资产：
# 用户要图形界面请用 DownloadHelper.exe，要纯命令行用 dl-helper.exe。
_CLI_DROP_KEYWORDS = (
    # 2026-12-11 起 cv2/onnxruntime/rapidocr 已不在依赖树里，
    # 这几条留着是为了兜底（间接依赖把它们拉回来时仍然剔除）。
    "cv2",
    "onnxruntime",
    "rapidocr",
    # 新 OCR 栈：tesserocr 的 libs 有 55MB（含 31.6MB 的 ICU 数据），
    # CLI 版按设计不带 OCR（doctor 报「OCR 缺失」是预期行为）。
    # 这里一并裁掉，否则 CLI 包会从 116MB 涨到 175MB。
    "tesserocr",
    "tesseract55",
    "icudt",
    "icuuc",
    "leptonica",
    "zxingcpp",
    "Qt6Quick",
    "Qt6Qml",
    "Qt6Pdf",
    "Qt6WebEngine",
    "opencv",
    "_avif",
)

a_cli = Analysis([str(ROOT / "main.py")], **common)
_prune(a_cli)
_cli_keep = []
for entry in a_cli.binaries:
    name = (entry[0] or "").lower()
    if any(key.lower() in name for key in _CLI_DROP_KEYWORDS):
        continue
    _cli_keep.append(entry)
a_cli.binaries = _cli_keep

_cli_excl = []
for name in a_cli.datas:
    low = (name[0] or "").lower()
    if any(key.lower() in low for key in _CLI_DROP_KEYWORDS):
        continue
    _cli_excl.append(name)
a_cli.datas = _cli_excl
pyz_cli = PYZ(a_cli.pure, a_cli.zipped_data)
exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [],
    exclude_binaries=True,
    name="dl-helper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ROOT / "assets" / "icon.ico"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll_cli = COLLECT(
    exe_cli,
    a_cli.binaries,
    a_cli.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="dl-helper",
)

# ---- 入口 2：托盘（双击启动，无控制台）----
a_tray = Analysis([str(ROOT / "tray_main.py")], **common)
_prune(a_tray)
pyz_tray = PYZ(a_tray.pure, a_tray.zipped_data)
# console=True（PE Subsystem=3），不是 False。
#
# 实测 2026-12-11：合并成单包后，DownloadHelper.exe 既要能双击启动托盘，
# 又要能 `--cli` 当命令行用。先试过 console=False + AttachConsole，
# 失败原因是 Windows 的 cmd/PowerShell **不等待 GUI 子系统进程**：
# 提示符立刻返回，输出随后追加，和下一行提示符挤在同一行（用户截图实证）。
# 这是子系统语义，改代码救不回来。
#
# console=True 后：
#   - CLI 模式：父进程正常等待、正常收输出（实测 1338ms，有序）
#   - 托盘模式：入口里先 ShowWindow(SW_HIDE) + FreeConsole 脱离，
#     实测 Qt 仍能初始化、窗口正常、干净退出
exe_tray = EXE(
    pyz_tray,
    a_tray.scripts,
    [],
    exclude_binaries=True,
    name="DownloadHelper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ROOT / "assets" / "icon.ico"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll_tray = COLLECT(
    exe_tray,
    a_tray.binaries,
    a_tray.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="DownloadHelper",
)