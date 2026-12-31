"""安卓 APK 的 Python 源码必须真的在包里。

为什么要有这条（真实踩过）：
    `chaquopy.sourceSets.getByName("main").setSrcDirs(listOf("../src"))` 看起来天经地义，
    但 Chaquopy 把相对路径解析成「相对 app 模块目录」（android/app），
    于是 ../src 指到 android/src —— 不存在的目录。

    后果极其隐蔽：
      - Gradle 输出 BUILD SUCCESSFUL；
      - APK 正常产出、能安装、能打开；
      - 只有用户点「解析」时才会报 import 不到 dlhelper。
    也就是说，这是「构建绿、装上也绿、一点就废」的那一类坑。

所以这里不检查「构建是否成功」，而是检查「源码是否被打进 app.imy」。
"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GRADLE = REPO / "android" / "app" / "build.gradle.kts"
#: 交付用的 APK，以及构建目录里的原始产物。
#:
#: 只认构建目录会误报「没构建过」——那个目录会被 clean 清掉，而交付物
#: 还在 dist-android/ 里躺着。所以两个位置都看，谁在就查谁。
APK_CANDIDATES = (
    REPO / "dist-android" / "DLHelper-0.8.0-arm64.apk",
    REPO / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk",
)


def _apk() -> Path:
    for candidate in APK_CANDIDATES:
        if candidate.exists():
            return candidate
    pytest.skip("还没有可检查的 APK（先跑 android/build_apk.ps1）")

#: 安卓端必须能 import 到的模块（没有这些，界面点「解析」必然失败）。
REQUIRED_MODULES = (
    "dlhelper/mobile.pyc",
    "dlhelper/extract.pyc",
    "dlhelper/quark.pyc",
    "dlhelper/baidu.pyc",
    # UC / 蓝奏云的实现住在 adapters/netdisk 里（不是顶层 uc.py）
    "dlhelper/adapters/netdisk/uc.pyc",
    "dlhelper/adapters/netdisk/lanzou.pyc",
    "dlhelper/adapters/netdisk/panshare.pyc",
)


def test_manifest_declares_py_application():
    """Chaquopy 的运行时入口。

    漏了这条不会让构建失败，APK 也照装照开——但 Python.getInstance()
    会在运行时抛「Python is not started」，也就是「界面能出来，一点就废」。
    所以拿清单文本当断言对象，而不是等真机才发现。
    """
    manifest = REPO / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    text = manifest.read_text(encoding="utf-8")
    assert "com.chaquo.python.android.PyApplication" in text, (
        "AndroidManifest 必须声明 android:name=\"com.chaquo.python.android.PyApplication\"，"
        "否则 Python 运行时不会初始化"
    )


def test_gradle_does_not_use_relative_python_srcdir():
    """相对路径这条必须被挡住：它只在「正好有一个 android/src」时才碰巧能用。"""
    text = GRADLE.read_text(encoding="utf-8")
    assert "setSrcDirs" in text, "chaquopy.sourceSets 里必须显式设置 Python 源码目录"
    assert '"../src"' not in text, (
        "Python 源码目录不能用相对路径 ../src：Chaquopy 相对 app 模块解析，",
        "会指到不存在的 android/src，导致 app.imy 是空 zip 却构建成功"
    )


def test_apk_contains_python_sources():
    apk_path = _apk()
    with zipfile.ZipFile(apk_path) as apk:
        raw = apk.read("assets/chaquopy/app.imy")
    # 空 zip 的固定结尾：PK\x05\x06 + 18 个零字节。只有 22 字节就说明一个文件都没收进去。
    assert len(raw) > 1024, "app.imy 太小，Python 源码没有被打包进去"
    tmp = apk_path.parent / "_app_imy_check.zip"
    tmp.write_bytes(raw)
    try:
        with zipfile.ZipFile(tmp) as imy:
            names = set(imy.namelist())
    finally:
        tmp.unlink(missing_ok=True)
    missing = [m for m in REQUIRED_MODULES if m not in names]
    assert not missing, f"APK 里缺少这些模块：{missing}"

def test_dist_apk_is_synced_with_build_output():
    """两处 APK 必须是同一份：README 指向 dist-android，曾经它停在旧包导致用户装到旧界面。"""
    dist = REPO / "dist-android" / "DLHelper-0.8.0-arm64.apk"
    built = REPO / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if not dist.exists() or not built.exists():
        pytest.skip("还没有同时可检查的两处 APK（先跑 android/build_apk.ps1）")
    assert hashlib.sha256(dist.read_bytes()).hexdigest() == hashlib.sha256(built.read_bytes()).hexdigest(), (
        "dist-android 的分发 APK 与 build 目录产物不一致：请重新跑 android/build_apk.ps1 同步"
    )


def test_shipped_apk_contains_new_feature_classes():
    """分发包里必须真有这次新增的类（不是旧包），并且构建脚本负责同步。"""
    apk = REPO / "dist-android" / "DLHelper-0.8.0-arm64.apk"
    if not apk.exists():
        pytest.skip("还没有分发包（先跑 android/build_apk.ps1）")
    with zipfile.ZipFile(apk) as z:
        dex = b"".join(z.read(n) for n in z.namelist() if n.endswith(".dex")).decode("latin1")
    for cls in ("PillButton", "BaiduLoginPage", "ScanPage", "QrDecoder", "SecurePrefs", "ClipWatcher", "ImageRecognition"):
        assert cls in dex, f"分发包里没有新类 {cls}：多半是旧包或构建没编进去"
    script = (REPO / "android" / "build_apk.ps1").read_text(encoding="utf-8")
    assert "Copy-Item" in script and "dist-android" in script, "构建脚本必须自动同步分发包"