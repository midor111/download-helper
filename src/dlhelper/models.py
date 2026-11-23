"""数据模型。

全部字段名与夸克接口返回保持一一对应，便于排查。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator


@dataclass(slots=True)
class RemoteFile:
    """分享里的一个文件。"""

    fid: str
    name: str
    size: int
    fid_token: str = ""
    path: tuple[str, ...] = ()
    updated_at: int = 0

    @property
    def parent_path(self) -> str:
        return "/".join(self.path)

    @property
    def size_text(self) -> str:
        return human_size(self.size)


@dataclass(slots=True)
class ShareInfo:
    """一次分享的元信息。"""

    share_key: str
    title: str = ""
    share_url: str = ""
    file_num: int = 0
    expired_type: int = 0

    def __bool__(self) -> bool:
        return bool(self.share_key)


@dataclass(slots=True)
class FileTree:
    """解析结果：完整文件树。"""

    info: ShareInfo
    files: list[RemoteFile] = field(default_factory=list)
    folders_scanned: int = 0
    pages_fetched: int = 0

    def __iter__(self) -> Iterator[RemoteFile]:
        return iter(self.files)

    def __len__(self) -> int:
        return len(self.files)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)


def human_size(size: int) -> str:
    """人类可读的体积。"""
    value = float(max(0, int(size or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)}B"
            return f"{value:.2f}{unit}"
        value /= 1024
    return f"{value:.2f}TB"
