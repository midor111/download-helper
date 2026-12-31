"""安卓端 Python 入口：把 shared/dlhelper 的解析能力暴露给 Kotlin。

只做组装：注册内置网盘 → 调解析层 → JSON。cli/tray 那套参数解析与子进程在安卓上没有意义，不复用。
返回值统一 JSON 字符串：跨 Chaquopy 传结构体有中文与类型坑，JSON 稳且 Kotlin 侧用 org.json 即可。
重依赖（adapters/app/extract）全部延迟到真正解析时导入；ping 只报版本与支持的网盘列表。
"""

from __future__ import annotations

import json
import sys

_REGISTERED = False


def _ensure_registered() -> None:
    """幂等注册内置网盘（Kotlin 每次调用可能在独立线程）。"""
    global _REGISTERED
    if _REGISTERED:
        return
    from dlhelper.adapters.netdisk import register_builtin_providers
    from dlhelper.ports.provider import set_bootstrap

    set_bootstrap(register_builtin_providers)
    register_builtin_providers()
    _REGISTERED = True


def _ok(**payload) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str, detail: str = "") -> str:
    return json.dumps({"ok": False, "error": message, "detail": detail[-1500:]}, ensure_ascii=False)


def _known_names() -> list[str]:
    # 注册表尚未加载时直接读静态规格，ping 不额外导入 ports/adapters；
    # 注册表已经有人用过（例如桌面测试同时加载了两端）则以实际注册结果为准。
    if "dlhelper.ports.provider" in sys.modules:
        names = _registered_names()
        if names:
            return names
    from dlhelper.core.netdisks import NETDISKS

    return [spec.name for spec in NETDISKS]


def ping() -> str:
    """确认 Python 真的启动（真的执行了代码）；不触发网盘注册与网络依赖导入。"""
    import sys

    return _ok(python=sys.version.split()[0], netdisks=_known_names())


def _registered_names() -> list[str]:
    from dlhelper.ports.provider import registry

    return registry.names


def _label_of(netdisk: str) -> str:
    from dlhelper.core.netdisks import BY_NAME

    spec = BY_NAME.get(netdisk)
    return spec.label if spec else netdisk


def extract(text: str) -> str:
    """从任意文本里抠分享链接（与桌面版同一个 extract_from_text）。"""
    _ensure_registered()
    try:
        from dlhelper.extract import extract_from_text

        result = extract_from_text(text or "")
        return _ok(
            shares=[
                {
                    "netdisk": s.netdisk,
                    "netdisk_label": _label_of(s.netdisk),
                    "key": s.key,
                    "password": s.password,
                    "url": s.url,
                }
                for s in result.items
            ],
            reason=result.reason,
        )
    except Exception as exc:  # noqa: BLE001 - 跨语言边界必须兜住
        import traceback

        return _err(f"识别链接失败：{exc}", traceback.format_exc())


def parse(url: str, password: str = "") -> str:
    """解析一个分享，列出文件。"""
    _ensure_registered()
    try:
        from dlhelper.app.parse import make_provider

        with make_provider(url, password) as provider:
            tree = provider.list_files()
            netdisk_now = getattr(provider, "name", "")
            return _ok(
                netdisk=netdisk_now,
                limit=limits_of(netdisk_now),
                title=tree.info.title or "",
                share_url=tree.info.share_url or url,
                file_num=tree.info.file_num or len(tree.files),
                files=[
                    {
                        "fid": f.fid,
                        "name": f.name,
                        "size": f.size,
                        "size_text": f.size_text,
                        "path": "/".join(f.path),
                    }
                    for f in tree.files
                ],
            )
    except Exception as exc:  # noqa: BLE001
        import traceback

        return _err(_readable(exc), traceback.format_exc())


# 手机端已知能力缺口：未登录百度时大文件（约 50MB+）不签发直链，只能提前说明。
_MOBILE_LIMITS = {
    "baidu": "百度大文件（约 50MB 以上）需要登录后转存才能取链。请到「设置 → 百度账号」登录（填 BDUSS 与 STOKEN）；未登录时这类文件会失败。",
}


def _readable(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _baidu_env_ready() -> bool:
    """进程里是否已注入完整的百度登录态（BDUSS + STOKEN）。"""
    import os

    return bool(os.environ.get(_BAIDU_ENV_BDUSS)) and bool(os.environ.get(_BAIDU_ENV_STOKEN))


def limits_of(netdisk: str) -> str:
    """该网盘在手机端的已知限制；百度已登录时不再提示。"""
    if netdisk == "baidu" and _baidu_env_ready():
        return ""
    return _MOBILE_LIMITS.get(netdisk, "")


# 哪些网盘的直链不需要任何请求头（系统分享只传裸 URL 也能下）；百度必须走桥接带 UA/Cookie。
_HEADER_FREE = {"quark", "uc", "lanzou", "ilanzou", "feijipan"}


def _link_report(netdisk: str) -> tuple[bool, str]:
    """(系统分享通道能否直接下载, 说明)。回答的是系统分享，不是桥接。"""
    if netdisk in _HEADER_FREE:
        return True, ""
    if netdisk == "baidu":
        return False, (
            "百度直链必须同时带 UA 与 Cookie 才能下载。"
            "走「系统分享」传不了请求头，这条会 403；"
            "在「GD 设置」里填好配对令牌走桥接，就能把头一起交给 GD。"
        )
    return False, f"未知网盘 {netdisk}：无法确认它是否需要额外请求头，建议走桥接。"


def direct_links(url: str, password: str, fids_json: str) -> str:
    """按 fid 取直链，并逐条标注能不能直接交给 Ghost Downloader。"""
    _ensure_registered()
    try:
        wanted = {str(x) for x in json.loads(fids_json or "[]")}
    except (ValueError, TypeError):
        return _err("文件选择参数不是合法的 JSON 数组")

    try:
        from dlhelper.app.parse import make_provider

        with make_provider(url, password) as provider:
            netdisk = getattr(provider, "name", "")
            share_ok, note = _link_report(netdisk)
            tree = provider.list_files()
            picked = [f for f in tree.files if f.fid in wanted]
            if not picked:
                return _err("没有选中任何文件")

            links = []
            failed = []
            for f in picked:
                try:
                    link = provider.get_direct_link(f)
                    links.append(
                        {
                            "fid": f.fid,
                            "name": f.name,
                            "size": f.size,
                            "url": link.url,
                            "via": getattr(link, "via", ""),
                            "expires_in": int(getattr(link, "expires_in", 0) or 0),
                            "extra_headers": provider.download_headers(link),
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - 单个文件失败不该整批失败
                    failed.append({"fid": f.fid, "name": f.name, "error": _readable(exc)})

            return _ok(netdisk=netdisk, share_ok=share_ok, note=note, links=links, failed=failed)
    except Exception as exc:  # noqa: BLE001
        import traceback

        return _err(_readable(exc), traceback.format_exc())


# ---- 手机端登录态：Kotlin 用 Keystore 加密保存，启动时调 apply_baidu_login 注入进程环境变量；
# 解析层（baidu.py）照旧读 DLHELPER_BAIDU_BDUSS / DLHELPER_BAIDU_STOKEN，一行不改。 ----
_BAIDU_ENV_BDUSS = "DLHELPER_BAIDU_BDUSS"
_BAIDU_ENV_STOKEN = "DLHELPER_BAIDU_STOKEN"


def apply_baidu_login(bduss: str, stoken: str) -> str:
    """把百度登录态注入当前进程环境（供 baidu.py 读取）；空值则清除。"""
    import os

    if bduss:
        os.environ[_BAIDU_ENV_BDUSS] = bduss
    else:
        os.environ.pop(_BAIDU_ENV_BDUSS, None)
    if stoken:
        os.environ[_BAIDU_ENV_STOKEN] = stoken
    else:
        os.environ.pop(_BAIDU_ENV_STOKEN, None)
    return json.dumps({"ok": True, "logged_in": bool(bduss and stoken)}, ensure_ascii=False)


def baidu_login_status() -> str:
    """当前进程里是否已注入完整百度登录态（只回答有无，不回传凭据）。"""
    import os

    return json.dumps(
        {
            "ok": True,
            "logged_in": bool(os.environ.get(_BAIDU_ENV_BDUSS)) and bool(os.environ.get(_BAIDU_ENV_STOKEN)),
        },
        ensure_ascii=False,
    )


def normalize_baidu_login(bduss: str, stoken: str = "") -> str:
    """把用户粘贴的两栏（单值 / 整段 Cookie）整理成规范的 (BDUSS, STOKEN)，复用桌面端规则。"""
    from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value

    b_raw = (bduss or "").strip()
    s_raw = (stoken or "").strip()
    import re as _re

    def _find(raw: str, name: str) -> str:
        m = _re.search(r"(?:^|[;\s])" + name + r"=([^;\s]+)", raw)
        return m.group(1).strip() if m else ""

    b = _find(b_raw, "BDUSS") or _find(s_raw, "BDUSS") or _normalize_bduss(b_raw)
    s = _find(s_raw, "STOKEN") or _find(b_raw, "STOKEN") or _normalize_cookie_value(s_raw, "STOKEN")
    missing = [n for n, v in (("BDUSS", b), ("STOKEN", s)) if not v]
    return json.dumps(
        {
            "ok": not missing,
            "bduss": b,
            "stoken": s,
            "missing": missing,
            "error": ("" if not missing else "BDUSS 和 STOKEN 都要填，缺一个登录态就不完整（缺 " + "、".join(missing) + "）"),
        },
        ensure_ascii=False,
    )


def verify_baidu_login(bduss: str, stoken: str) -> str:
    """验证 BDUSS+STOKEN（复用桌面端 credential_store.verify_baidu_login）；失败不改变已生效登录态。"""
    _ensure_registered()
    norm = json.loads(normalize_baidu_login(bduss, stoken))
    bduss = norm.get("bduss", "")
    stoken = norm.get("stoken", "")
    if not norm.get("ok"):
        return _err(norm.get("error") or "BDUSS 和 STOKEN 都要填，缺一个登录态就不完整")
    import os

    from dlhelper.credential_store import verify_baidu_login as _verify

    saved = {k: os.environ.get(k) for k in (_BAIDU_ENV_BDUSS, _BAIDU_ENV_STOKEN)}
    os.environ[_BAIDU_ENV_BDUSS] = bduss
    os.environ[_BAIDU_ENV_STOKEN] = stoken
    try:
        verified, detail = _verify(bduss, stoken)
    except Exception as exc:  # noqa: BLE001 - 跨语言边界必须兜住
        verified, detail = False, f"验证失败：{exc}"
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if not verified:
        return _err(detail or "登录态不完整")
    return _ok(detail=detail, bduss=bduss, stoken=stoken)


def clear_baidu_login() -> str:
    """清除进程内注入的百度登录态。"""
    return apply_baidu_login("", "")
