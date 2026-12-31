from __future__ import annotations
import os
import subprocess
BAIDU_BDUSS_ENV = "DLHELPER_BAIDU_BDUSS"
BAIDU_STOKEN_ENV = "DLHELPER_BAIDU_STOKEN"
def verify_baidu_login(bduss: str, stoken: str) -> tuple[bool, str]:
    from dlhelper.baidu import BaiduClient
    try:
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
    try:
        for name in (BAIDU_BDUSS_ENV, BAIDU_STOKEN_ENV):
            subprocess.run(["setx", name, ""], check=True, capture_output=True)
            os.environ.pop(name, None)
    except Exception as exc:  # noqa: BLE001
        return False, f"清除失败：{exc}"
    return True, "已清除"
def has_baidu_login() -> bool:
    return bool(os.environ.get(BAIDU_BDUSS_ENV)) and bool(os.environ.get(BAIDU_STOKEN_ENV))
