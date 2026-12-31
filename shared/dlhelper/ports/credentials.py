"""凭据存储端口。"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CredentialStore(Protocol):
    """登录态的存取。"""

    def save(self, netdisk: str, values: dict[str, str]) -> tuple[bool, str]:
        """写入并返回 (是否成功, 说明)。"""

    def clear(self, netdisk: str) -> tuple[bool, str]:
        """清除。"""

    def has(self, netdisk: str) -> bool:
        """当前是否配了完整登录态。"""

    def verify(self, netdisk: str, values: dict[str, str]) -> tuple[bool, str]:
        """验证登录态是否真的可用。"""
