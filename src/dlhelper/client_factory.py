"""兼容垫片：按链接选解析器。

真实的路由逻辑在 `adapters/netdisk/registry.py`（注册表 + 正则认领）。
这里保留 `make_client` 只是为了不打断现有调用方（`cli.py` 的
`ls` / `link` / `get` / `pick` 那一批）。

## 2026-12-11 修掉的一个真实缺陷

这个函数以前是这么写的：

```python
if netdisk_of(share) == "baidu":
    return BaiduClient(...)
return QuarkClient(...)      # ← 其余全部当夸克
```

在只有夸克 + 百度两家时它是对的。加了 UC / 蓝奏云 / 优享 / 小飞机盘之后，
**它把新网盘的链接全部塞给了夸克客户端**，结果是：

    解析失败：分享已失效: 分享不存在

这条报错极具误导性——链接是好的、注册表里也有对应 Provider，
只是 CLI 这条旧路径没接上注册表。真实 UC 链接实测复现：
`Provider` 直接调能列出 5 个文件，走 `make_client` 就报「分享不存在」。

现在改成统一走注册表：认领不到才退回夸克，保留原来的兜底语义。
"""

from __future__ import annotations


def make_client(share, password: str = "", **kwargs: object):
    """按链接选解析器。

    优先走注册表（与 `app/parse.py` 完全同一条路，不会出现两套行为）；
    注册表里没有认领者时才退回夸克，保持「认不出就按夸克试」的旧兜底。

    仍然返回 `QuarkClient` / `BaiduClient` / 各新网盘的 Provider——
    调用方用的是它们的完整接口（`list_files` / `get_direct_link` /
    `stoken` / `download_headers`），协议已经把这几项都覆盖了。
    """
    from .extract import netdisk_of

    target = getattr(share, "url", None) or str(share or "")
    pwd = password or getattr(share, "password", "") or ""
    kind = netdisk_of(share)

    # 百度保留原来的构造方式：`BaiduClient` 接受 `share` 对象而不是 URL 字符串，
    # 且测试会 monkeypatch `dlhelper.client_factory` 上的名字。
    if kind == "baidu":
        from .baidu import BaiduClient

        return BaiduClient(share, pwd, **kwargs)  # type: ignore[arg-type]

    try:
        from .ports.provider import ensure_bootstrap, registry

        ensure_bootstrap()
        factory = registry.find(target)
        if factory is not None:
            return factory.create(target, pwd)
    except Exception:
        # 注册表出任何问题都不能让 CLI 整个挂掉：退回夸克至少行为可预期。
        pass

    return QuarkClient(target, pwd)


# 模块级导入保持原样：测试会 monkeypatch 这个名字
from .quark import QuarkClient  # noqa: E402
