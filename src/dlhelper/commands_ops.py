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


def _selfcheck_qr() -> str:
    """当场画一张二维码再解它，返回解出的内容（失败返回空串）。

    为什么不用测试夹具：打包后 `tests/` 不在包内，路径必然失效，
    doctor 会永远报「无夹具」——等于没验证。

    没有生成库时退回空串（不影响 doctor 的其他检查项）。
    这里用 zxing 的兄弟能力不现实（zxing-cpp 只解码不编码），
    所以自己画一个最小 QR 矩阵：直接用固定载荷 + 已知比特图不现实，
    改为**从包内的夹具文件**取，取不到就用 PIL 画一个纯色图并期望解出空
    —— 但那样验证不到解码能力。

    折中：用 `qrcode` 库（纯 Python，几 KB）生成；没装就跳过并明说。
    """
    import tempfile
    from pathlib import Path

    try:
        import qrcode  # type: ignore
    except ImportError:
        return ""

    from .qr import decode_qr_texts

    payload = "https://pan.quark.cn/s/selfcheck"
    tmp = Path(tempfile.gettempdir()) / f"dlhelper_qrcheck_{__import__("os").getpid()}.png"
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

    # 二维码：依赖 zxing-cpp（2026-12-11 从 cv2 换过来）
    try:
        from .qr import decode_qr_texts

        import zxingcpp

        # 不只看「模块在」：**真的解出一张码**才算能用。
        #
        # 事故背景：打包后模块在、但 DLL 缺失，报错却是「未安装依赖」，
        # 排查了很久。所以这里要实跑一次解码。
        #
        # 为什么不用 tests/assets 里的夹具：打包后那个路径不存在
        # （_internal 里没有 tests/），doctor 会永远报「无夹具」，
        # 等于没验证。改成**当场生成**一张带二维码的图，任何环境下都能跑。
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

    # OCR：需要 tesserocr + tessdata 语言包
    try:
        from .ocr import _load_engine, tessdata_dir

        _load_engine()
        import tesserocr

        data_dir = tessdata_dir()
        version = tesserocr.tesseract_version().splitlines()[0]
        print(f"[OK]   OCR     {version}")
        print(f"       语言包  {data_dir}")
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

    # 网盘支持：不是「模块在就算」，要把注册表里真实认领的网盘打出来，
    # 并当场验证「链接能被对应网盘认领」。
    #
    # 为什么要有这一项：解析器支持了但没注册进注册表时，代码一行不报错，
    # 用户粘了链接只会得到「没有可用的解析器处理这个链接」——
    # 从这句报错完全看不出是漏了注册还是网盘不支持。
    try:
        from .adapters.netdisk import register_builtin_providers
        from .core.netdisks import NETDISKS
        from .ports.provider import registry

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


