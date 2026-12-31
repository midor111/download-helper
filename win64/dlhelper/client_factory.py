from __future__ import annotations
def make_client(share, password: str = "", **kwargs: object):
    from .extract import netdisk_of
    target = getattr(share, "url", None) or str(share or "")
    pwd = password or getattr(share, "password", "") or ""
    kind = netdisk_of(share)
    if kind == "baidu":
        cls = _resolve("BaiduClient")
        return cls(share, pwd, **kwargs)  # type: ignore[arg-type]
    try:
        from .ports.provider import ensure_bootstrap, registry
        ensure_bootstrap()
        factory = registry.find(target)
        if factory is not None:
            return factory.create(target, pwd)
    except Exception:
        pass
    return _resolve("QuarkClient")(target, pwd)
def _resolve(name: str):
    try:
        return globals()[name]
    except KeyError:
        from . import baidu, quark
        return getattr(quark if name == "QuarkClient" else baidu, name)
def __getattr__(name: str):
    if name == "QuarkClient":
        from .quark import QuarkClient
        return QuarkClient
    raise AttributeError(name)
