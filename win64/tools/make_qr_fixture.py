"""生成二维码测试图 win64/tests/assets/qr_quark.png。

为什么需要这个脚本：
    win64/tests/test_image_recognition.py 要用一张**真二维码**做回归，
    但二维码不能手搓、也不该在测试里用 OpenCV 现场编码
    （实测 cv2.QRCodeEncoder_create 生成的码，cv2 自己的检测器都解不出来，
    是编码器的问题，不能拿来做夹具）。

    qrcode 只是生成夹具用的一次性工具，不进项目依赖：
        uv run --with qrcode --with pillow python tools/make_qr_fixture.py

产物是固定内容、固定尺寸的 png，提交进仓库，测试完全离线。
"""

from __future__ import annotations

from pathlib import Path

URL = "https://pan.quark.cn/s/abc12345"
SIZE = 256
OUT = Path(__file__).resolve().parents[1] / "win64/tests" / "assets" / "qr_quark.png"


def main() -> int:
    try:
        import qrcode
    except ImportError:
        print("缺 qrcode，请用：uv run --with qrcode --with pillow python tools/make_qr_fixture.py")
        return 1

    image = qrcode.make(URL).convert("L").resize((SIZE, SIZE))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUT)
    print(f"已生成 {OUT}（{OUT.stat().st_size} bytes，内容 {URL}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
