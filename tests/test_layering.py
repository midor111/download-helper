"""回归：分层依赖方向必须单向。

为什么需要这个文件（2026-12-11 重构）：

重构前实测出的反向依赖，每一条都是真实痛点：

    flow.py           → from .cli import _choose_files      # 编排层依赖入口层
    main_window.py    → from .tray import app_icon          # 循环依赖
    tray.py           → from .main_window import MainWindow  # 循环依赖
    downloader.py     → from .quark import QuarkClient       # 调度层硬编码解析器
    credential_store  → from .baidu import BaiduClient       # 凭据层依赖解析层

这些不是「看着不整齐」，是**改一个功能要读三个文件**、**无法单独测试**、
**换网盘要改调度层**的直接原因。

现在用测试把方向钉死：任何反向 import 都会让这里的用例失败。
新增模块时如果忘了分层，第一时间就会被拦住。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def src_root() -> Path:
    return repo_root() / "src/dlhelper"


#: 层级定义。数字越小越「内层」，只允许依赖比自己更内层的。
LAYERS: dict[str, int] = {
    "core": 0,        # 纯数据与异常，零依赖
    "ports": 1,       # 协议定义
    "app": 2,         # 用例编排
    "adapters": 3,    # 端口实现
    "infra": 3,       # 配置、线程池、单实例
    "ui": 4,          # Qt 控件
    "cli": 4,         # 命令行入口
}

#: 这些顶层模块还没搬进分层目录，暂时不受约束。
#: 每搬一个就从这里删一个——这张表只会变短，不该变长。
LEGACY_MODULES = {
    "quark", "baidu", "baidu_parse", "baidu_transfer",   # 解析层（未来进 adapters/netdisk）
    "ghd", "downloader",                                  # 下载层（未来进 adapters/download）
    "extract", "ocr", "qr",                               # 输入解析
    "theme", "file_row", "picker", "main_window", "login_panel", "tray",  # UI（未来进 ui/）
    "task_runner", "single_instance", "config",           # infra（未来进 infra/）
    "models", "errors", "client_factory", "flow",         # 兼容垫片
    "console_bridge",
}


def _module_layer(rel: Path) -> str | None:
    """判断一个文件属于哪一层；不在分层目录里就返回 None。"""
    parts = rel.parts
    if len(parts) < 2:
        return None
    return parts[0] if parts[0] in LAYERS else None


def _relative_imports(path: Path) -> list[str]:
    """取出文件里所有相对 import 的目标（形如 `dlhelper.xxx`）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            # 相对导入的层级决定基准包
            base_parts = path.relative_to(src_root()).parts[:-1]
            up = node.level - 1
            if up <= len(base_parts):
                base = list(base_parts[: len(base_parts) - up]) if up else list(base_parts)
                module = node.module or ""
                if module:
                    targets.append(".".join(base + module.split(".")))
                else:
                    # from .. import x  →  x 可能是子模块
                    for alias in node.names:
                        targets.append(".".join(base + [alias.name]))
    return targets


def _all_py() -> list[Path]:
    return sorted(src_root().rglob("*.py"))


class TestLayerDirection:
    """依赖只能指向更内层。"""

    def test_no_inner_layer_imports_outer_layer(self):
        violations: list[str] = []
        for path in _all_py():
            rel = path.relative_to(src_root())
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
                        f"{rel} ({layer}, rank {my_rank}) → {target} ({head}, rank {target_rank})"
                    )
        assert not violations, (
            "发现反向依赖（内层 import 了外层）：\n  "
            + "\n  ".join(violations)
            + "\n\n分层规则：core ← ports ← app ← adapters/ui/cli。"
            "外层可以依赖内层，反过来不行。"
        )

    def test_core_has_no_dependencies(self):
        """core 层必须零依赖：不 import 任何其它 dlhelper 模块。"""
        violations: list[str] = []
        for path in (src_root() / "core").rglob("*.py"):
            if path.name == "__init__.py":
                continue
            for target in _relative_imports(path):
                violations.append(f"{path.name} → {target}")
        assert not violations, (
            f"core 层出现了依赖：{violations}。core 只放纯数据和异常，"
            "它要被所有层 import，一旦有依赖就会形成环"
        )

    def test_ports_only_depend_on_core(self):
        violations: list[str] = []
        for path in (src_root() / "ports").rglob("*.py"):
            if path.name == "__init__.py":
                continue
            for target in _relative_imports(path):
                head = target.split(".")[0]
                if head and head not in ("core", "ports"):
                    violations.append(f"{path.name} → {target}")
        assert not violations, (
            f"ports 层只能依赖 core：{violations}。"
            "端口描述「需要什么能力」，不能反过来依赖具体实现"
        )


class TestNoCircularDependency:
    """已知的两处环必须已经解开。"""

    def test_flow_does_not_import_cli(self):
        """编排层不能依赖入口层（这是本次重构的主要目标）。

        用 AST 而不是字符串匹配：docstring 里会提到
        「以前 `from .cli import _choose_files`」作为说明，
        字符串匹配会把说明文字当成代码。
        """
        targets = _relative_imports(src_root() / "flow.py")
        assert "cli" not in targets, (
            f"flow.py 又在 import cli 了（{targets}）。编排层依赖入口层会导致："
            "cli ↔ flow 互相纠缠、flow 无法单独测试、换勾选界面要改 cli"
        )

    def test_app_layer_does_not_import_ui_or_cli(self):
        violations: list[str] = []
        for path in (src_root() / "app").rglob("*.py"):
            for target in _relative_imports(path):
                head = target.split(".")[0]
                if head in ("ui", "cli"):
                    violations.append(f"{path.name} → {target}")
        assert not violations, (
            f"app 层依赖了 ui/cli：{violations}。"
            "用例编排不该知道界面长什么样，也不该知道参数怎么解析"
        )

    def test_main_window_and_tray_not_circular(self):
        """main_window ↔ tray 曾经互相 import，现在要单向。"""
        mw = (src_root() / "main_window.py").read_text(encoding="utf-8")
        tray = (src_root() / "tray.py").read_text(encoding="utf-8")

        mw_imports_tray = any(
            ln.strip().startswith("from .tray import") for ln in mw.splitlines()
        )
        tray_imports_mw = any(
            ln.strip().startswith("from .main_window import") for ln in tray.splitlines()
        )
        assert not (mw_imports_tray and tray_imports_mw), (
            "main_window 和 tray 又互相 import 了。"
            "环会让「先导入哪个」决定行为，打包后尤其难查"
        )


class TestRegistryDecouplesProvider:
    """调度层不能硬编码具体网盘。"""

    def test_downloader_does_not_import_quark(self):
        src = (src_root() / "downloader.py").read_text(encoding="utf-8")
        for line in src.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "from .quark import" not in stripped, (
                "downloader.py 又直接 import QuarkClient 了。"
                "调度层应该只认 Provider 端口，否则加网盘要改调度层"
            )

    def test_registry_routes_both_netdisks(self):
        from dlhelper.adapters.netdisk import register_builtin_providers
        from dlhelper.ports.provider import registry

        register_builtin_providers()
        assert registry.find("https://pan.quark.cn/s/abc123") is not None
        assert registry.find("https://pan.baidu.com/s/1abc") is not None
        assert registry.find("https://example.com/nope") is None


class TestProviderPortShape:
    """Provider 端口必须覆盖 downloader 真正用到的成员。

    这条来自重构中的真实教训：第一次定义的协议漏了 `share_key` /
    `get_direct_link` / `download_headers`，测试一跑就
    `AttributeError: 'FakeProvider' object has no attribute 'share_key'`。
    """

    REQUIRED = (
        "share_key",
        "open",
        "close",
        "list_files",
        "get_direct_link",
        "download_headers",
        "session_token",
        "adopt_session",
    )

    def test_protocol_declares_all_required_members(self):
        src = (src_root() / "ports/provider.py").read_text(encoding="utf-8")
        missing = [name for name in self.REQUIRED if name not in src]
        assert not missing, (
            f"Provider 协议缺这些成员：{missing}。"
            "downloader 会直接访问它们，缺一个就是运行时 AttributeError"
        )

    def test_downloader_client_attributes_are_in_protocol(self):
        """downloader 里出现的 self.client.xxx 必须在协议里有定义。"""
        import re

        dl_src = (src_root() / "downloader.py").read_text(encoding="utf-8")
        used = set(re.findall(r"self\.client\.([a-z_]+)", dl_src))
        port_src = (src_root() / "ports/provider.py").read_text(encoding="utf-8")
        missing = sorted(a for a in used if a not in port_src)
        assert not missing, (
            f"downloader 用了 self.client.{missing}，但 Provider 协议没定义。"
            "端口定义不完整会让适配器「看起来实现了协议、实际缺成员」"
        )
