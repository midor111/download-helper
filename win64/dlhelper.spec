# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：dl-helper.exe（命令行）与 DownloadHelper.exe（托盘，也可 --cli）。"""
import sys
import shutil as _shutil
from pathlib import Path

ROOT = Path(SPECPATH)
if not (ROOT / "main.py").exists():
    ROOT = Path(SPECPATH).parent
if not (ROOT / "main.py").exists():
    ROOT = Path.cwd()
REPO = ROOT.parent
SRC = REPO / "shared"

# 静态分析不执行 shared/dlhelper/__init__.py 的动态 __path__；把两个源码根合并成临时包 build/_merged/dlhelper。
_MERGED = REPO / "build" / "_merged"
_MERGED_PKG = _MERGED / "dlhelper"
if _MERGED.exists():
    _shutil.rmtree(_MERGED)
_MERGED.mkdir(parents=True)
_shutil.copytree(REPO / "shared" / "dlhelper", _MERGED_PKG)
_ALIAS_SHADOWS = {
    "errors.py", "models.py", "extract.py", "ocr.py", "qr.py",
    "quark.py", "baidu.py", "baidu_parse.py", "baidu_transfer.py", "credential_store.py",
}
_win64_src_pkg = REPO / "win64" / "dlhelper"
for _src in _win64_src_pkg.rglob("*"):
    _rel = _src.relative_to(_win64_src_pkg)
    if _rel.parts[0] in _ALIAS_SHADOWS:
        continue
    _dst = _MERGED_PKG / _rel
    if _src.is_dir():
        _dst.mkdir(parents=True, exist_ok=True)
    else:
        _dst.parent.mkdir(parents=True, exist_ok=True)
        _shutil.copy2(_src, _dst)
pathex = [str(_MERGED)]
if str(_MERGED) not in sys.path:
    sys.path.insert(0, str(_MERGED))

# ---- 隐藏导入 ----
hiddenimports = [
    "dlhelper",
    "dlhelper.cli",
    "dlhelper.app.flow",
    "dlhelper.client_factory",
    "dlhelper.credential_store",
    "dlhelper.cli.commands_ops",
    "dlhelper.quark",
    "dlhelper.baidu",
    "dlhelper.baidu_parse",
    "dlhelper.baidu_transfer",
    "dlhelper.adapters.download.ghd",
    "dlhelper.adapters.download.downloader",
    "dlhelper.ui.picker",
    "dlhelper.cli.cli_picker",
    "dlhelper.extract",
    "dlhelper.infra.config",
    "dlhelper.ui.tray",
    "dlhelper.ocr",
    "dlhelper.qr",
    "dlhelper.infra.task_runner",
    "dlhelper.ui.theme",
    "dlhelper.ui.file_row",
    "dlhelper.ui.main_window",
    "dlhelper.ui.login_panel",
    "dlhelper.infra.single_instance",
    "dlhelper.infra.console_bridge",
    "dlhelper.ui.app_icon",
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
    "Crypto.Random",
    "dlhelper.ui",
    "dlhelper.ui.choose",
]
hiddenimports += ["zxingcpp", "tesserocr", "qrcode"]

# ---- 数据文件（图标、OCR 模型）----
datas = []
if (ROOT / "assets" / "icon.ico").is_file():
    datas.append((str(ROOT / "assets" / "icon.ico"), "assets"))
    datas.append((str(ROOT / "assets" / "icon.png"), "assets"))
_tessdata = ROOT / "assets" / "tessdata"
if _tessdata.is_dir():
    for _f in _tessdata.glob("*.traineddata"):
        datas.append((str(_f), "assets/tessdata"))

# ---- 排除：体积大户里没用的部分 ----
excludes = [
    "tkinter",
    "matplotlib",
    "pandas",
    "scipy",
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
    # 本项目只用 AES（core/signing.py）；其余算法子包不打包（Crypto.Random 被 AES 内部引用，保留）。
    "Crypto.PublicKey",
    "Crypto.Hash",
    "Crypto.Protocol",
    "Crypto.Signature",
    "Crypto.IO",
    "Crypto.SelfTest",
    "Crypto.Math",
    "Crypto.Util._raw_api",
    "cv2.videoio_registry",
]

# 只保留真正需要的二进制关键字（GUI 与 CLI 共用）。
_DROP_BINARY_KEYWORDS = (
    "opencv_videoio_ffmpeg",
    "cv2",
    "onnxruntime",
    "opengl32sw",
    "vulkan-1",
    "d3dcompiler",
    # Qt：excludes 对 DLL 无效，必须按文件名剔除。
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6virtualkeyboard",
    # 未使用的 Qt 插件
    "plugins/imageformats/qtiff",
    "plugins/imageformats/qsvg",
    "plugins/imageformats/qgif",
    "plugins/imageformats/qicns",
    "plugins/imageformats/qpdf",
    "plugins/imageformats/qsvg",
    "plugins/imageformats/qtga",
    "plugins/imageformats/qwbmp",
    "plugins/iconengines/qsvgicon",
    "plugins/tls/",
    "plugins/networkinformation/",
    "plugins/generic/",
    "plugins/platforminputcontexts/",
    "plugins/platforms/qoffscreen",
    "plugins/platforms/qminimal",
    # Pillow：OCR/二维码只解码 PNG/JPEG/WebP/BMP；AVIF 解码器单个 7.9MB。
    "pil/_avif",
    "pil/_imagingtk",
    "pil/_imagingcms",
    "pil/_imagingft",
    # QtOpenGL 保留：Qt6Gui 的软件渲染路径可能用到，删了可能黑屏。
)


def _prune(analysis, drop_keywords, *, keep_qt_platform=False) -> None:
    """剔除用不到的二进制、翻译与 Qt 插件。"""
    keywords = tuple(k.lower() for k in drop_keywords)
    analysis.binaries = [
        entry for entry in analysis.binaries
        if not any(key in (entry[0] or "").replace("\\", "/").lower() for key in keywords)
    ]
    # Crypto 只用 AES/ECB + Padding：只留这套算法需要的扩展（搜过实测可跑通签名）。
    keep_crypto = (
        "cipher/_raw_aes.", "cipher/_raw_aesni.", "cipher/_raw_ecb.", "cipher/_raw_cbc.",
        "util/_cpuid_c.", "util/_strxor.", "util/_base64.",
    )
    analysis.binaries = [
        e for e in analysis.binaries
        if "crypto/" not in (e[0] or "").replace(chr(92), "/").lower()
        or any(k in (e[0] or "").replace(chr(92), "/").lower() for k in keep_crypto)
    ]
    kept_datas = []
    for entry in analysis.datas:
        name = (entry[0] or "").replace("\\", "/").lower()
        if "pyside6/translations/" in name:
            base = name.rsplit("/", 1)[-1]
            if not base.startswith("qtbase_zh"):
                continue
        kept_datas.append(entry)
    analysis.datas = kept_datas


def _prune_cli(analysis) -> None:
    """CLI 版不带 Qt/PIL/tesserocr/zxing/OCR 资源（doc/readme 约定：图形识别请用托盘版）。"""
    drop = (
        "pyside6", "shiboken6", "pil/", "pil\\", "tesserocr", "tesseract", "icudt", "icuuc",
        "leptonica", "zxingcpp", "zxing_cpp", "qt6", "qt5", "assets/tessdata", "qrcode", "pydoc_data",
    )
    def _drop(name: str) -> bool:
        low = (name or "").replace("\\", "/").lower()
        return any(k in low for k in drop)
    analysis.binaries = [e for e in analysis.binaries if not _drop(e[0] or "") and not _drop(e[2] or "")]
    analysis.datas = [e for e in analysis.datas if not _drop(e[0] or "") and not _drop(e[2] or "")]


common = dict(
    pathex=pathex,
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=2,
)

# ---- 入口 1：命令行（main.py → dl-helper.cli:main）----
a_cli = Analysis([str(ROOT / "main.py")], **common)
_prune(a_cli, _DROP_BINARY_KEYWORDS)
_prune_cli(a_cli)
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
coll_cli = COLLECT(exe_cli, a_cli.binaries, a_cli.datas, strip=False, upx=False, upx_exclude=[], name="dl-helper")

# ---- 入口 2：托盘（tray_main.py → DownloadHelper.exe）----
a_tray = Analysis([str(ROOT / "tray_main.py")], **common)
_prune(a_tray, _DROP_BINARY_KEYWORDS, keep_qt_platform=True)
pyz_tray = PYZ(a_tray.pure, a_tray.zipped_data)
# console=True（PE Subsystem=3）：cmd/PowerShell 会等待；托盘模式入口先 ShowWindow(HIDE)+FreeConsole 脱离。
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
coll_tray = COLLECT(exe_tray, a_tray.binaries, a_tray.datas, strip=False, upx=False, upx_exclude=[], name="DownloadHelper")
