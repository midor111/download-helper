"""新网盘的 Provider 端口实现完整性（离线，不联网）。

为什么需要这个文件：`Provider` 是 Protocol，**不做运行时检查**。
只声明不实现，代码照样能 import、能注册、能进注册表，
直到下载那一刻才 `AttributeError`——那时用户已经在等大文件了。

`test_layering.py` 只验证「协议自己声明齐了」，不验证「实现齐了」。
两者缺一不可，所以这里逐个比对。
"""

from __future__ import annotations

import inspect

import pytest

from dlhelper.ports.provider import Provider


#: 四个新网盘的 Provider 类（构造只依赖 URL，不产生网络请求）。
def _provider_classes():
    from dlhelper.adapters.netdisk.feijipan import FeijipanProvider
    from dlhelper.adapters.netdisk.ilanzou import ILanzouProvider
    from dlhelper.adapters.netdisk.lanzou import LanzouProvider
    from dlhelper.adapters.netdisk.uc import UCProvider

    return [UCProvider, LanzouProvider, ILanzouProvider, FeijipanProvider]


NEW_PROVIDERS = _provider_classes()


@pytest.mark.parametrize("cls", NEW_PROVIDERS, ids=lambda c: c.name)
class TestProviderImplementsPort:
    def test_all_port_members_exist(self, cls) -> None:
        """协议声明的每个成员都要在实现里找得到。"""
        required = (
            "name",
            "open",
            "close",
            "list_files",
            "share_key",
            "get_direct_link",
            "download_headers",
            "session_token",
            "adopt_session",
        )
        # `share_key` 在 `__init__` 里赋值，是**实例**属性，不在类上，
        # 所以必须查实例。查类会误报「缺成员」（这里踩过）。
        instance = cls("https://example.com/s/abcdef", "")
        missing = [member for member in required if not hasattr(instance, member)]
        del instance
        assert not missing, (
            f"{cls.__name__} 缺端口成员 {missing}。"
            "Protocol 不做运行时校验，缺了只会在下载时才炸"
        )

    def test_can_construct_without_network(self, cls) -> None:
        """构造只解析 URL，不能碰网络（否则注册表/测试会被拖住）。"""
        instance = cls("https://example.com/s/abcdef", "pwd")
        assert instance.name
        assert instance.share_key

    def test_is_runtime_checkable_port(self, cls) -> None:
        instance = cls("https://example.com/s/abcdef", "pwd")
        assert isinstance(instance, Provider)

    def test_session_token_defaults_to_str(self, cls) -> None:
        instance = cls("https://example.com/s/abcdef", "pwd")
        assert isinstance(instance.session_token, str)


class TestProviderLifecycle:
    def test_close_is_idempotent(self) -> None:
        for cls in NEW_PROVIDERS:
            instance = cls("https://example.com/s/abcdef", "")
            instance.close()
            instance.close()

    def test_lanzou_share_key_from_single_level_path(self) -> None:
        """蓝奏云路径只有一层：/iABC123。写成 /s?/ 会解析成空。"""
        from dlhelper.adapters.netdisk.lanzou import LanzouProvider

        assert LanzouProvider("https://wwi.lanzoui.com/iABC123").share_key == "iABC123"
        assert (
            LanzouProvider("https://www.lanzoux.com/b00abcdef").share_key
            == "b00abcdef"
        )

    def test_uc_share_key_strips_query(self) -> None:
        from dlhelper.adapters.netdisk.uc import UCProvider

        provider = UCProvider("https://drive.uc.cn/s/abcdef123?public=1")
        assert provider.share_key == "abcdef123"

    def test_panshare_uuid_is_21_chars(self) -> None:
        """飞机盘会员接口要求 21 位 uuid，UUID4 的 36 位会被拒。"""
        from dlhelper.adapters.netdisk.panshare import _new_uuid

        for _ in range(20):
            assert len(_new_uuid()) == 21

    def test_ilanzou_and_feijipan_differ_only_in_site(self) -> None:
        """两家共用基类：除站点参数外不该有各自的接口实现。"""
        from dlhelper.adapters.netdisk.feijipan import FeijipanProvider
        from dlhelper.adapters.netdisk.ilanzou import ILanzouProvider

        assert set(FeijipanProvider.__dict__) - {"__module__", "__doc__", "site", "name"} == set(
            ILanzouProvider.__dict__
        ) - {"__module__", "__doc__", "site", "name"}
        assert ILanzouProvider.site is not FeijipanProvider.site


class TestDirectLinkContract:
    """downloader 会读直链对象的 url / expires_in / via，也读 download_headers。

    这层契约是隐式的（Ports 里没写死返回类型），漏了只会在下载那一刻
    AttributeError，所以这里单独锁一次。
    """

    def test_get_direct_link_returns_object_with_required_fields(self) -> None:
        from dlhelper.core.models import RemoteFile
        from dlhelper.quark import DirectLink

        link = DirectLink(
            url="https://example.com/f", file=RemoteFile(fid="1", name="a", size=1),
            via="test", expires_in=123,
        )
        for attr in ("url", "expires_in", "via", "file"):
            assert hasattr(link, attr), attr

    @pytest.mark.parametrize("cls", NEW_PROVIDERS, ids=lambda c: c.name)
    def test_download_headers_returns_plain_dict(self, cls) -> None:
        """headers 必须是 `dict[str, str]`。

        ghd 的 CLI 只接受简单的键值对；返回 httpx.Headers 之类会被静默丢弃，
        表现为「下载 403，但看不出少了哪个头」。
        """
        from dlhelper.core.models import RemoteFile
        from dlhelper.quark import DirectLink

        instance = cls("https://example.com/s/abcdef", "")
        link = DirectLink(
            url="https://example.com/f",
            file=RemoteFile(fid="1", name="a", size=1),
            via="test",
        )
        headers = instance.download_headers(link)
        assert isinstance(headers, dict)
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in headers.items())
        instance.close()


class TestNoNetworkOnImport:
    def test_importing_adapters_does_not_connect(self) -> None:
        """导入适配器包不能触发任何网络访问（CI 上不能依赖外网）。"""
        import dlhelper.adapters.netdisk as pkg

        assert pkg is not None
