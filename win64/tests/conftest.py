"""全局测试隔离。

为什么需要这个文件（2026-12-11 两次踩坑）：

第一次：`win64/tests/test_login.py` 的 `cmd_login` 成功路径调用 `save_baidu_login()`，
它执行 `subprocess.run(["setx", ...])`，把 `DLHELPER_BAIDU_BDUSS=fakebduss`
**永久写进开发机的注册表用户环境变量**。症状出现在另一个文件
（`test_baidu.py` 的匿名 Cookie 用例），清临时目录也修不好。

第二次：修了 setx 之后仍失败。原因是**开发机 shell 里本来就带着**那个变量
（上次污染的残留，已 `setx` 到注册表，新开的终端都会继承）。测试读到它，
`assert client.bduss == ""` 就挂了。

结论：不能指望「环境本来就是干净的」。凡是测试依赖某个环境变量为空的，
都必须由测试自己保证。这里统一在收集阶段清掉所有 `DLHELPER_*`，
并且**不恢复**——它们是运行期配置，不属于测试应该继承的东西。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# 迁移后测试位于 win64/tests：确保仓库根与 win64 都在 sys.path，旧 import tray_main 等仍可用。
REPO_ROOT = Path(__file__).resolve().parents[2]
WIN64_ROOT = REPO_ROOT / "win64"
for _p in (str(REPO_ROOT), str(WIN64_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


# 这些变量会改变被测代码的行为，测试一律从干净状态开始。
# 注意：`DLHELPER_HOME` 不在这里清——各测试文件用 setdefault 指向自己的临时目录，
# 清掉反而会让它们写进真实的 ~/.dlhelper。
_ISOLATED_PREFIXES = ("DLHELPER_BAIDU_", "DLHELPER_GHD")


def pytest_configure(config):
    """收集测试前清掉会干扰行为的运行期配置。"""
    for name in list(os.environ):
        if name.startswith(_ISOLATED_PREFIXES):
            del os.environ[name]


@pytest.fixture(autouse=True)
def _isolate_baidu_credentials():
    """每个用例都从「没有百度登录态」开始，结束后也还原成空。

    单靠 `pytest_configure` 不够：有的用例会 `monkeypatch.setenv` 之后
    在替身函数里直接写 `os.environ`，绕过 monkeypatch 的记账。
    这里双向兜底。
    """
    saved = {
        name: os.environ.get(name)
        for name in list(os.environ)
        if name.startswith(_ISOLATED_PREFIXES)
    }
    for name in saved:
        os.environ.pop(name, None)

    yield

    for name in list(os.environ):
        if name.startswith(_ISOLATED_PREFIXES):
            os.environ.pop(name, None)
    os.environ.update(saved)