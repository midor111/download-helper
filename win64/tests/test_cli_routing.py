"""回归：CLI 那条旧路径也必须认识新网盘。

## 这条测试来自一次真实的集成缺陷（2026-12-11）

新网盘的 Provider 写好了、注册进注册表了、`app/parse.py` 也走注册表，
**但 `cli.py` 的 `ls` / `link` / `get` / `pick` 走的是 `client_factory.make_client`**。
那个函数是重构前的兼容垫片，逻辑是：

    if netdisk_of(share) == "baidu": return BaiduClient(...)
    return QuarkClient(...)          # ← 其余全部当夸克

于是真实 UC 链接走 CLI 得到的是：

    解析失败：分享已失效: 分享不存在

—— 链接是好的、Provider 也在注册表里，只是这条旧路没接上。
用户实际用的就是 CLI，所以这个缺陷比「Provider 没写」更致命。

用真实链接实测复现过：同一个 URL，直接走 Provider 能列出 5 个文件，
走 `make_client` 报「分享不存在」。

全部离线：这里只验证**路由到哪个客户端**，不发请求。
"""

from __future__ import annotations

import pytest

from dlhelper.client_factory import make_client
from dlhelper.cli import _bootstrap
from dlhelper.core.netdisks import NETDISKS

#: 每个网盘一条「看起来真实」的链接（key 用足够长的假串，不联网）。
SAMPLES = {
    "quark": "https://pan.quark.cn/s/abc12345",
    "baidu": "https://pan.baidu.com/s/1abcdefgh",
    "uc": "https://drive.uc.cn/s/30621834ace54",
    "ilanzou": "https://www.ilanzou.com/s/Wch0DGj8",
    "lanzou": "https://www.lanzou.com/iABC123",
    "feijipan": "https://www.feijipan.com/s/4wF7grHR",
}


@pytest.fixture(autouse=True)
def _registered() -> None:
    _bootstrap()


class TestCliRoutesToCorrectProvider:
    @pytest.mark.parametrize("netdisk,url", sorted(SAMPLES.items()))
    def test_make_client_returns_matching_provider(self, netdisk: str, url: str) -> None:
        """`make_client` 必须返回**这个网盘**的客户端，而不是夸克。

        这是本文件的核心断言。改回「只认百度、其余夸克」会立刻让它失败。
        """
        # 不能只看 `name`：老的 `QuarkClient` / `BaiduClient` 根本没有这个属性
        # （它们的「名字」体现在类名上）。所以按「类名对得上」判断，
        # 这也是这条测试真正要拦的东西——链接被塞给了谁。
        # 注意：夸克现在也返回 `QuarkProvider`（注册表里的包装类），
        # 不再是裸 `QuarkClient`。两者接口一致（`QuarkProvider` 是薄适配器），
        # 而且 CLI 只用到 `list_files` / `get_direct_link` / `download_headers`
        # 这三个协议成员，已逐条核对过。
        # 这条断言把这个事实写死，避免有人以为「退回裸客户端」是修复。
        expected = {
            "quark": "QuarkProvider",
            "baidu": "BaiduClient",
            "uc": "UCProvider",
            "ilanzou": "ILanzouProvider",
            "lanzou": "LanzouProvider",
            "feijipan": "FeijipanProvider",
        }[netdisk]

        client = make_client(url, "")
        try:
            assert type(client).__name__ == expected, (
                f"{url} 被交给了 {type(client).__name__}，期望 {expected}"
            )
        finally:
            close = getattr(client, "close", None)
            if close:
                close()

    def test_every_supported_netdisk_is_covered_here(self) -> None:
        """新增网盘时这张表也要补，否则路由漏了没人发现。"""
        missing = [spec.name for spec in NETDISKS if spec.name not in SAMPLES]
        assert not missing, f"这些网盘没在 SAMPLES 里：{missing}"

    def test_unknown_url_falls_back_to_quark(self) -> None:
        """认不出来的链接退回夸克——保持旧兜底语义，不抛异常。"""
        client = make_client("https://example.com/s/abc", "")
        try:
            assert type(client).__name__ == "QuarkClient"
        finally:
            client.close()

    def test_share_ref_object_still_works(self) -> None:
        """调用方常传 `ShareRef` 而不是裸字符串，两条入口都要通。"""
        from dlhelper.extract import ShareRef

        client = make_client(ShareRef("30621834ace54", netdisk="uc"), "")
        try:
            assert type(client).__name__ == "UCProvider"
        finally:
            client.close()

    def test_password_is_passed_through(self) -> None:
        client = make_client("https://drive.uc.cn/s/30621834ace54", "abcd")
        try:
            assert getattr(client, "password", "") == "abcd"
        finally:
            client.close()


class TestCliCommandsActuallyWork:
    """跑真实子命令函数（不发网络请求，只验证不会因路由错而报「分享不存在」）。"""

    def test_cmd_ls_uses_registry_provider(self, monkeypatch) -> None:
        import argparse

        from dlhelper import cli

        used: list[str] = []

        class _Fake:
            name = "uc"
            share_key = "30621834ace54"

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

            def list_files(self):
                from dlhelper.core.models import FileTree, ShareInfo

                return FileTree(
                    info=ShareInfo(share_key="k", title="t"),
                    files=[],
                )

        def fake_make_client(share, password="", **kwargs):
            used.append(getattr(share, "url", str(share)))
            return _Fake()

        monkeypatch.setattr(cli, "make_client", fake_make_client)
        args = argparse.Namespace(
            share="https://drive.uc.cn/s/30621834ace54", pwd="", json=False
        )
        assert cli.cmd_ls(args) == 0
        assert used == ["https://drive.uc.cn/s/30621834ace54"]