# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

产出两个可执行文件：
  dl-helper.exe  命令行版（ls / link / get / pick / tray 全部子命令）
  DownloadHelper.exe  无控制台版本，直接启动托盘（双击即用）

要点：
- 隐藏导入：rapidocr / onnxruntime 的部分模块是动态加载的，必须显式声明。
- 排除模块：PySide6 里我们没用到的大件（webengine、pdf、multimedia 等）全部剔除，
  能把体积从 200MB+ 压到几十 MB。
- 不打包 ghd.exe：它是 Ghost Downloader 的一部分，运行时按 PATH/配置查找。
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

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
    "dlhelper.single_instance",
]
hiddenimports += collect_submodules("rapidocr_onnxruntime")

# ---- 数据文件（图标，OCR 模型与配置）----
# 图标必须进包：托盘与窗口运行时从 _MEIPASS/assets 读，
# 缺了会退回代码绘制的兜底图标（能跑，但难看）。
datas = []
if (ROOT / "assets" / "icon.ico").is_file():
    datas.append((str(ROOT / "assets" / "icon.ico"), "assets"))
    datas.append((str(ROOT / "assets" / "icon.png"), "assets"))
for package in ("rapidocr_onnxruntime",):
    try:
        datas += collect_data_files(package)
    except Exception:
        pass

# ---- 排除：体积大户里没用的部分 ----
excludes = [
    "tkinter",
    "matplotlib",
    "pandas",
    "scipy",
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
    "libscipy_openblas",
    "opengl32sw",
    "vulkan-1",
    "d3dcompiler",
)


def _prune(analysis) -> None:
    """剔除用不到的二进制，减小产物体积。"""
    kept = []
    for entry in analysis.binaries:
        name = (entry[0] or "").lower()
        if any(key.lower() in name for key in _DROP_BINARY_KEYWORDS):
            continue
        kept.append(entry)
    analysis.binaries = kept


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
    "cv2",
    "onnxruntime",
    "rapidocr",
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
    console=False,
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