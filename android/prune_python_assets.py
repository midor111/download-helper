"""裁剪 Chaquopy 资产归档（.imy 本质是 zip），让安卓包只带真正用到的 stdlib / 依赖。

由 android/app/build.gradle.kts 挂到 Chaquopy 的生成任务之后自动执行（build_apk.ps1 与 CI 的
gradle assembleDebug 都会走到），也可以手动：python android/prune_python_assets.py <repo-root>

裁剪项（删掉 android/app/build/python 后 Gradle 会重新生成，可逆）：
- stdlib-common.imy：只保留从 Android 入口（mobile.py + httpx 同步调用链）静态可达的 stdlib 模块，
  外加全部 encodings（编解码器按名动态 import）与平台启动所需文件。
- stdlib-arm64-v8a.imy：只保留可达模块对应的扩展（含 unicodedata/_ssl/_hashlib/_decimal/_pickle 等），
  去掉 Tk、测试用（_xxtestfuzz/xxlimited/xxsubtype/_xx*）、音频/Unix 专用扩展。
- requirements-common.imy：签名改为 core/signing.py 里的纯 Python AES 后不再需要 pycryptodome（Crypto 目录 + dist-info）；
  httpx 同步路径不 import anyio / typing_extensions，也一并去掉。
- bootstrap.imy：保留 bootstrap 必需（java 桥、pkg_resources 被 importer 引用）。
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

# 需要保留但静态分析追不到的顶层 stdlib 包/模块
EXTRA_STDLIB_TOPS = {
    "__future__", "encodings", "importlib", "zipimport", "codecs", "io", "abc", "site", "os", "sys",
    "builtins", "posix", "nt", "marshal", "gc", "atexit", "errno", "signal", "threading", "time",
    "sysconfig", "_sysconfigdata__linux_", "_sysconfigdata__android_", "_frozen_importlib",
    "_frozen_importlib_external", "encodings", "pyexpat", "unicodedata",
    # re 内部可能按名 import sre_*；Android 上需要的地区编码表（_codecs_* 静态分析追不到）
    "sre_compile", "sre_constants", "sre_parse", "_codecs_cn", "_codecs_jp", "_codecs_kr",
    "_codecs_tw", "_codecs_hk", "_codecs_iso2022", "stringprep", "zoneinfo",
}

REQUIREMENTS_DROP_TOPS = {"Crypto", "anyio", "typing_extensions.pyc"}
REQUIREMENTS_DROP_PREFIX = ("pycryptodome-", "anyio-", "typing_extensions-")


def _external_roots(repo: Path) -> list[tuple[Path, str]]:
    """参与可达分析的源码：shared/android 的 dlhelper + 安卓侧 httpx 等依赖。"""
    roots: list[tuple[Path, str]] = []
    for base in (repo / "shared" / "dlhelper", repo / "android" / "python" / "dlhelper"):
        for p in sorted(base.rglob("*.py")):
            mod = ".".join(p.relative_to(base if base.name == "dlhelper" else base.parent).with_suffix("").parts)
            roots.append((p, mod))
    return roots


def _parse_local_roots(repo: Path, pip_common: Path) -> list[tuple[Path, str]]:
    roots = _external_roots(repo)
    pkg_root = pip_common
    for name in ("httpx", "httpcore", "h11", "idna", "certifi"):
        d = pkg_root / name
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*.py")):
            rel = p.relative_to(pkg_root).with_suffix("")
            parts = list(rel.parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            roots.append((p, ".".join(parts)))
    return roots


def _stdlib_sources() -> dict[str, Path]:
    """定位本机 CPython 的 stdlib 源码目录（Windows 在 Lib/，Linux/CI 在 lib/pythonX.Y/）。"""
    candidates = [
        Path(sys.base_prefix) / "Lib",
        Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}",
        Path(sys.prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}",
    ]
    for root in candidates:
        if (root / "os.py").is_file():
            return {"root": root}
    raise SystemExit(f"找不到 Python stdlib 源码（试过：{', '.join(map(str, candidates))}）")


def _reachable(repo: Path, pip_common: Path) -> tuple[set[str], set[str]]:
    """静态 import 闭包：返回 (可达 stdlib 模块全名集合, 第三方顶层名集合)。"""
    stdlib_root = _stdlib_sources()["root"]
    local_roots = _parse_local_roots(repo, pip_common)

    def resolve(name: str) -> Path | None:
        rel = Path(*name.split("."))
        f = stdlib_root / rel.with_suffix(".py")
        if f.is_file():
            return f
        init = stdlib_root / rel / "__init__.py"
        if init.is_file():
            return init
        return None

    # 强制保留的模块也要从它们的源码继续追依赖：解释器启动时隐式 import site，
    # site 又 import _sitebuiltins/stat 等，不追就会把启动必需模块误删。
    for extra in sorted(EXTRA_STDLIB_TOPS):
        sp = resolve(extra)
        if sp is not None:
            local_roots.append((sp, extra))

    queue: list[tuple[Path, str]] = list(local_roots)
    visited: set[Path] = set()
    reachable: set[str] = set()
    third_party: set[str] = set()
    while queue:
        path, mod = queue.pop()
        if path in visited:
            continue
        visited.add(path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        names: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.extend(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    parts = mod.split(".")
                    pkg = parts if path.name == "__init__.py" else parts[:-1]
                    pkg = pkg[: max(0, len(pkg) - (node.level - 1))]
                    base = ".".join(pkg + ([base] if base else []))
                if base:
                    names.append(base)
                    names.extend(base + "." + a.name for a in node.names if a.name != "*")
        for name in names:
            top = name.split(".")[0]
            if top == "dlhelper":
                continue
            if top in ("httpx", "httpcore", "h11", "idna", "certifi"):
                continue
            if top in sys.stdlib_module_names:
                reachable.add(name)
                reachable.add(top)
                sp = resolve(name)
                if sp is None and "." in name:
                    sp = resolve(top)
                if sp is not None and sp not in visited:
                    queue.append((sp, name))
            else:
                third_party.add(top)
    return reachable, third_party


def _top(name: str) -> str:
    first = name.split("/", 1)[0]
    return first[:-4] if first.endswith(".pyc") else first


def _rewrite_imy(src: Path, dst: Path, drop) -> tuple[int, int]:
    with zipfile.ZipFile(src) as zin:
        infos = zin.infolist()
        keep = [(i, zin.read(i.filename)) for i in infos if not drop(i.filename)]
    removed = len(infos) - len(keep)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for info, data in keep:
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zi.create_version = info.create_version
            zi.extract_version = info.extract_version
            zi.flag_bits = info.flag_bits
            zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(tmp, dst)
    return removed, sum(i.compress_size for i in infos) - sum(zout_entry.compress_size for zout_entry in zipfile.ZipFile(dst).infolist())


def _stdlib_common_drop_fn(keep_tops: set[str]):
    def drop(name: str) -> bool:
        if name.endswith("/"):
            return False
        top = _top(name)
        if top == "encodings":
            return False
        if top in keep_tops:
            return False
        if top.startswith("_sysconfigdata"):
            return False
        return True
    return drop


def _stdlib_native_drop_fn(keep_tops: set[str]):
    # 扩展文件名形如 unicodedata.cpython-312.so / _ssl.cpython-312.so；sys.stdlib_module_names 用裸名
    def drop(name: str) -> bool:
        if name.endswith("/"):
            return False
        base = name.rsplit("/", 1)[-1]
        mod = base.split(".", 1)[0]
        if mod.startswith("xx") or mod.startswith("_xx"):
            return True
        if mod in ("ossaudiodev", "audioop", "syslog", "spwd", "nis"):
            return True
        return mod not in keep_tops
    return drop


def _requirements_drop(name: str) -> bool:
    top = _top(name)
    return top in REQUIREMENTS_DROP_TOPS or any(top.startswith(p) for p in REQUIREMENTS_DROP_PREFIX)


def main(argv: list[str]) -> int:
    repo = Path(argv[1]).resolve()
    stage = argv[2] if len(argv) > 2 else "all"
    build_py = repo / "android" / "app" / "build" / "python"
    if not build_py.is_dir():
        print(f"skip: {build_py} 不存在（还没跑过 Chaquopy 构建）")
        return 0
    variants = sorted(p.parent.name for p in (build_py / "pip").glob("*/common") if p.is_dir())
    for variant in variants:
        misc = build_py / "assets" / "misc" / variant / "chaquopy"
        reqs = build_py / "assets" / "requirements" / variant / "chaquopy"
        if stage in ("all", "misc"):
            pip_common = build_py / "pip" / variant / "common"
            reachable, third_party = _reachable(repo, pip_common)
            keep_tops = set(reachable) | EXTRA_STDLIB_TOPS
            print(f"[{variant}] reachable stdlib tops: {len(keep_tops)}; third-party roots: {sorted(third_party)}")
            for src, drop in (
                (misc / "stdlib-common.imy", _stdlib_common_drop_fn(keep_tops)),
                (misc / "stdlib-arm64-v8a.imy", _stdlib_native_drop_fn(keep_tops)),
            ):
                if src.exists():
                    before = src.stat().st_size
                    removed, _ = _rewrite_imy(src, src, drop)
                    print(f"{src.name}: removed {removed} entries ({before} -> {src.stat().st_size} bytes)")
        if stage in ("all", "requirements"):
            src = reqs / "requirements-common.imy"
            if src.exists():
                before = src.stat().st_size
                removed, _ = _rewrite_imy(src, src, _requirements_drop)
                print(f"{src.name}: removed {removed} entries ({before} -> {src.stat().st_size} bytes)")
        if stage in ("all", "build"):
            for bj in (build_py / "assets" / "build" / variant / "chaquopy").glob("build.json"):
                meta = json.loads(bj.read_text(encoding="utf-8"))
                assets = meta.get("assets", {})
                for key in list(assets):
                    # build.json 的键相对于 assets 根：app.imy 在 source/，stdlib 在 misc/，requirements 在 requirements/
                    for kind in ("source", "misc", "requirements", "build"):
                        f = build_py / "assets" / kind / variant / "chaquopy" / key
                        if f.exists():
                            assets[key] = hashlib.sha1(f.read_bytes()).hexdigest()
                            break
                bj.write_text(json.dumps(meta, indent=4), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
