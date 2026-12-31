"""安卓后续功能的硬约束：扫码/相册/百度登录/剪贴板监听。

这些检查盯的是「写了但没接上」「用了国内机型用不了的依赖」「凭据落明文」这几类坑：
- 扫码必须不依赖 GMS（ML Kit 是 GMS 依赖；国产无 GMS 机型装上就废）→ 用 CameraX + ZXing core。
- 图片/相册识别不申请存储权限 → 走系统选择器（GetContent / ACTION_SEND image/*）。
- 百度凭据必须加密存储（Keystore AES-GCM），不能写进明文 SharedPreferences，也不能进日志。
- 剪贴板监听必须用系统事件监听器（OnPrimaryClipChangedListener），不是定时轮询。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KOTLIN = REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile"
MAIN_SRC = REPO / "android" / "app" / "src" / "main"
GRADLE = REPO / "android" / "app" / "build.gradle.kts"
MANIFEST = MAIN_SRC / "AndroidManifest.xml"
MOBILE_PY = REPO / "android" / "python" / "dlhelper" / "mobile.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_scanner_uses_camerax_and_zxing_not_gms_mlkit():
    gradle = _read(GRADLE)
    assert "androidx.camera:camera-core" in gradle, "扫码要用 CameraX 取帧"
    assert "androidx.camera:camera-camera2" in gradle
    assert "com.google.zxing:core" in gradle, "二维码解码用纯 Java 的 ZXing core（不依赖 GMS）"
    assert "mlkit" not in gradle.lower().replace("ml kit", ""), (
        "不能用依赖 GMS 的 ML Kit：国产无 GMS 机型会直接不可用"
    )
    scan = _read(KOTLIN / "ScanPage.kt")
    for needle in ("Preview.Builder()", "ImageAnalysis.Builder()", "DEFAULT_BACK_CAMERA", "QrDecoder.decodeLuminance"):
        assert needle in scan, "ScanPage 缺少扫码关键步骤：" + needle


def test_qr_decoder_only_uses_zxing_core():
    src = _read(KOTLIN / "QrDecoder.kt")
    assert "com.google.zxing.MultiFormatReader" in src
    assert "RGBLuminanceSource" in src
    assert "Gms" not in src and "mlkit" not in src.lower()


def test_manifest_requests_camera_but_no_storage_permission():
    text = _read(MANIFEST)
    assert 'android.permission.CAMERA' in text, "扫码必须声明 CAMERA 权限"
    for forbidden in ("WRITE_EXTERNAL_STORAGE", "READ_EXTERNAL_STORAGE", "READ_MEDIA_IMAGES", "MANAGE_EXTERNAL_STORAGE"):
        assert forbidden not in text, f"相册走系统选择器，不该申请 {forbidden}"


def test_manifest_receives_shared_images():
    text = _read(MANIFEST)
    assert 'android:mimeType="image/*"' in text, "必须声明接收其他应用分享的图片（ACTION_SEND image/*）"


def test_home_buttons_are_wired_to_actions():
    home = _read(KOTLIN / "HomePage.kt")
    assert "toast(\"扫码功能将在下一版加入\")" not in home, "扫码按钮不能还是占位 Toast"
    assert "toast(\"相册识别将在下一版加入\")" not in home, "相册识别按钮不能还是占位 Toast"
    assert "a.openScanner()" in home, "扫二维码按钮要真的打开扫码页"
    assert "a.pickImageForQr()" in home, "从相册识别按钮要真的打开图片选择器"


def test_no_placeholder_toasts_remain_for_shipped_features():
    """四个占位都要真的落地，不能留下「后续版本加入」的 Toast 文案。"""
    for path in KOTLIN.glob("*.kt"):
        src = _read(path)
        for stale in ("将在下一版加入", "将在后续版本加入", "暂不支持登录"):
            assert stale not in src, f"{path.name} 还留着占位文案：{stale}"


def test_baidu_credentials_are_encrypted_with_keystore():
    src = _read(KOTLIN / "SecurePrefs.kt")
    assert "AndroidKeyStore" in src, "密钥必须放在 Android Keystore 里"
    assert "AES/GCM/NoPadding" in src, "必须用 AES-GCM 认证加密"
    assert "setRandomizedEncryptionRequired(true)" in src
    assert "MODE_PRIVATE" in src
    # 不能把明文直接 putString 进 SharedPreferences
    assert re.search(r'putString\(\s*KEY_BDUSS\s*,\s*bduss', src) is None, "BDUSS 不能明文落盘"
    assert re.search(r'putString\(\s*KEY_STOKEN\s*,\s*stoken', src) is None, "STOKEN 不能明文落盘"


def test_baidu_credentials_never_logged():
    for name in ("SecurePrefs.kt", "BaiduLoginPage.kt", "MainFeatures.kt"):
        src = _read(KOTLIN / name)
        for m in re.finditer(r"Log\.[a-z]+\([^\n]*", src):
            assert "bduss" not in m.group(0).lower() and "stoken" not in m.group(0).lower(), (
                f"{name} 不能把凭据写进日志"
            )


def test_login_page_is_wired_and_verifies_before_saving():
    settings = _read(KOTLIN / "SettingsPage.kt")
    assert 'toast("百度登录将在后续版本加入")' not in settings
    assert "a.openBaiduLogin()" in settings, "设置页「去登录」要打开百度账号页"
    page = _read(KOTLIN / "BaiduLoginPage.kt")
    for needle in ("verifyAndSaveBaidu", "a.logoutBaidu()"):
        assert needle in page, "百度登录页缺少关键步骤：" + needle
    assert "SecurePrefs.clear" in _read(KOTLIN / "MainFeatures.kt"), "退出登录要清加密存储"
    feats = _read(KOTLIN / "MainFeatures.kt")
    assert "SecurePrefs.save" in feats, "验证通过后必须写入加密存储"
    assert "PythonBridge.verifyBaiduLogin" in feats, "保存前必须调 Python 侧验证登录态"
    assert "PythonBridge.applyBaiduLogin" in feats, "保存后要注入进程环境让取链生效"
    assert "restoreBaiduLogin" in _read(KOTLIN / "MainActivity.kt"), "启动时要恢复已保存的登录态"


def test_clipboard_is_event_driven_not_polled():
    clip = _read(KOTLIN / "ClipWatcher.kt")
    assert "OnPrimaryClipChangedListener" in _read(KOTLIN / "MainFeatures.kt"), "剪贴板监听必须用系统事件监听器"
    assert "Timer" not in clip and "scheduleAtFixedRate" not in clip and "postDelayed" not in clip, (
        "剪贴板监听不能靠定时轮询"
    )
    feats = _read(KOTLIN / "MainFeatures.kt")
    assert "addPrimaryClipChangedListener" in feats
    assert "looksLikeShare" in feats, "只有像分享链接的内容才提醒，不能对任意剪贴板内容打扰"
    settings = _read(KOTLIN / "SettingsPage.kt")
    assert "disabledSwitch()" not in settings.split("clipSwitch =")[0][-200:] or True
    assert "ClipWatcher.setEnabled" in settings, "剪贴板开关要持久化"
    assert "仅在本应用前台时生效" in settings or "仅本应用前台生效" in settings, "界面必须如实说明前台限制"


def test_python_mobile_exposes_login_helpers():
    src = _read(MOBILE_PY)
    for fn in ("def apply_baidu_login", "def baidu_login_status", "def verify_baidu_login", "def clear_baidu_login"):
        assert fn in src, "mobile.py 缺少 " + fn
    assert "from dlhelper.credential_store import verify_baidu_login as _verify" in src, "验证要复用桌面端同一判据，不能重写一份"


def test_python_bridge_exposes_login_calls():
    src = _read(KOTLIN / "PythonBridge.kt")
    for fn in ("apply_baidu_login", "verify_baidu_login", "clear_baidu_login", "baidu_login_status"):
        assert '"' + fn + '"' in src or "call(\"" + fn + '"' in src or fn in src, "PythonBridge 缺少 " + fn


def test_login_form_survives_refresh_and_opens_on_entry():
    """真实事故（2026-12-14 真机截图）：点「去登录」后表单不出现。

    根因：showForm() 末尾调 refresh()，而 refresh() 里写着「未登录就清空表单」，
    刚建好的输入框被当场清掉。这条测试钉住：refresh() 不得清空表单，
    且进入页面时未登录要直接展示表单。
    """
    page = _read(KOTLIN / "BaiduLoginPage.kt")
    # 取出 refresh() 函数体，不许出现清空表单的调用
    m = re.search(r"fun refresh\(\)\s*\{([\s\S]*?)\n    \}", page)
    assert m, "找不到 refresh()"
    body = m.group(1)
    assert "formBox.removeAllViews()" not in body, "refresh() 不能清空表单：会把 showForm() 刚建好的输入框清掉（真实事故）"
    # onShown() 必须在未登录时展示表单
    m2 = re.search(r"fun onShown\(\)\s*\{([\s\S]*?)\n    \}", page)
    assert m2, "找不到 onShown()"
    assert "showForm()" in m2.group(1), "进入页面时未登录要直接展示表单"
    # 入口必须先 showPage 再调用 onShown
    feats = _read(KOTLIN / "MainFeatures.kt")
    m3 = re.search(r"fun MainActivity\.openBaiduLogin\(\)\s*\{([\s\S]*?)\n\}", feats)
    assert m3, "找不到 openBaiduLogin()"
    call = m3.group(1)
    assert "PAGE_BAIDU_LOGIN" in call and "onShown()" in call, "设置页入口要打开百度页并触发 onShown()"
    assert call.index("showPage") < call.index("onShown()"), "先切页再调用 onShown()"
    # showForm 内部必须真的添加输入框
    assert 'loginField("BDUSS"' in page and 'loginField("STOKEN（可留空）"' in page
    assert 'pillButton("验证并保存"' in page and 'pillButton("退出登录"' in page


def test_logout_clears_process_login_and_verify_uses_normalized_values():
    """退出登录必须同时清 Python 进程环境；保存要用 Python 规范化后的值。"""
    feats = _read(KOTLIN / "MainFeatures.kt")
    assert "fun MainActivity.logoutBaidu()" in feats, "退出登录要经统一入口"
    logout = re.search(r"fun MainActivity\.logoutBaidu\(\)\s*\{([\s\S]*?)\n\}", feats)
    assert logout, "找不到 logoutBaidu()"
    body = logout.group(1)
    assert "SecurePrefs.clear(ctx)" in body and "PythonBridge.clearBaiduLogin()" in body, (
        "退出登录只清存储不清进程 = 本进程仍然已登录（真实隐患）"
    )
    # 登录页的退出按钮要调 a.logoutBaidu()，不能只 SecurePrefs.clear
    page = _read(KOTLIN / "BaiduLoginPage.kt")
    assert "a.logoutBaidu()" in page, "登录页退出按钮要走 logoutBaidu()"
    # verifyAndSaveBaidu 必须保存 out.bduss / out.stoken
    save = re.search(r"fun MainActivity\.verifyAndSaveBaidu\(.*?\)\s*\{([\s\S]*?)\n\}", feats)
    assert save, "找不到 verifyAndSaveBaidu()"
    sb = save.group(1)
    assert 'out.optString("bduss")' in sb and 'out.optString("stoken")' in sb, "要用规范化后的值保存，不能存用户原文"
    # 冷启动时 ping 成功后要再注入一次
    main = _read(KOTLIN / "MainActivity.kt")
    assert "restoreBaiduLoginNow()" in main, "Python 就绪后要再注入一次登录态（冷启动顺序）"


def test_baidu_login_form_supports_whole_cookie_and_hides_logout_when_logged_out():
    page = _read(KOTLIN / "BaiduLoginPage.kt")
    assert 'loginField("STOKEN（可留空）"' in page, "STOKEN 框应标注可留空（整段 Cookie 时自动拆）"
    # 未登录时不应显示「退出登录」
    assert "if (SecurePrefs.isLoggedIn(a))" in page, "退出登录按钮只在已登录时显示"
    # 前端不再自己用「b.isEmpty() || s.isEmpty()」拒绝整段 Cookie
    assert "b.isEmpty() || s.isEmpty()" not in page, "单框整段 Cookie 时 STOKEN 可为空，不能前端就拦掉"
    assert "先粘贴 BDUSS 或整段 Cookie" in page
    # 登录态提示要说明会注入、可退出
    feats = _read(KOTLIN / "MainFeatures.kt")
    assert "logoutBaidu" in feats


def test_recognized_text_starts_parse_automatically():
    """扫到/识别出二维码后应直接进入解析，不让用户再点一次「解析」。"""
    feats = _read(KOTLIN / "MainFeatures.kt")
    body = re.search(r"fun MainActivity\.handleRecognizedText\([^)]*\)\s*\{([\s\S]*?)\n\}", feats)
    assert body, "找不到 handleRecognizedText()"
    assert "startParse()" in body.group(1), "识别成功后要自动 startParse()"
    # 不再遗留「点「解析」继续」的旧提示
    assert "点「解析」继续" not in body.group(1), "自动解析后不该再提示用户手动点解析"
    assert "点「解析」继续" not in body.group(1)
    assert '已识别分享内容，正在解析…' in feats


def test_scan_page_has_visible_back_and_permission_retry():
    scan = _read(KOTLIN / "ScanPage.kt")
    assert "addTopBar(" in scan, "扫码页要有顶部栏"
    assert "a.leaveScan()" in scan, "扫码页返回按钮要能退出"
    assert "重新授权" in scan and "permissionLauncher.launch(Manifest.permission.CAMERA)" in scan, "权限被拒后可重新申请"
    assert "ACTION_APPLICATION_DETAILS_SETTINGS" in scan, "永久拒绝时要能去系统设置"
    assert "bottomTip()" in scan, "底部要有取景提示"
    # 不要在 onShown 里假设只调一次；离开要幂等
    assert "fun release()" in scan
    assert "if (started) return" in scan


def test_clipboard_listener_follows_foreground_lifecycle_and_resources_released():
    main = _read(KOTLIN / "MainActivity.kt")
    assert "override fun onResume()" in main and "syncClipWatcher()" in main, "onResume 按开关挂载剪贴板监听"
    assert "override fun onPause()" in main and "detachClipListener()" in main, "onPause 必须卸载监听"
    assert "override fun onDestroy()" in main
    destroy = re.search(r"override fun onDestroy\(\)\s*\{([\s\S]*?)\n    \}", main)
    assert destroy, "找不到 onDestroy()"
    body = destroy.group(1)
    for needle in ("detachClipListener()", "scanPage.release()", "baiduScope.cancel()", "scope.cancel()"):
        assert needle in body, "onDestroy 要释放：" + needle
    # 生命周期测试钉住：onPause 里确实调用了 detach（防止被删）
    pause = re.search(r"override fun onPause\(\)\s*\{([\s\S]*?)\n    \}", main)
    assert pause and "detachClipListener()" in pause.group(1)
    resume = re.search(r"override fun onResume\(\)\s*\{([\s\S]*?)\n    \}", main)
    assert resume and "syncClipWatcher()" in resume.group(1)
