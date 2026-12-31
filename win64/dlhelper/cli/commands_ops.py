from __future__ import annotations
import argparse
import sys
def cmd_login(args: argparse.Namespace) -> int:
    import os
    bduss = (getattr(args, "bduss", "") or "").strip()
    stoken = (getattr(args, "stoken", "") or "").strip()
    if not bduss or not stoken:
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
    from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value
    bduss = _normalize_bduss(bduss)
    stoken = _normalize_cookie_value(stoken, "STOKEN")
    if not bduss or not stoken:
        print("粘贴的内容里没找到 BDUSS 或 STOKEN，请检查。", file=sys.stderr)
        return 2
    print("正在验证登录态…")
    from dlhelper.credential_store import save_baidu_login, verify_baidu_login
    verified, message = verify_baidu_login(bduss, stoken)
    if verified:
        print(f"[OK]   {message}")
    else:
        print(f"[FAIL] {message}", file=sys.stderr)
        print("       常见原因：cookie 复制不全、已过期、或只复制了 BDUSS 没复制 STOKEN。", file=sys.stderr)
        print("       仍然写入也可以，但百度大文件可能用不了。", file=sys.stderr)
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
def _selfcheck_qr() -> str:
    import tempfile
    from pathlib import Path
    try:
        import qrcode  # type: ignore
    except ImportError:
        return ""
    from dlhelper.qr import decode_qr_texts
    payload = "https://pan.quark.cn/s/selfcheck"
    tmp = Path(tempfile.gettempdir()) / f"dlhelper_qrcheck_{os_pid()}.png"
    try:
        qrcode.make(payload).save(tmp)
        texts = decode_qr_texts(tmp)
        return texts[0] if texts else ""
    except Exception:
        return ""
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
def os_pid() -> int:
    import os
    return os.getpid()
def cmd_doctor(_args: argparse.Namespace) -> int:
    import platform
    print(f"Python  : {platform.python_version()}")
    print(f"打包态  : {'是（frozen）' if getattr(sys, 'frozen', False) else '否（源码运行）'}")
    print("-" * 60)
    ok = True
    try:
        from dlhelper.qr import decode_qr_texts  # noqa: F401
        import zxingcpp
        probe = _selfcheck_qr()
        version = getattr(zxingcpp, "__version__", "") or "?"
        if probe:
            print(f"[OK]   二维码  zxing-cpp {version}（实测解出 {probe[:42]}）")
        else:
            ok = False
            print("[FAIL] 二维码  zxing-cpp 已导入，但解不出自测二维码")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] 二维码  {type(exc).__name__}: {exc}")
    try:
        from dlhelper.ocr import _load_engine, tessdata_dir
        _load_engine()
        import tesserocr
        data_dir = tessdata_dir()
        version = tesserocr.tesseract_version().splitlines()[0]
        print(f"[OK]   OCR     {version}")
        print(f"       语言包  {data_dir}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] OCR     {type(exc).__name__}: {exc}")
    try:
        from dlhelper.adapters.download.ghd import find_ghd
        path = find_ghd()
        print(f"[OK]   下载器  {path}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] 下载器  {type(exc).__name__}: {exc}")
    try:
        from dlhelper.adapters.netdisk import register_builtin_providers
        from dlhelper.core.netdisks import NETDISKS
        from dlhelper.ports.provider import registry
        register_builtin_providers()
        probed: list[str] = []
        for spec in NETDISKS:
            sample = spec.url_template.format(key="selfcheck")
            factory = registry.find(sample)
            name = getattr(factory, "name", None)
            probed.append(f"{spec.label}={name or '缺失'}")
            if name != spec.name:
                ok = False
        print(f"[{'OK' if ok else 'FAIL'}]   网盘    {len(registry.names)} 个：{' '.join(probed)}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"[FAIL] 网盘    {type(exc).__name__}: {exc}")
    print("-" * 60)
    print("全部可用" if ok else "有组件不可用，见上面的 [FAIL]")
    return 0 if ok else 1
