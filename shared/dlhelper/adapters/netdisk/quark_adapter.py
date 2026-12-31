from __future__ import annotations
from dlhelper.core.models import FileTree, RemoteFile
class QuarkProvider:
    name = "quark"
    def __init__(self, url: str, password: str = "") -> None:
        from dlhelper.quark import QuarkClient
        self._client = QuarkClient(url, password)
    def open(self) -> None:
        self._client.__enter__()
    def close(self) -> None:
        self._client.close()
    def __enter__(self) -> "QuarkProvider":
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
