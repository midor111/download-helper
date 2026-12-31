"""回归：『从图片识别…』必须真的能用，而且必须给反馈。

真实事故（2026-12-10，用户实测）：
    用户在窗口里点「从图片识别…」，选了一张分享截图，选完**什么都没发生**。
    两个独立原因叠在一起：
      1. 那张图里是二维码。整条链路只有 OCR（认文字），二维码在 OCR 眼里
         就是一坨黑白方块，识别出来是乱码，于是「图里没有网盘链接」。
         实测同一张图：OCR 返回 '??????'，二维码解码 0.03 秒就得到
         https://pan.quark.cn/s/461684cceb53。
      2. 窗口点完按钮既不写状态，也在**主线程**同步跑 OCR（首次加载引擎 1~2 秒）。
         界面既没有变化，也卡住不动，看起来就是「点击无效」。

所以这里锁四件事：
    1. 二维码必须能解出链接（不依赖 OCR）
    2. 二维码解不出时仍然退回 OCR（文字截图不能退化）
    3. 全失败时必须给出可读原因，不能静默
    4. 窗口与托盘在点击瞬间就要写状态，识别在后台跑
"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile  # noqa: E402

os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_img_"))

from pathlib import Path  # noqa: E402

ASSET_DIR = Path(__file__).resolve().parent / "assets"
QR_IMAGE = ASSET_DIR / "qr_quark.png"

# 夹具里编码的内容（见 tools/make_qr_fixture.py）
QR_KEY = "abc12345"


def _png(path: Path, color: int = 255) -> str:
    """生成一张纯色 png。

    2026-12-11 从 cv2 换成 PIL：OCR 栈换成 zxing-cpp + tesserocr 后，
    cv2 已经不在依赖树里了（它原来是 86MB 的体积大头，只为一件事服务）。
    PIL 本来就是 tesserocr 的依赖，用它更自然。
    """
    from PIL import Image

    Image.new("RGB", (80, 80), (color, color, color)).save(path)
    return str(path)


class TestQrDecoding:
    def test_fixture_decodes_share_url(self):
        from dlhelper.qr import decode_qr_texts

        texts = decode_qr_texts(QR_IMAGE)
        assert texts, "二维码测试图解不出任何内容，解码链路没有接通"
        assert f"pan.quark.cn/s/{QR_KEY}" in texts[0]

    def test_missing_file_returns_empty(self):
        from dlhelper.qr import decode_qr_texts

        assert decode_qr_texts(ASSET_DIR / "nope.png") == []

    def test_blank_image_returns_empty(self, tmp_path):
        from dlhelper.qr import decode_qr_texts

        assert decode_qr_texts(_png(tmp_path / "blank.png")) == []


class TestImageExtractUsesQr:
    def test_qr_screenshot_yields_share_ref(self):
        """事故现场的形态：图里只有二维码，没有文字。"""
        from dlhelper.extract import extract_from_image

        result = extract_from_image(str(QR_IMAGE))
        assert result.ok, f"二维码截图没解析出链接：{result.reason}"
        assert result.items[0].key == QR_KEY

    def test_ocr_still_works_when_no_qr(self, monkeypatch, tmp_path):
        """文字截图不能因为加了二维码而退化。"""
        from dlhelper import ocr
        from dlhelper.extract import extract_from_image

        monkeypatch.setattr(
            ocr,
            "ocr_image_text",
            lambda path: "链接：https://pan.baidu.com/s/1abcdefg 提取码：k7m2",
        )
        result = extract_from_image(_png(tmp_path / "text.png"))
        assert result.ok, f"OCR 兜底失效：{result.reason}"
        assert result.items[0].netdisk == "baidu"
        assert result.items[0].password == "k7m2"

    def test_qr_link_plus_ocr_password_are_merged(self, monkeypatch, tmp_path):
        """真实分享截图：二维码只放链接，提取码印在旁边文字上。

        真实事故（2026-12-10）：二维码解出链接后代码立刻 return，
        OCR 明明已经读到「pwd:rh5v」，提取码却被丢掉，
        用户拿到的是「有链接但没提取码」，还得手输。
        """
        from dlhelper import ocr, qr
        from dlhelper.extract import extract_from_image

        monkeypatch.setattr(
            qr,
            "decode_qr_texts",
            lambda path: ["https://pan.baidu.com/s/1wefrFWVGb7XtGiEtlAP2vg"],
        )
        monkeypatch.setattr(ocr, "ocr_image_text", lambda path: "BaiduNetdiskShare\npwd:rh5v")
        result = extract_from_image(_png(tmp_path / "share.png"))

        assert result.ok, f"没解析出链接：{result.reason}"
        assert result.items[0].key == "1wefrFWVGb7XtGiEtlAP2vg"
        assert result.items[0].password == "rh5v", (
            f"提取码没从 OCR 合并过来，实际 {result.items[0].password!r}"
        )

    def test_loose_password_extraction(self):
        """OCR 只读到提取码、没有链接时，也要能抽出来。"""
        from dlhelper.extract import find_loose_password

        cases = {
            "pwd:rh5v": "rh5v",
            "pwd: rh5v": "rh5v",
            "提取码：ab12": "ab12",
            "密码 k7m2": "k7m2",
            "这里没有提取码": "",
        }
        for text, expected in cases.items():
            assert find_loose_password(text) == expected, f"{text!r} 抽出的是 {find_loose_password(text)!r}"

    def test_reason_mentions_qr_when_qr_has_no_link(self, monkeypatch, tmp_path):
        """二维码内容是别的网址时，要能说清是二维码里没有网盘链接。"""
        from dlhelper import ocr, qr
        from dlhelper.extract import extract_from_image

        monkeypatch.setattr(qr, "decode_qr_texts", lambda path: ["https://example.com/hello"])
        monkeypatch.setattr(ocr, "ocr_image_text", lambda path: "")
        result = extract_from_image(_png(tmp_path / "other.png"))
        assert not result.ok
        assert "二维码" in result.reason, f"原因里没说清二维码：{result.reason}"

    def test_reason_when_nothing_found(self, monkeypatch, tmp_path):
        """既没二维码也没文字，也必须给可读原因，不能静默。"""
        from dlhelper import ocr, qr
        from dlhelper.extract import extract_from_image

        monkeypatch.setattr(qr, "decode_qr_texts", lambda path: [])
        monkeypatch.setattr(ocr, "ocr_image_text", lambda path: "")
        result = extract_from_image(_png(tmp_path / "empty.png"))
        assert not result.ok
        assert result.reason.strip(), "失败却没有原因，用户只会看到「点了没反应」"


class TestTrayImagePathIsAsyncAndReports:
    @pytest.fixture(scope="module")
    def app(self):
        pytest.importorskip("PySide6")
        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    def test_status_written_before_work_finishes(self, app):
        """点击后立刻要有状态，不能等识别跑完。"""
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner

        tray.handle_image(str(QR_IMAGE))
        assert "识别图片" in tray.tray.toolTip() or "识别" in tray.tray.toolTip(), (
            "点击后没有立刻更新状态：用户看到的就是「没反应」"
        )
        runner.shutdown()

    def test_qr_image_dispatches_share(self, app):
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        got = []
        tray.share_detected.connect(lambda r: got.append(r))

        tray.handle_image(str(QR_IMAGE))
        assert _pump_until(app, lambda: bool(got)), "识别完没有分派分享"
        assert got[0].key == QR_KEY
        runner.shutdown()

    def test_failure_is_visible(self, app, tmp_path):
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        got = []
        tray.share_detected.connect(lambda r: got.append(r))

        tray.handle_image(_png(tmp_path / "none.png"))
        assert _pump_until(app, lambda: "失败" in tray.tray.toolTip()), (
            f"识别失败没有报到界面，提示停在：{tray.tray.toolTip()!r}"
        )
        assert got == []
        runner.shutdown()


class TestWindowImageButton:
    @pytest.fixture(scope="module")
    def app(self):
        pytest.importorskip("PySide6")
        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    def test_window_uses_non_modal_picker(self):
        """项目规则禁止模态对话框，getOpenFileName 是模态的。"""
        from dlhelper import main_window, picker

        window_src = Path(main_window.__file__).read_text(encoding="utf-8")
        assert "QFileDialog.getOpenFileName(" not in window_src, (
            "主窗口又用回了模态的静态取文件方法：选完图后界面会卡住"
        )
        picker_src = Path(picker.__file__).read_text(encoding="utf-8")
        assert "class ImagePicker" in picker_src
        assert "QFileDialog.getOpenFileName(" not in picker_src

    def test_picked_image_updates_status_immediately(self, app):
        from dlhelper.main_window import MainWindow
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        win = MainWindow(tray)
        tray.window = win

        win._on_image_picked(str(QR_IMAGE))
        assert "识别图片" in win.status_label.text(), (
            f"选完图状态区没有任何变化，用户只会觉得按钮坏了：{win.status_label.text()!r}"
        )
        runner.shutdown()

    def test_result_text_lands_in_status(self, app):
        from dlhelper.main_window import MainWindow
        from dlhelper.task_runner import TaskRunner
        from dlhelper.tray import TrayApp

        tray = TrayApp(auto_clipboard=False)
        runner = TaskRunner(max_workers=1)
        tray.runner = runner
        win = MainWindow(tray)
        tray.window = win
        got = []
        tray.share_detected.connect(lambda r: got.append(r))

        win._on_image_picked(str(QR_IMAGE))
        assert _pump_until(app, lambda: "已从图片识别到" in win.status_label.text()), (
            f"识别成功后状态没收敛：{win.status_label.text()!r}"
        )
        assert got and got[0].key == QR_KEY
        runner.shutdown()


def _pump_until(app, predicate, timeout=8.0, interval=0.02):
    """处理事件直到条件成立（跨线程信号要排队到主线程）。"""
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(interval)
    app.processEvents()
    return predicate()
