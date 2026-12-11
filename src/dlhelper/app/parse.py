"""解析分享：纯网络，可在后台线程安全调用。

刻意不碰任何 Qt 对象——这是它能在后台线程跑的前提。
"""

from __future__ import annotations

from ..core.errors import QuarkError
from ..core.models import FileTree


def make_provider(url: str, password: str = ""):
    """创建 Provider。抽成模块级函数，便于测试 monkeypatch。

    「注册内置网盘」这一步刻意不在这里做：`app` 层不该 import `adapters`
    （那是反向依赖）。注册由组装根负责——`cli.main()` 和 `tray_main.main()`
    在启动时调一次 `register_builtin_providers()`。

    这里的懒注册只是兜底：直接调 `parse_share` 的脚本/测试没走入口时，
    注册表是空的，此时补一次。
    """
    from ..ports.provider import ensure_bootstrap, registry

    ensure_bootstrap()
    return registry.create(url, password)


def parse_share(
    url: str,
    password: str = "",
    *,
    return_session: bool = False,
) -> FileTree | tuple[FileTree, str]:
    """解析一个分享链接，返回文件树。

    `return_session=True` 时额外返回本次会话的令牌。
    原因（实测 41020）：夸克的 `fid_token` 与 `stoken` 是同一次会话绑定的，
    拿一个会话解析、再用另一个会话取直链会回「转存文件token校验异常」。
    托盘分两阶段开会话，所以必须把令牌一起带到下载阶段。

    这里用 `registry` 而不是直接 `QuarkClient`：换网盘不用改这个函数。
    """
    provider = make_provider(url, password)
    try:
        provider.open()
        tree = provider.list_files()
        token = provider.session_token
    finally:
        provider.close()

    return (tree, token) if return_session else tree
