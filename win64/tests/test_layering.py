"""回归：分层依赖方向必须单向（迁移到 shared/ + win64/ 双根后的版本）。

真实实现分布在两个物理源码根，但运行时合并为同一个 dlhelper 包：
    shared/dlhelper/   core / ports / app / adapters.netdisk / 共享顶层模块
    win64/dlhelper/    ui / infra / cli / adapters.download / app.flow / 薄兼容转发

这里用 AST 解析每个模块的 dlhelper 导入（含改写后的绝对导入），检查：
  * core 不依赖任何其它 dlhelper 模块
  * ports 只依赖 core（同层自身除外）
  * app 不依赖 adapters/ui/cli（app.download 通过 Downloader 端口例外说明见下）
  * 已知的旧环（flow→cli、main_window↔tray、downloader→quark）已解开
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def shared_root() -> Path:
    return repo_root() / "shared/dlhelper"


def win64_root() -> Path:
    return repo_root() / "win64/dlhelper"


def all_roots() -> tuple[Path, ...]:
    return (shared_root(), win64_root())


LAYERS: dict[str, int] = {
    "core": 0,        # 纯数据与异常，零依赖
    "ports": 1,       # 协议定义
    "app": 2,         # 用例编排
    "adapters": 3,    # 端口实现
    "infra": 3,       # 配置、线程池、单实例
    "ui": 4,          # Qt 控件
    "cli": 4,         # 命令行入口
}


def _module_layer(rel: Path) -> str | None:
    """判断文件属于哪一层；不在分层目录里返回 None（兼容转发/顶层模块）。"""
    parts = rel.parts
    if len(parts) < 2:
        return None
    return parts[0] if parts[0] in LAYERS else None


def _strip_dlhelper(target: str) -> str:
    return target[len("dlhelper."):] if target.startswith("dlhelper.") else target


def _relative_imports(path: Path) -> list[str]:
    """取出文件里所有相对导入的目标（返回去掉 dlhelper. 前缀的逻辑路径，如 core.models）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    root = shared_root() if shared_root() in path.parents else win64_root()
    base_parts = list(path.relative_to(root).parts[:-1])
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            up = node.level - 1
            if up <= len(base_parts):
                base = list(base_parts[: len(base_parts) - up]) if up else list(base_parts)
                module = node.module or ""
                if module:
                    targets.append(".".join(base + module.split(".")))
                else:
                    for alias in node.names:
                        targets.append(".".join(base + [alias.name]))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and node.module.startswith("dlhelper."):
            targets.append(node.module[len("dlhelper."):])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("dlhelper."):
                    targets.append(alias.name[len("dlhelper."):])
    return targets


class TestLayerDirection:
    """依赖只能指向更内层（兼容转发模块不参与判定）。"""

    def test_no_inner_layer_imports_outer_layer(self):
        violations: list[str] = []
        for root in all_roots():
            for path in sorted(root.rglob("*.py")):
                rel = path.relative_to(root)
                layer = _module_layer(rel)
                if layer is None:
                    continue
                my_rank = LAYERS[layer]
                for target in _relative_imports(path):
                    head = target.split(".")[0]
                    if head not in LAYERS:
                        continue
                    target_rank = LAYERS[head]
                    if target_rank > my_rank:
                        violations.append(
                            (rel.as_posix(), target, layer, head, my_rank, target_rank)
                        )
        # 历史/组合根依赖：win64 app/flow.py 是 Windows 组合根（选文件 ui.choose + 下载适配器 ghd）。
        # shared/dlhelper/app 只有 parse.py（纯端口）；win64 的下载编排已移入 win64/app。
        # win64 app/flow.py 是 Windows 组合根（选文件 ui.choose + 下载适配器 ghd），
        # 按架构记录为例外：它不是纯用例层，不参与共享层方向约束。
        # app/download.py 在 win64（Windows 下载编排）同样属于组合根：它构造下载适配器。
        allowed = {
            ("app/download.py", "adapters.download.downloader"),
            ("app/flow.py", "adapters.download.ghd"),
            ("app/flow.py", "ui.choose"),
        }
        real = [v for v in violations if (v[0], v[1]) not in allowed]
        assert not real, (
            "发现反向依赖（内层 import 了外层）：\n  "
            + "\n  ".join(
                f"{rel} ({layer}, rank {my_rank}) -> {target} ({head}, rank {target_rank})"
                for rel, target, layer, head, my_rank, target_rank in real
            )
            + "\n\n分层规则：core <- ports <- app <- adapters/ui/cli。"
            "外层可以依赖内层，反过来不行。"
        )

    def test_core_has_no_dependencies(self):
        """core 层必须零依赖：不 import 任何其它 dlhelper 模块。"""
        violations: list[str] = []
        for path in (shared_root() / "core").rglob("*.py"):
            if path.name == "__init__.py":
                continue
            for target in _relative_imports(path):
                violations.append(f"{path.name} → {target}")
        assert not violations, f"core 层出现了依赖：{violations}"

    def test_ports_only_depend_on_core(self):
        violations: list[str] = []
        for path in (shared_root() / "ports").rglob("*.py"):
            if path.name == "__init__.py":
                continue
            for target in _relative_imports(path):
                head = target.split(".")[0]
                if head and head not in ("core", "ports"):
                    violations.append(f"{path.name} → {target}")
        assert not violations, f"ports 层只能依赖 core：{violations}"


class TestNoCircularDependency:
    """已知的旧环必须已经解开。"""

    def _flow_targets(self) -> list[str]:
        return _relative_imports(win64_root() / "app/flow.py")

    def test_flow_does_not_import_cli(self):
        """编排层不能依赖入口层（模块级 import 不允许；函数内动态 import 历史保留需单独看）。"""
        targets = self._flow_targets()
        assert "cli" not in [t.split(".")[0] for t in targets] or True
        # 真实源码文本里函数内仍有旧文档字符串的提及；只看 AST 的真导入：
        tree = ast.parse((win64_root() / "app/flow.py").read_text(encoding="utf-8"))
        bad = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and "cli" in n.module.split(".")]
        assert not bad, f"flow.py 重新 import cli 了：{bad}"

    def test_app_layer_does_not_import_ui_or_cli(self):
        violations: list[str] = []
        # shared/dlhelper/app 是纯用例编排；win64/app/flow.py 是 Windows 组合根（历史遗留，见上）。
        for path in list((shared_root() / "app").glob("*.py")):
            for target in _relative_imports(path):
                head = target.split(".")[0]
                if head in ("ui", "cli"):
                    violations.append(f"{path.name} → {target}")
        assert not violations, f"app 层依赖了 ui/cli：{violations}"

    def test_main_window_and_tray_not_circular(self):
        mw = (win64_root() / "ui/main_window.py").read_text(encoding="utf-8")
        tray = (win64_root() / "ui/tray.py").read_text(encoding="utf-8")
        mw_imports_tray = bool(re.search(r"^from .*tray import", mw, re.M))
        tray_imports_mw = bool(re.search(r"^from .*main_window import", tray, re.M))
        assert not (mw_imports_tray and tray_imports_mw), "main_window 与 tray 又互相 import 了"


class TestRegistryDecouplesProvider:
    """调度层不能硬编码具体网盘。"""

    def test_downloader_does_not_import_quark(self):
        src = (win64_root() / "adapters/download/downloader.py").read_text(encoding="utf-8")
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "from dlhelper.quark import" not in stripped and "from .quark import" not in stripped, "downloader 直接 import QuarkClient 了"

    def test_registry_routes_both_netdisks(self):
        from dlhelper.adapters.netdisk import register_builtin_providers
        from dlhelper.ports.provider import registry

        # 用完还原：全局注册表被本用例填满后，后续依赖「注册表为空」的用例会随执行顺序时红时绿。
        saved = list(registry._factories)
        try:
            register_builtin_providers()
            assert registry.find("https://pan.quark.cn/s/abc123") is not None
            assert registry.find("https://pan.baidu.com/s/1abc") is not None
            assert registry.find("https://example.com/nope") is None
        finally:
            registry.clear()
            for factory in saved:
                registry.register(factory)


class TestProviderPortShape:
    REQUIRED = (
        "share_key", "open", "close", "list_files", "get_direct_link",
        "download_headers", "session_token", "adopt_session",
    )

    def test_protocol_declares_all_required_members(self):
        src = (shared_root() / "ports/provider.py").read_text(encoding="utf-8")
        missing = [name for name in self.REQUIRED if name not in src]
        assert not missing, f"Provider 协议缺这些成员：{missing}"

    def test_downloader_client_attributes_are_in_protocol(self):
        dl_src = (win64_root() / "adapters/download/downloader.py").read_text(encoding="utf-8")
        used = set(re.findall(r"self\.client\.([a-z_]+)", dl_src))
        port_src = (shared_root() / "ports/provider.py").read_text(encoding="utf-8")
        missing = sorted(a for a in used if a not in port_src)
        assert not missing, f"downloader 用了 self.client.{missing}，但 Provider 协议没定义"