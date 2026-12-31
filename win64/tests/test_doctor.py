"""回归：doctor 自检必须能分辨「哪个组件坏了」。

真实事故（2026-12-10）：打包后的托盘报「未安装 OCR 依赖」，
但模块其实在包里——真正缺的是 C 扩展的 DLL。
「模块不在」和「DLL 不在」都表现为 ImportError，从报错完全看不出区别。

doctor 把每一层的真实状态打出来，一眼能定位。这条测试守它的输出形态。

2026-12-11 换栈后（rapidocr → tesserocr）：
- 「真的能用」的判据变成「当场生成一张二维码再解它」，不只是模块可导入
- 缺的语言包现在报 `找不到 tessdata 语言包`，不是 `No module named`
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
            raise RuntimeError("模拟：找不到 tessdata 语言包")

        monkeypatch.setattr(ocr, "_load_engine", boom)
        code, out = _run_doctor()
        assert "[FAIL] OCR" in out, f"OCR 坏了却没标出来：{out}"
        assert code != 0, "有失败但退出码是 0"


class TestQrSelfCheckIsReal:
    """二维码那一项必须**真的解码**，不能只看模块在不在。

    2026-12-11 的教训：原来查 `win64/tests/assets/qr_quark.png`，
    但打包后 `tests/` 不在包内，doctor 永远报「无夹具，未做实测解码」
    ——等于没验证，却看起来是 OK 的。
    现在改成当场生成一张码再解它，任何环境下都能跑。
    """

    def test_doctor_reports_decoded_content(self):
        _code, out = _run_doctor()
        assert "实测解出" in out or "[FAIL] 二维码" in out, (
            f"二维码那行既没说「实测解出」也没报 FAIL，"
            f"说明自检没真的解码：{out}"
        )

    def test_selfcheck_generates_its_own_qr(self):
        """不依赖 tests/assets，打包后也能跑。"""
        from dlhelper.commands_ops import _selfcheck_qr

        result = _selfcheck_qr()
        # 没装 qrcode 时返回空串（降级），装了就必须解得出
        try:
            import qrcode  # noqa: F401
        except ImportError:
            assert result == ""
        else:
            assert "pan.quark.cn/s/selfcheck" in result, (
                f"自检二维码解不出自己的内容：{result!r}"
            )
