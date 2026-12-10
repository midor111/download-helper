"""运维类子命令：login（配登录态）与 doctor（自检）。

从 cli.py 拆出来，保持单文件在 20KB 以内（项目约定）。
这两个命令与「解析/下载」主流程无关，是排障与配置用的。
"""

from __future__ import annotations

import argparse
import sys


def cmd_login(args: argparse.Namespace) -> int:
    """把百度 BDUSS / STOKEN 写进用户环境变量。

    为什么要这个命令：让普通用户自己开「系统属性 → 环境变量」面板，
    或者手敲一长串 SetEnvironmentVariable，门槛太高。这里直接收值、写用户级变量，
    并当场验证登录态是否真的完整（能取到 bdstoken），避免配了个半残的。
    """
    import os

    bduss = (getattr(args, "bduss", "") or "").strip()
    stoken = (getattr(args, "stoken", "") or "").strip()

    if not bduss or not stoken:
        # sys.stdin 为 None（windowed exe / 某些 CI）时 input() 抛的是
        # RuntimeError("lost sys.stdin")，不是 EOFError。两种都要兜住，
        # 否则命令直接崩（实测踩过）。
        try:
            if not bduss:
                bduss = input("粘贴 BDUSS（浏览器 F12 → Application → Cookies → BDUSS）: ").strip()
            if not stoken:
                stoken = input("粘贴 STOKEN（同一处，STOKEN 那一行）: ").strip()
        except (EOFError, RuntimeError, OSError) as exc:
            print("需要交互输入但当前环境没有终端。", file=sys.stderr)
            print("请改用参数：", file=sys.stderr)
            print("  dl-helper login --bduss \"<BDUSS>\" --stoken \"<STOKEN>\"", file=sys.stderr)
            print(f"（{exc}）", file=sys.stderr)
            return 2

    if not bduss or not stoken:
        print("两个值都必须提供。取消操作。", file=sys.stderr)
        return 2

    # 允许直接粘整段 Cookie，交给客户端自己截取
    from .baidu import _normalize_bduss, _normalize_cookie_value

    bduss = _normalize_bduss(bduss)
    stoken = _normalize_cookie_value(stoken, "STOKEN")
    if not bduss or not stoken:
        print("粘贴的内容里没找到 BDUSS 或 STOKEN，请检查。", file=sys.stderr)
        return 2

    print("正在验证登录态…")
    from .credential_store import save_baidu_login, verify_baidu_login

    verified, message = verify_baidu_login(bduss, stoken)
    if verified:
        print(f"[OK]   {message}")
    else:
        print(f"[FAIL] {message}", file=sys.stderr)
        print("       常见原因：cookie 复制不全、已过期、或只复制了 BDUSS 没复制 STOKEN。", file=sys.stderr)
        print("       仍然写入也可以，但百度大文件可能用不了。", file=sys.stderr)
        # 非交互环境（脚本/CI）不应该卡在 input 上，实测会 EOFError 崩掉
        if sys.stdin is not None and sys.stdin.isatty():
            try:
                answer = input("  仍然写入？(y/N): ").strip().lower()
            except EOFError:
                answer = ""
            if answer != "y":
                print("已取消，没有写入任何东西。")
                return 1
        else:
            print("（非交互环境，跳过确认，直接写入）", file=sys.stderr)

    saved, save_message = save_baidu_login(bduss, stoken)
    if not saved:
        print(save_message, file=sys.stderr)
        return 1

    print()
    print("已写入用户环境变量（值不落盘、不进日志、不上传）。")
    print("新开的程序会自动读到；已经开着的托盘需要重启一次。")
    print("想取消：setx DLHELPER_BAIDU_BDUSS \"\"  与  setx DLHELPER_BAIDU_STOKEN \"\"")
    return 0


def cmd_doctor(_args: argparse.Namespace) -> int:
    """自检：确认打包产物里 OCR / 二维码 / 下载器 是否真的可用。

    为什么需要它：打包后的 exe 报「未安装 OCR 依赖」时，从报错根本看不出
    是模块缺失还是 DLL 缺失（实测两者都表现为 ImportError）。
    doctor 会把每一层的真实状态打出来，一眼定位。
    """
    import platform

    print(f"Python  : {platform.python_version()}")
    print(f"打包态  : {'是（frozen）' if getattr(sys, 'frozen', False) else '否（源码运行）'}")
    print("-" * 60)

    ok = True

    # 二维码：依赖 cv2
    try:
        from .qr import decode_qr_texts  # noqa: F401

        import cv2

        print(f"[OK]   二维码  cv2 {cv2.__version__}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] 二维码  {type(exc).__name__}: {exc}")

    # OCR：需要 rapidocr + onnxruntime 的 DLL
    try:
        from .ocr import _load_engine

        _load_engine()
        import onnxruntime

        print(f"[OK]   OCR     onnxruntime {onnxruntime.__version__}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] OCR     {type(exc).__name__}: {exc}")

    # 下载器
    try:
        from .ghd import find_ghd

        path = find_ghd()
        print(f"[OK]   下载器  {path}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] 下载器  {type(exc).__name__}: {exc}")

    print("-" * 60)
    print("全部可用" if ok else "有组件不可用，见上面的 [FAIL]")
    return 0 if ok else 1


