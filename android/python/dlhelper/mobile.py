"""安卓端的 Python 入口：把解析能力暴露给 Kotlin。

为什么单独一个模块而不是复用 `cli.py`：
    `cli.py` 是命令行入口，会带参数解析、控制台输出、子进程调用（ghd.exe），
    这些在安卓上要么不存在、要么没有意义。安卓端需要的只有两件事：
    「这段文字里有没有分享链接」「这个分享里有哪些文件、直链是什么」。

复用边界（任务卡 C1）：
    解析逻辑（quark/baidu/uc/lanzou/panshare）与编排（app/parse.py）一行不改，
    这里只做组装：注册内置网盘 → 调 parse_share → 转成 JSON。
    桌面端起同样作用的是 `cli.main()` / `tray_main.main()`。

为什么返回值是 JSON 字符串：
    Chaquopy 跨到 Kotlin 的是 java 对象，直接传结构体既丢中文又有类型坑。
    JSON 保得住中文与字段类型，Kotlin 侧用 org.json 解析即可。

两个通道，别混：
    - 桥接（GhostBridge.kt → GD 的 WebSocket）：create_task 报文里有 headers，
      需要 UA/Cookie 的直链（百度）也能下。
    - 系统分享（ACTION_SEND）：只能传裸 URL，带不了头。
    所以 `share_ok` 回答的是「**系统分享**能不能用」，不是「桥接能不能用」。
    这两个结论混在一起过一次（见 docs/android-selfcheck.md 第 3 条），
    结果是界面告诉用户百度下不动，而实际上配好令牌是能下的。
"""

from __future__ import annotations

import json
import traceback

from dlhelper.adapters.netdisk import register_builtin_providers
from dlhelper.app.parse import make_provider
from dlhelper.extract import extract_from_text
from dlhelper.ports.provider import set_bootstrap

_REGISTERED = False


def _ensure_registered() -> None:
    """注册内置网盘。组装根负责这一步（与 cli / tray_main 同一套约定）。

    写成幂等的：Kotlin 每次调用都是独立线程，不能指望只被调一次。
    """
    global _REGISTERED
    if _REGISTERED:
        return
    set_bootstrap(register_builtin_providers)
    register_builtin_providers()
    _REGISTERED = True


def _ok(**payload) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str, detail: str = "") -> str:
    return json.dumps(
        {"ok": False, "error": message, "detail": detail[-1500:]},
        ensure_ascii=False,
    )


def ping() -> str:
    """确认 Python 真的起来了：真的执行了代码，而不是「模块在」。"""
    import sys

    _ensure_registered()
    return _ok(
        python=sys.version.split()[0],
        netdisks=_registered_names(),
    )


def _registered_names() -> list[str]:
    from dlhelper.ports.provider import registry

    return registry.names


def extract(text: str) -> str:
    """从任意文本里抠分享链接。与桌面版同一个 `extract_from_text`。"""
    _ensure_registered()
    try:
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
        return _err(f"识别链接失败：{exc}", traceback.format_exc())


def _label_of(netdisk: str) -> str:
    from dlhelper.core.netdisks import BY_NAME

    spec = BY_NAME.get(netdisk)
    return spec.label if spec else netdisk


def parse(url: str, password: str = "") -> str:
    """解析一个分享，列出文件。"""
    _ensure_registered()
    try:
        with make_provider(url, password) as provider:
            tree = provider.list_files()
            netdisk_now = getattr(provider, "name", "")
            return _ok(
                netdisk=netdisk_now,
                # 手机端的能力缺口，让界面提前说清楚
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
        return _err(_readable(exc), traceback.format_exc())


#: 手机端的已知能力缺口。界面上要主动说出来，而不是等用户点完才发现。
#:
#: 百度大文件（约 50MB+）不签发直链，唯一出路是转存到自己的网盘——那需要
#: BDUSS+STOKEN 登录，而手机界面目前没有登录入口（见 docs/android-status.md）。
#: 这不是 bug，是尚未实现；但必须提前告知，否则用户会以为「点一下就能下」。
_MOBILE_LIMITS = {
    "baidu": "百度大文件（约 50MB 以上）需要登录后转存才能取链。请到「设置 → 百度账号」登录（填 BDUSS 与 STOKEN）；未登录时这类文件会失败。",
}


def _readable(exc: BaseException) -> str:
    """把异常转成用户能看懂的一句话。

    解析层的异常文案本来就是给用户看的（「分享已失效」「需要提取码」），
    直接透传；真没文案时退回类名，绝不能给空字符串。
    """
    text = str(exc).strip()
    return text or exc.__class__.__name__


def limits_of(netdisk: str) -> str:
    """这个网盘在手机端的已知限制；没有限制返回空串。

    百度大文件：未登录时说清「要先去设置登录」；已登录（进程里已注入完整
    BDUSS+STOKEN）时不再显示这条限制，避免界面提示与真实状态不符。
    """
    if netdisk == "baidu" and _baidu_env_ready():
        return ""
    return _MOBILE_LIMITS.get(netdisk, "")


def _baidu_env_ready() -> bool:
    """进程里是否已注入完整的百度登录态（BDUSS + STOKEN）。"""
    import os

    return bool(os.environ.get(_BAIDU_ENV_BDUSS)) and bool(os.environ.get(_BAIDU_ENV_STOKEN))


#: 哪些网盘的直链**不需要任何请求头**。
#:
#: - 夸克 preview 签 `dl-c-*` 公开 CDN 地址，无需任何头
#: - UC / 蓝奏云 / 优享 / 小飞机盘 同样无需额外头
#: 这些网盘即使走系统分享（只传裸 URL）也能下。
_HEADER_FREE = {"quark", "uc", "lanzou", "ilanzou", "feijipan"}


def _link_report(netdisk: str) -> tuple[bool, str]:
    """返回 (能否在**系统分享**下直接下载, 说明)。

    注意这里回答的是「系统分享」这个兜底通道能不能用，不是桥接：
    桥接的 create_task 报文里有 headers 字段，需要头的网盘照样能下。
    两者是不同的通道，别把结论混在一起——曾经就混过一次，
    结果界面上写着「百度导出链接会 403」，而实际上桥接是能下的。
    """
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

            return _ok(
                netdisk=netdisk,
                # 这套头是否能被系统分享携带（false 时界面要引导用户走桥接）
                share_ok=share_ok,
                note=note,
                links=links,
                failed=failed,
            )
    except Exception as exc:  # noqa: BLE001
        return _err(_readable(exc), traceback.format_exc())


# ———————————————————— 手机端登录态（2026-12-14） ————————————————————
#
# 桌面端把 BDUSS/STOKEN 写进用户环境变量，解析层（baidu.py）从
# DLHELPER_BAIDU_BDUSS / DLHELPER_BAIDU_STOKEN 读。安卓没有 setx，
# 由 Kotlin 侧用 Keystore 加密保存，再在启动时调 apply_baidu_login()
# 注入当前进程环境变量——解析层一行不改，依旧走同一个 BaiduClient。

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
    return json.dumps(
        {"ok": True, "logged_in": bool(bduss and stoken)}, ensure_ascii=False
    )


def baidu_login_status() -> str:
    """当前进程里是否已注入完整百度登录态（只回答有无，不回传凭据）。"""
    import os

    return json.dumps(
        {
            "ok": True,
            "logged_in": bool(os.environ.get(_BAIDU_ENV_BDUSS))
            and bool(os.environ.get(_BAIDU_ENV_STOKEN)),
        },
        ensure_ascii=False,
    )


def normalize_baidu_login(bduss: str, stoken: str = "") -> str:
    """把用户粘贴的两栏整理成规范的 (BDUSS, STOKEN)。

    界面文案承诺「整段 Cookie 也可以直接粘进来，会自动拆开」。用户可能：
    - 两个框分别贴值，或某一行贴成 "BDUSS=xxx" / "Bearer xxx"；
    - 只在 BDUSS 一个框里贴整段 Cookie（含 BDUSS=…; STOKEN=…; 其它项）；
    - 两个框都贴了整段 Cookie。
    直接用桌面端 _normalize_* 的同一规则提取（不重写一份），再组合。
    只回传 ok / bduss / stoken / missing，绝不回传日志。
    """
    from dlhelper.baidu import _normalize_bduss, _normalize_cookie_value

    b_raw = (bduss or "").strip()
    s_raw = (stoken or "").strip()
    # 两个框任意一个可能是整段 Cookie：先从原文里找，找不到再按单值规则取。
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
    """验证 BDUSS+STOKEN 是否是完整登录态。

    复用桌面端 credential_store.verify_baidu_login（同一判据：能取到 bdstoken），
    不在这里重写一份。先按 normalize_baidu_login 规范化（支持单框整段 Cookie）；
    验证期间临时注入环境，结束后恢复原值，这样"验证失败不改变已生效的登录态"。
    """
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
    # 回传规范化后的值，让 Kotlin 用同一份去加密保存与注入，避免两套解析口径。
    return _ok(detail=detail, bduss=bduss, stoken=stoken)


def clear_baidu_login() -> str:
    """清除进程内注入的百度登录态。"""
    return apply_baidu_login("", "")
