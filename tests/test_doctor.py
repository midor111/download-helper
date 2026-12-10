"""回归：doctor 自检必须能分辨「哪个组件坏了」。

真实事故（2026-12-10）：打包后的托盘报
「图片识别失败：OCR 识别失败：未安装 OCR 依赖…（No module named 'rapidocr'）」，
但模块其实在包里——真正缺的是 onnxruntime/capi 下的两个 DLL（21.6MB + 22.4MB）。
两者都表现为 ImportError，从报错完全看不出区别。

doctor 把每一层的真实状态打出来，一眼能定位。这条测试守它的输出形态。
"""

from __future__ import annotations

import argparse
import io
import os
import tempfile
from contextlib import redirect_stdout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))


def _run_doctor() -> tuple[int, str]:
    from dlhelper.cli import cmd_doctor

    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cmd_doctor(argparse.Namespace())
    return code, buf.getvalue()


class TestDoctorOutput:
    def test_reports_each_component(self):
        _code, out = _run_doctor()
        for label in ("二维码", "OCR", "下载器"):
            assert label in out, f"doctor 没报告 {label}：{out}"

    def test_uses_ok_fail_markers(self):
        """必须用统一的 [OK]/[FAIL] 标记，否则不好扫。"""
        _code, out = _run_doctor()
        assert "[OK]" in out or "[FAIL]" in out, f"没有状态标记：{out}"
        # 有 [FAIL] 时不能同时说「全部可用」
        if "[FAIL]" in out:
            assert "全部可用" not in out, "有组件失败却报告全部可用"

    def test_reports_frozen_state(self):
        """要能看出是源码运行还是打包产物，排障时这点很关键。"""
        _code, out = _run_doctor()
        assert "打包态" in out, f"没报告是否打包：{out}"

    def test_exit_code_matches_result(self):
        """有失败就返回非 0，方便脚本判断。"""
        code, out = _run_doctor()
        if "[FAIL]" in out:
            assert code != 0, "有组件失败但退出码是 0"
        else:
            assert code == 0, "全部可用却返回非 0"

    def test_failure_does_not_crash(self, monkeypatch):
        """组件坏掉时 doctor 要报出来，不能自己崩。"""
        from dlhelper import ocr

        def boom():
            raise RuntimeError("模拟：No module named 'rapidocr'")

        monkeypatch.setattr(ocr, "_load_engine", boom)
        code, out = _run_doctor()
        assert "[FAIL] OCR" in out, f"OCR 坏了却没标出来：{out}"
        assert code != 0, "有失败但退出码是 0"
