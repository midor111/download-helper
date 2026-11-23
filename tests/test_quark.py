"""解析层的离线单元测试：不联网，只测纯逻辑。"""

from __future__ import annotations

import pytest

from dlhelper.errors import (
    CODE_SIZE_LIMIT,
    CODE_VIOLATION,
    ContentLimitError,
    PasswordRequiredError,
    QuarkApiError,
    ShareBlockedError,
    ShareExpiredError,
)
from dlhelper.models import FileTree, ShareInfo, human_size
from dlhelper.quark import QuarkClient, _guess_ttl, parse_share_key


class TestParseShareKey:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("https://pan.quark.cn/s/e7e9d4847ff7", "e7e9d4847ff7"),
            ("https://pan.quark.cn/s/e7e9d4847ff7?pwd=1234", "e7e9d4847ff7"),
            ("https://pan.quark.cn/s/e7e9d4847ff7#frag", "e7e9d4847ff7"),
            ("pan.quark.cn/s/abc123", "abc123"),
            ("abc123", "abc123"),
            ("  https://pan.quark.cn/s/abc123  ", "abc123"),
        ],
    )
    def test_extracts_key(self, raw: str, expected: str) -> None:
        assert parse_share_key(raw) == expected

    @pytest.mark.parametrize("raw", ["", "   ", "https://pan.quark.cn/s/"])
    def test_rejects_empty(self, raw: str) -> None:
        with pytest.raises(ValueError):
            parse_share_key(raw)


class TestGuessTtl:
    def test_parses_ttl_from_auth_key(self) -> None:
        url = "https://dl-c-zb-u.drive.quark.cn/a/b?abt=3_0_&auth_key=1795493458-4179845-83590-sig&sp=100"
        assert _guess_ttl(url) == 83590

    @pytest.mark.parametrize(
        "url",
        [
            "https://dl-c-zb-u.drive.quark.cn/a/b",
            "https://dl-c-zb-u.drive.quark.cn/a/b?auth_key=broken",
            "https://dl-c-zb-u.drive.quark.cn/a/b?auth_key=1-2-abc-sig",
        ],
    )
    def test_returns_zero_when_unknown(self, url: str) -> None:
        assert _guess_ttl(url) == 0


class TestRaiseForPayload:
    def test_code_zero_passes(self) -> None:
        QuarkClient._raise_for_payload("u", {"code": 0})

    def test_size_limit_becomes_content_limit(self) -> None:
        with pytest.raises(ContentLimitError):
            QuarkClient._raise_for_payload("u", {"code": CODE_SIZE_LIMIT, "message": "x"})

    def test_size_limit_detected_by_message(self) -> None:
        with pytest.raises(ContentLimitError):
            QuarkClient._raise_for_payload("u", {"code": 1, "message": "download file size limit"})

    def test_violation_becomes_blocked(self) -> None:
        with pytest.raises(ShareBlockedError):
            QuarkClient._raise_for_payload("u", {"code": CODE_VIOLATION, "message": ""})

    def test_passcode_message_becomes_password_required(self) -> None:
        with pytest.raises(PasswordRequiredError):
            QuarkClient._raise_for_payload("u", {"code": 41001, "message": "需要提取码"})

    def test_expired_share(self) -> None:
        with pytest.raises(ShareExpiredError):
            QuarkClient._raise_for_payload("u", {"code": 41004, "message": "分享已失效"})

    def test_other_code_falls_back_to_api_error(self) -> None:
        with pytest.raises(QuarkApiError) as info:
            QuarkClient._raise_for_payload("u", {"code": 12345, "message": "boom"})
        assert info.value.code == 12345


class TestIsFolder:
    @pytest.mark.parametrize(
        ("item", "expected"),
        [
            ({"dir": True, "file_type": 0}, True),
            ({"file_type": 0}, True),
            ({"file": True, "file_type": 1}, False),
            ({"file_type": 1}, False),
            ({"file": False, "file_type": 2}, False),
        ],
    )
    def test_detects_folder(self, item: dict, expected: bool) -> None:
        assert QuarkClient._is_folder(item) is expected


class TestHumanSize:
    @pytest.mark.parametrize(
        ("size", "expected"),
        [
            (0, "0B"),
            (512, "512B"),
            (1024, "1.00KB"),
            (1028784, "1004.67KB"),
            (4_089_446_400, "3.81GB"),
            (3_925_963_838, "3.66GB"),
        ],
    )
    def test_formats(self, size: int, expected: str) -> None:
        assert human_size(size) == expected


class TestFileTree:
    def test_totals(self) -> None:
        from dlhelper.models import RemoteFile

        tree = FileTree(
            info=ShareInfo(share_key="k"),
            files=[
                RemoteFile(fid="1", name="a.mkv", size=100),
                RemoteFile(fid="2", name="b.mkv", size=200),
            ],
        )
        assert len(tree) == 2
        assert tree.total_size == 300
        assert [f.fid for f in tree] == ["1", "2"]


class TestDirectLinkIsPublic:
    def test_dl_c_is_public(self) -> None:
        from dlhelper.models import RemoteFile
        from dlhelper.quark import DirectLink

        link = DirectLink(
            url="https://dl-c-zb-u.drive.quark.cn/a/b?token=1",
            file=RemoteFile(fid="1", name="a", size=1),
            via="preview",
        )
        assert link.is_public

    def test_dl_guest_is_not_public(self) -> None:
        from dlhelper.models import RemoteFile
        from dlhelper.quark import DirectLink

        link = DirectLink(
            url="https://dl-guest-sz-u.drive.quark.cn/a/b?token=1",
            file=RemoteFile(fid="1", name="a", size=1),
            via="download",
        )
        assert not link.is_public
