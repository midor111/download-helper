"""夸克：把 `QuarkClient` 包成 `Provider` 端口。

刻意做成薄适配器，不复制任何解析逻辑——`quark.py` 里那些实测出来的
接口事实（翻页、H5 请求头、fid_token 绑定）全部留在原处，
这里只负责把它们对齐到协议签名。
"""

from __future__ import annotations

from ...core.models import FileTree, RemoteFile


class QuarkProvider:
    """夸克的 Provider 实现。"""

    name = "quark"

    def __init__(self, url: str, password: str = "") -> None:
        from ...quark import QuarkClient

        self._client = QuarkClient(url, password)

    # ---- 生命周期 ----
    def open(self) -> None:
        self._client.__enter__()

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "QuarkProvider":
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- 能力 ----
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
