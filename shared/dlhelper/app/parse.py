from __future__ import annotations
from dlhelper.core.errors import QuarkError
from dlhelper.core.models import FileTree
def make_provider(url: str, password: str = ""):
    from dlhelper.ports.provider import ensure_bootstrap, registry
    ensure_bootstrap()
    return registry.create(url, password)
def parse_share(
    url: str,
    password: str = "",
    *,
    return_session: bool = False,
) -> FileTree | tuple[FileTree, str]:
    provider = make_provider(url, password)
    try:
        provider.open()
        tree = provider.list_files()
        token = provider.session_token
    finally:
        provider.close()
    return (tree, token) if return_session else tree
