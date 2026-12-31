from __future__ import annotations
class RemoteFile:
    __slots__ = ("fid", "name", "size", "fid_token", "path", "updated_at")
    def __init__(
        self,
        fid: str,
        name: str,
        size: int,
        fid_token: str = "",
        path: tuple[str, ...] = (),
        updated_at: int = 0,
    ) -> None:
        self.fid = fid
        self.name = name
        self.size = size
        self.fid_token = fid_token
        self.path = path
        self.updated_at = updated_at
    @property
    def parent_path(self) -> str:
        return "/".join(self.path)
    @property
    def size_text(self) -> str:
        return human_size(self.size)
class ShareInfo:
    __slots__ = ("share_key", "title", "share_url", "file_num", "expired_type")
    def __init__(
        self,
        share_key: str,
        title: str = "",
        share_url: str = "",
        file_num: int = 0,
        expired_type: int = 0,
    ) -> None:
        self.share_key = share_key
        self.title = title
        self.share_url = share_url
        self.file_num = file_num
        self.expired_type = expired_type
    def __bool__(self) -> bool:
        return bool(self.share_key)
class FileTree:
    __slots__ = ("info", "files", "folders_scanned", "pages_fetched")
    def __init__(
        self,
        info: ShareInfo,
        files: list[RemoteFile] | None = None,
        folders_scanned: int = 0,
        pages_fetched: int = 0,
    ) -> None:
        self.info = info
        self.files = [] if files is None else files
        self.folders_scanned = folders_scanned
        self.pages_fetched = pages_fetched
    def __iter__(self) -> Iterator[RemoteFile]:
        return iter(self.files)
    def __len__(self) -> int:
        return len(self.files)
    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)
def human_size(size: int) -> str:
    value = float(max(0, int(size or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)}B"
            return f"{value:.2f}{unit}"
        value /= 1024
    return f"{value:.2f}TB"
