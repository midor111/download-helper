"""百度登录态的存取与验证。

单独成模块，因为 CLI（dl-helper login）和托盘（--login 对话框）都要用，
不能让两边各写一份——BTW 这类"两处各写一份"的规则最容易漂移。

安全约定（写进代码而不是只写在文档里）：
- 只写进**用户级环境变量**，不落盘、不进日志、不上传。
- 验证失败也要让调用方自己决定是否继续，不静默丢弃用户输入。
"""

from __future__ import annotations

import os
import subprocess

BAIDU_BDUSS_ENV = "DLHELPER_BAIDU_BDUSS"
BAIDU_STOKEN_ENV = "DLHELPER_BAIDU_STOKEN"


def verify_baidu_login(bduss: str, stoken: str) -> tuple[bool, str]:
    """验证 BDUSS+STOKEN 是否是完整登录态。

    判据是能不能取到 bdstoken：只有 BDUSS 过不了这关
    （实测：/disk/home 会 302 到登录页）。
    返回 (是否通过, 说明)。
    """
    from .baidu import BaiduClient

    try:
        # 验证登录态不需要真实分享，给个合法占位即可。
        # 直接传 "1" 会在 parse_share_link 里炸掉（实测踩过）。
        client = BaiduClient("https://pan.baidu.com/s/1placeholder", bduss=bduss, stoken=stoken)
        try:
            token = client._bdstoken()
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001
        return False, f"验证失败：{exc}"

    if not token:
        return False, "取不到 bdstoken，登录态不完整"
    return True, f"登录态完整（bdstoken {token[:8]}…）"


def save_baidu_login(bduss: str, stoken: str) -> tuple[bool, str]:
    """把两个值写进用户级环境变量（不需要管理员权限）。

    同时设进当前进程，这样本次运行立刻生效，不用等重启。
    """
    try:
        for name, value in ((BAIDU_BDUSS_ENV, bduss), (BAIDU_STOKEN_ENV, stoken)):
            subprocess.run(
                ["setx", name, value],
                check=True,
                capture_output=True,
            )
            os.environ[name] = value
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"写入失败：{exc}\n\n"
            "可以手动设置：\n"
            f'  setx {BAIDU_BDUSS_ENV} "<BDUSS>"\n'
            f'  setx {BAIDU_STOKEN_ENV} "<STOKEN>"'
        )
    return True, "已写入用户环境变量"


def clear_baidu_login() -> tuple[bool, str]:
    """清除已保存的登录态。"""
    try:
        for name in (BAIDU_BDUSS_ENV, BAIDU_STOKEN_ENV):
            subprocess.run(["setx", name, ""], check=True, capture_output=True)
            os.environ.pop(name, None)
    except Exception as exc:  # noqa: BLE001
        return False, f"清除失败：{exc}"
    return True, "已清除"


def has_baidu_login() -> bool:
    """当前环境里是否配了完整的登录态。"""
    return bool(os.environ.get(BAIDU_BDUSS_ENV)) and bool(os.environ.get(BAIDU_STOKEN_ENV))
