"""兼容垫片：按链接选解析器。

真实的路由逻辑已搬到 `adapters/netdisk/registry.py`（注册表 + 正则认领）。
这里保留 `make_client` 是为了不打断现有调用方，行为与以前一致。

新代码请用：

    from dlhelper.adapters.netdisk import register_builtin_providers
    from dlhelper.ports.provider import registry

    register_builtin_providers()
    provider = registry.create(url, password)

注意：返回值仍是原来的 `QuarkClient` / `BaiduClient`（不是 Provider），
因为现有调用方用的是它们的完整接口（`list_files` / `direct_link` / `stoken`）。
"""

from __future__ import annotations


def make_client(share, password: str = "", **kwargs: object):
    """按链接选解析器：百度走原生协议，其余仍走夸克。

    行为与重构前完全一致（含 monkeypatch 兼容性：
    `dlhelper.client_factory.QuarkClient` 仍可被替换）。
    """
    from .extract import netdisk_of

    target = getattr(share, "url", None) or str(share or "")
    if netdisk_of(share) == "baidu":
        from .baidu import BaiduClient

        return BaiduClient(share, password or "", **kwargs)  # type: ignore[arg-type]

    return QuarkClient(target, password or getattr(share, "password", ""))


# 模块级导入保持原样：测试会 monkeypatch 这个名字
from .quark import QuarkClient  # noqa: E402
