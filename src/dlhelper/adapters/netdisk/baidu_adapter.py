"""百度：把 `BaiduClient` 包成 `Provider` 端口。

百度的 `stoken` 属性返回的是 BDUSS（与夸克语义不同，见 `baidu.py:143`）。
适配器如实透传，不在这里做归一化——那是解析层的职责。
"""

from __future__ import annotations

from ...core.models import FileTree, RemoteFile


class BaiduProvider:
    """百度的 Provider 实现。"""

    name = "baidu"

    def __init__(self, url: str, password: str = "") -> None:
        from ...baidu import BaiduClient

        self._client = BaiduClient(url, password)

    def open(self) -> None:
        self._client.__enter__()

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BaiduProvider":
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def list_files(self) -> FileTree:
        return self._client.list_files()

    @property
    def share_key(self) -> str:
        return self._client.share_key

    def get_direct_link(self, file: RemoteFile):
        return self._client.get_direct_link(file)

    def download_headers(self, link) -> dict[str, str]:
        return self._client.download_headers(link)

    @property
    def session_token(self) -> str:
        return self._client.stoken

    def adopt_session(self, token: str) -> None:
        self._client.adopt_session(token)
