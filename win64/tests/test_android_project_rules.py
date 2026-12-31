"""安卓工程级的硬约束：清单与文件大小。

这两条都是「构建绿、点开才发现」的坑：

1) usesCleartextTraffic —— 桥接走 ws://（明文 WebSocket），Android 9+ 默认禁止。
   不开这一项，WebSocket 握手前就被系统掐断，界面上只会显示「连不上 GD」，
   而真正原因在系统层，用户和排查的人都看不到。

2) 单文件 20KB —— 仓库 pre-commit 钩子要求，但钩子只拦 git 提交，
   不拦「写文件」。所以需要一条测试，让超限在跑测试时就被发现。
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ANDROID = REPO / "android"
MANIFEST = ANDROID / "app" / "src" / "main" / "AndroidManifest.xml"

#: 与 .git/hooks/pre-commit 同一条规则。
MAX_BYTES = 20 * 1024


def _app_sources() -> list[Path]:
    root = ANDROID / "app" / "src" / "main"
    return [p for p in root.rglob("*") if p.is_file() and p.suffix in (".kt", ".xml", ".kts")]


def test_manifest_allows_cleartext_for_websocket_bridge():
    text = MANIFEST.read_text(encoding="utf-8")
    assert 'android:usesCleartextTraffic="true"' in text, (
        "桥接走 ws://（明文），Android 9+ 默认禁止明文流量；"
        "不开 usesCleartextTraffic 会在握手前就被系统掐断，"
        "表现为「连不上 Ghost Downloader」但看不出原因"
    )


def test_manifest_declares_py_application():
    text = MANIFEST.read_text(encoding="utf-8")
    assert "com.chaquo.python.android.PyApplication" in text, (
        "缺少 PyApplication，Python.getInstance() 会在运行时抛异常"
    )


def test_exported_activity_has_no_unnecessary_permissions():
    """只申请 INTERNET：本应用不写文件，下载交给 GD。"""
    text = MANIFEST.read_text(encoding="utf-8")
    assert "android.permission.INTERNET" in text
    for forbidden in (
        "WRITE_EXTERNAL_STORAGE",
        "READ_EXTERNAL_STORAGE",
        "MANAGE_EXTERNAL_STORAGE",
    ):
        assert forbidden not in text, f"本应用不该申请 {forbidden}（下载由 GD 负责）"


@pytest.mark.parametrize("path", _app_sources(), ids=lambda p: p.name)
def test_android_source_within_size_limit(path: Path):
    size = path.stat().st_size
    assert size <= MAX_BYTES, f"{path.name} 有 {size} 字节，超过 20KB；按职责拆分后再提交"