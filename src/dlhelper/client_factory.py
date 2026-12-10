"""按分享链接选解析器（夸克 / 百度）。

单独成一个模块，避免 cli 与 flow 互相依赖：
两者都要 make_client，放在任一方的模块级都会形成循环导入。

QuarkClient 在这里模块级导入（quark 不反向依赖本模块，不会成环），
这样测试可以 monkeypatch "dlhelper.client_factory.QuarkClient"。
"""

from __future__ import annotations

from .quark import QuarkClient


def make_client(share, password: str = "", **kwargs: object):
    """按链接选解析器：百度走原生协议，其余仍走夸克。

    百度不强制登录：客户端会先取一份匿名 Cookie，短时间连续请求
    若被限流成加密串，会自动间隔重试。BDUSS 只是可选增强。
    """
    from .extract import netdisk_of

    target = getattr(share, "url", None) or str(share or "")
    if netdisk_of(share) == "baidu":
        from .baidu import BaiduClient

        # 显式 password 优先，其次才是 ShareRef 自带的提取码
        return BaiduClient(share, password or "", **kwargs)  # type: ignore[arg-type]

    return QuarkClient(target, password or getattr(share, "password", ""))
