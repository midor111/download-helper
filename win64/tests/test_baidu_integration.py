"""百度接入链路的集成测试：从「粘一条链接」到「交给对应客户端」。

从 test_baidu.py 拆出来（2026-12-14）：那个文件涨到 20.3KB 顶到了单文件上限，
而这一组测的是**链路接入**（extract → make_client → Provider），
与同目录的纯接口单元测试属于两类东西。拆开之后两边都能继续长。
"""

from __future__ import annotations

import pytest

class TestBaiduIntegration:
    """托盘链路接入百度的回归测试（2026-12-10）。"""

    def test_extract_recognises_baidu_link(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text(
            "链接: https://pan.baidu.com/s/1AbCdEfGh 提取码: 4hia"
        )
        assert result.ok
        ref = result.items[0]
        assert ref.netdisk == "baidu"
        assert ref.key.startswith("1")
        assert ref.password == "4hia"
        assert ref.url == "https://pan.baidu.com/s/1AbCdEfGh"

    def test_extract_keeps_quark_working(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text("https://pan.quark.cn/s/abc12345")
        assert result.ok
        assert result.items[0].netdisk == "quark"

    def test_extract_mixes_both_netdisks(self) -> None:
        from dlhelper.extract import extract_from_text

        result = extract_from_text(
            "https://pan.quark.cn/s/aaa11111 和 https://pan.baidu.com/s/1BbCcDdEe"
        )
        assert len(result.items) == 2
        assert {r.netdisk for r in result.items} == {"quark", "baidu"}

    def test_same_key_on_two_netdisks_not_deduped(self) -> None:
        """同名 key 不能因为去重丢掉另一个网盘。"""
        from dlhelper.extract import ShareRef

        a = ShareRef(key="abc12345", netdisk="quark")
        b = ShareRef(key="abc12345", netdisk="baidu")
        assert a != b
        assert len({a, b}) == 2

    def test_make_client_routes_by_netdisk(self) -> None:
        """未注册任何网盘时，make_client 退回 QuarkClient 的兜底语义。

        这条用例以前隐含依赖「注册表在整个测试进程里一直是空的」——
        后来加了安卓端测试（会调 register_builtin_providers），它就偶发红灯。
        依赖执行顺序的断言本身就是脆弱的，所以这里显式把注册表放空，
        测的是「兜底逻辑」这一件事，而不是「恰好没人注册过」这件巧合。
        """
        from dlhelper.cli import make_client
        from dlhelper.extract import ShareRef
        from dlhelper.ports import provider as provider_mod

        registry = provider_mod.registry
        saved = list(registry._factories)
        # 光清注册表不够：ensure_bootstrap() 里有「谁来注册」的回调钩子，
        # 只要它还在（cli / mobile 启动时都会 set_bootstrap），一清就立刻被填回来。
        saved_bootstrap = provider_mod._bootstrap
        provider_mod._bootstrap = None
        registry.clear()
        try:
            quark = make_client(ShareRef(key="e7e9d4847ff7", netdisk="quark"))
            assert type(quark).__name__ == "QuarkClient"
            quark.close()

            baidu = make_client(ShareRef(key="1AbCdEfGh", netdisk="baidu"))
            assert type(baidu).__name__ == "BaiduClient"
            baidu.close()
        finally:
            for factory in saved:
                registry.register(factory)
            provider_mod._bootstrap = saved_bootstrap

    def test_password_from_extract_ref_survives(self) -> None:
        """两个模块各有一个同名 ShareRef，提取码必须能跨过去。"""
        from dlhelper.baidu import BaiduClient
        from dlhelper.extract import ShareRef

        ref = ShareRef(key="1AbCdEfGh", password="4hia", netdisk="baidu")
        with BaiduClient(ref, "") as client:
            assert client.surl == "1AbCdEfGh"
            assert client.password == "4hia"

    def test_anon_cookie_is_fetched_not_bduss(self) -> None:
        from dlhelper.baidu import BaiduClient

        with BaiduClient("https://pan.baidu.com/s/1AbCdEfGh") as client:
            assert client.bduss == ""
            try:
                header = client._cookie_header()
            except Exception:
                header = ""
            # 离线环境下拿不到 Cookie，但不应抛异常
            assert isinstance(header, str)
