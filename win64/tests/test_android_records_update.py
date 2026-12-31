"""安卓新增功能回归：最近解析/队列记录删除 + 应用内更新。

这些测试守住用户能感知的行为和发布链，而不是只查源码存在：
- 记录数据规则（去重/单条删除/清空隔离/ID 不复用/上限）用真 JVM 测试跑；
- 更新器版本解析、可信源、SHA-256、截断与签名边界用 JVM 测试跑；
- 这里补充 Android 接线、权限、发布版本与工作流发布物的约束。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from tools.release import android_manifest, android_version

KOTLIN = REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile"
MAIN = REPO / "android" / "app" / "src" / "main"
RELEASE_WORKFLOW = REPO / ".github" / "workflows" / "release.yml"
GRADLE = REPO / "android" / "app" / "build.gradle.kts"
JVM_RUNNER = REPO / "android" / "jvm_test.ps1"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# —— 记录删除接线（Android 侧非模态，不碰其它数据） ——

# —— 更新器核心（真 JVM 测试，而不是静态查字符串） ——

def test_jvm_test_sources_cover_records_and_update_behaviors():
    tests = REPO / "android" / "app" / "src" / "test" / "java" / "io" / "github" / "downloadhelper" / "mobile"
    update = _read(tests / "UpdateCoreTest.kt")
    local = _read(tests / "LocalRecordsTest.kt")
    http = _read(tests / "UpdateHttpTest.kt")
    assert "deleteOneRecentKeepsOtherItemsAndOrder" in local
    assert "deleteQueueOneKeepsOtherStatesDetailsAndSurvivors" in local
    assert "queueIdsKeepIncreasingAfterDeleteAndAppendCapsAtFifty" in local
    assert "legacyFallbackOnlyAllowsKnownHistoricalTagsAndNeverInventsRevisionVersionCodes" in update
    assert "untrustedDownloadAndRedirectTargetsAreRejected" in update
    assert "downloaderDropsTamperedOrTruncatedBody" in update
    assert "fetchLatestReadsAllAssetPagesAndReturnsAvailable" in http


def test_pure_jvm_update_and_records_tests_pass_when_runner_is_available():
    """真实跑 Kotlin/JUnit 行为测试；本机没有缓存依赖时跳过并说明。"""
    if not JVM_RUNNER.is_file():
        pytest.fail("缺少 JVM 测试运行器 android/jvm_test.ps1")
    if shutil.which("pwsh") is None:
        pytest.skip("本机没有 PowerShell 7")
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(JVM_RUNNER)],
        cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    out = (result.stdout or "") + (result.stderr or "")
    if "缺少测试依赖" in out or "缺少本地 Gradle 缓存依赖" in out or "No such file" in out and "kotlin-compiler" in out:
        pytest.skip("本机未缓存离线 JVM 测试依赖")
    assert "OK (27 tests)" in out and result.returncode == 0, out[-3000:]


def test_update_ui_is_wired_to_settings_and_has_no_modal_dialogs():
    settings = _read(KOTLIN / "SettingsPage.kt")
    assert "UpdateCard(a)" in settings or "UpdateCard(this" in settings or "updateCard" in settings
    assert "updateCard.root" in settings
    ui = _read(KOTLIN / "UpdateUi.kt")
    core = _read(KOTLIN / "UpdateCore.kt")
    for forbidden in ("AlertDialog", "Dialog(", "ProgressDialog", "Builder().setMessage"):
        assert forbidden not in ui and forbidden not in core, f"更新流程不得引入模态对话框：{forbidden}"
    assert "SystemClock.sleep" not in ui and "scheduleAtFixedRate" not in ui
    assert "state is State.Checking && pendingCheck != null" in ui, "切页恢复只可收拢检查结果，不能把下载中的状态改回旧检查结果"


def test_deleting_records_is_wired_through_ui_and_storage_without_confirm_dialogs():
    home = _read(KOTLIN / "HomePage.kt")
    queue = _read(KOTLIN / "QueuePage.kt")
    actions = _read(KOTLIN / "RecordActions.kt")
    store = _read(KOTLIN / "LocalStore.kt")
    for label in ("确认删除", "确认清空", "清空"):
        assert label in home or label in queue
    assert "deleteRecentRecord" in home and "clearRecentHistory" in home
    assert "deleteQueueRecord" in queue and "clearQueueHistory" in queue
    for forbidden in ("AlertDialog", "AlertDialog.Builder", "android.app.Dialog"):
        assert forbidden not in home and forbidden not in queue
    # 用户动作必须落到持久化；不能只改内存。
    for fn in ("deleteRecentRecord", "clearRecentHistory", "deleteQueueRecord", "clearQueueHistory"):
        assert "fun MainActivity." + fn in actions
    assert "LocalStore.deleteRecent" in actions and "LocalStore.clearRecent" in actions
    assert "LocalStore.deleteQueue" in actions and "LocalStore.clearQueue" in actions
    # 清空队列不能清掉最近解析，反之亦然；只移除各自的 key。
    clear_recent = re.search(r"fun clearRecent\(.*?\n    \}", store, re.S).group(0)
    clear_queue = re.search(r"fun clearQueue\(.*?\n    \}", store, re.S).group(0)
    assert ".remove(RECENT)" in clear_recent and "QUEUE" not in clear_recent
    assert ".remove(QUEUE)" in clear_queue and "RECENT" not in clear_queue
    assert "未提交" not in actions and "取消 GD" not in _read(KOTLIN / "RecordActions.kt")


def test_install_permission_is_minimal_and_fileprovider_scoped():
    manifest = _read(MAIN / "AndroidManifest.xml")
    for p in ("REQUEST_INSTALL_PACKAGES", "INTERNET", "CAMERA"):
        assert f"android.permission.{p}" in manifest
    for forbidden in ("WRITE_EXTERNAL_STORAGE", "READ_EXTERNAL_STORAGE", "READ_MEDIA_IMAGES", "REQUEST_DELETE_PACKAGES", "android.permission.INSTALL_PACKAGES"):
        # INSTALL_PACKAGES 是系统签名权限，普通应用不能申请；只允许带 REQUEST_ 前缀的安装确认权限。
        assert forbidden not in manifest, f"更新器不应申请额外权限：{forbidden}"
    assert 'android:exported="false"' in manifest and 'android:resource="@xml/update_paths"' in manifest
    paths = _read(MAIN / "res" / "xml" / "update_paths.xml")
    assert '<cache-path name="updates" path="updates/"' in paths
    assert "external-path" not in paths and "files-path" not in paths and "root-path" not in paths
    installer = _read(KOTLIN / "UpdateInstaller.kt")
    assert 'Intent(Intent.ACTION_VIEW)' in installer
    assert 'application/vnd.android.package-archive' in installer
    assert 'FLAG_GRANT_READ_URI_PERMISSION' in installer and 'FLAG_ACTIVITY_NEW_TASK' in installer
    assert 'canRequestPackageInstalls' in installer and 'Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES' in installer
    assert 'GET_SIGNING_CERTIFICATES' in installer and 'GET_SIGNATURES' in installer, "Android 8.x 必须用旧签名 API 读取安装包信息"
    assert 'PackageInstaller' not in installer, "不得使用静默安装；必须交系统安装器确认"


def test_update_signing_and_download_checks_are_enforced_in_source():
    core = _read(KOTLIN / "UpdateCore.kt")
    http = _read(KOTLIN / "UpdateHttp.kt")
    ui = _read(KOTLIN / "UpdateUi.kt")
    for needle in ("SHA-256", "api.github.com", "midor111/download-helper", "releases/latest"):
        assert needle in core or needle in http
    assert "trailing" not in http and "X509TrustManager" not in http, "不能关闭 TLS 校验"
    assert "MessageDigest.getInstance(\"SHA-256\")" in http
    assert "written > release.sizeBytes" in http and "written != release.sizeBytes" in http
    assert "actual != release.sha256" in http
    assert "renameTo(finalFile)" in http and ".part" in http
    assert "isTrustedAssetRedirect" in http and "not allowRedirects" not in http
    assert "UpdateInstaller.canInstallSamePackage" in ui and "UpdateInstaller.canRequestPackageInstalls" in ui
    assert "SIGNATURE_MISMATCH" in ui and "SIGNATURE_MISMATCH" in core


def test_release_version_and_manifest_rules():
    assert android_version.version_code(0, 8, 0, 4) == 800004
    assert android_version.version_code(0, 8, 0, 5) > android_version.version_code(0, 8, 0, 4)
    assert android_version.version_code(0, 9, 0, 0) > android_version.version_code(0, 8, 999, 99)
    with pytest.raises(ValueError): android_version.version_code(0, 1000, 0, 0)
    with pytest.raises(ValueError): android_version.validate_against_existing(["v0.8.0-android.4"], 800004, "v0.8.0-android.4")
    # 未来若把轮次回退（低于现有历史最大值）必须被挡住。
    with pytest.raises(ValueError): android_version.validate_against_existing(["v0.7.0-android.9"], 3, "v0.7.0-android.2")
    code, name, tag = android_version.planned_release()
    assert code == 800005 and name == "0.8.0" and tag == "v0.8.2"
    gradle = _read(GRADLE)
    assert "android_version.py" in gradle, "Gradle 必须从同一份版本规则读取 versionCode/versionName"
    assert "recordReleaseEvidence" not in gradle, "清单不得由 Gradle 另写一份：统一由 android_manifest.py 生成"
    assert "versionCode = packagedVersionCode" in gradle and "versionName = packagedVersionName" in gradle


def test_windows_portable_release_is_independent_of_android_revision(tmp_path, capsys):
    """Windows 包用独立版本和 portable 名称；安卓版本变化不应改写 Windows 版本，反之亦然。"""
    existing = ["v0.7.0", "v0.7.0-android.3", "v0.8.0-android.4"]
    code, name, tag = android_version.planned_release()
    assert (code, name, tag) == (800005, "0.8.0", "v0.8.2")
    android_version.validate_against_existing(existing, code, tag)
    assert android_version.main(["--windows-version"]) == 0
    assert capsys.readouterr().out.strip() == (REPO / "pyproject.toml").read_text(encoding="utf-8").split('version = "', 1)[1].split('"', 1)[0] == tag.removeprefix("v")
    wf = _read(RELEASE_WORKFLOW)
    assert "android_version.py --check-existing" in wf and "--github-output \"$GITHUB_OUTPUT\"" in wf
    assert "windowsVersion: ${{ steps.version.outputs.windowsVersion }}" in wf
    assert "windowsVersion={WINDOWS_VERSION}" in (REPO / "tools" / "release" / "android_version.py").read_text(encoding="utf-8")
    version_outputs = tmp_path / "github-output.txt"
    tag_file = tmp_path / "existing.txt"
    tag_file.write_text("\n".join(existing) + "\n", encoding="utf-8")
    assert android_version.main(["--check-existing", str(tag_file), "--github-output", str(version_outputs)]) == 0
    outputs = dict(line.split("=", 1) for line in version_outputs.read_text(encoding="utf-8").splitlines())
    assert outputs == {"versionCode": "800005", "versionName": "0.8.0", "tag": "v0.8.2", "windowsVersion": "0.8.2"}
    # Windows 版本独立于安卓修订号；改 Windows 版本不会改安卓版本码，反之亦然。
    assert not tag.endswith(f"-android.{android_version.BASE_ANDROID_REVISION}")
    android_version.WINDOWS_VERSION = "0.9.0"
    try:
        assert android_version.planned_release() == (800005, "0.8.0", "v0.9.0")
    finally:
        android_version.WINDOWS_VERSION = "0.8.2"
    packaging = wf.split("- name: 压缩发布包", 1)[1].split("- name: 上传构建产物", 1)[0]
    assert "needs.build-apk.outputs.windowsVersion" in packaging and "github.ref_name" not in packaging
    assert 'out/DownloadHelper-$ver-win64-portable.zip' in packaging and 'out/dl-helper-$ver-win64-portable.zip' in packaging
    assert 'win64.zip' not in packaging
    publish = wf.split("uses: softprops/action-gh-release@v2", 1)[1].split("body: |", 1)[0]
    assert 'name: "v${{ needs.build-apk.outputs.windowsVersion }}"' in publish
    files = re.search(r"files:\s*\|\s*\n((?:\s+out/[^\n]+\n?)+)", publish).group(1).splitlines()
    assert [x.strip() for x in files] == [
        "out/DownloadHelper-${{ env.VERSION }}-win64-portable.zip",
        "out/dl-helper-${{ env.VERSION }}-win64-portable.zip",
        "out/DLHelper-android-arm64-debug.apk",
        "out/android-update.json",
    ], "发布资产必须精确匹配本次 portable 命名、安卓固定 APK 与更新清单"
    # 实际运行 --check-existing：新 Windows tag 可以发布；重复 tag 与不够新的安卓构建被拒绝。
    tags = tmp_path / "tags.txt"
    tags.write_text("\n".join(existing) + "\n", encoding="utf-8")
    assert android_version.main(["--check-existing", str(tags)]) == 0
    code_before = code
    android_version.BASE_ANDROID_REVISION -= 1
    try:
        next_code, next_name, next_tag = android_version.planned_release()
        assert next_code < code_before and next_name == name and next_tag == tag
        assert android_version.main(["--check-existing", str(tags)]) != 0
        next_output = tmp_path / "rejected-output.txt"
        assert android_version.main(["--check-existing", str(tags), "--github-output", str(next_output)]) != 0
        assert not next_output.exists(), "校验失败不能写 GitHub 输出"
    finally:
        android_version.BASE_ANDROID_REVISION += 1
        android_version.WINDOWS_VERSION = "0.8.2"
    # 只改 Windows 版本也不得覆盖已发布的 tag。
    tags.write_text("\n".join(existing + [tag]) + "\n", encoding="utf-8")
    assert android_version.main(["--check-existing", str(tags)]) != 0


def test_manifest_generator_roundtrip_and_tamper_detection(tmp_path):
    apk = tmp_path / "DLHelper.apk"
    apk.write_bytes(b"fake-apk-bytes" * 10)
    data = android_manifest.build_manifest(apk, "io.github.downloadhelper.mobile", 800004, "0.8.0")
    assert data["schema"] == 1 and data["versionCode"] == 800004 and len(data["sha256"]) == 64
    mf = tmp_path / "android-update.json"
    rc = android_manifest.main(["generate", "--apk", str(apk), "--out", str(mf), "--version-code", "800004", "--version-name", "0.8.0"])
    assert rc == 0 and json.loads(mf.read_text(encoding="utf-8")) == data
    assert android_manifest.main(["verify", "--manifest", str(mf), "--apk", str(apk), "--version-code", "800004", "--version-name", "0.8.0"]) == 0
    # 同长度、不同内容：只有摘要比较能发现；若摘要校验被删掉，这个用例必须变红。
    original = apk.read_bytes()
    apk.write_bytes(b"X" + original[1:])
    assert apk.stat().st_size == data["size"] and apk.read_bytes() != original
    rc_bad = android_manifest.main(["verify", "--manifest", str(mf), "--apk", str(apk)])
    assert rc_bad == 1, "同大小但字节被篡改，清单校验必须失败"
    with pytest.raises(ValueError, match="摘要"):
        android_manifest.verify_manifest(mf, apk)
    assert android_manifest.main(["verify", "--manifest", str(mf), "--apk", str(tmp_path / "missing.apk")]) == 1


def test_release_workflow_publishes_signed_apk_with_matching_manifest():
    wf = _read(RELEASE_WORKFLOW)
    # 固定签名用于连续版本可覆盖安装：密钥只从 Secrets 注入，缺失就失败，不能悄悄退回随机 debug 证书。
    for secret in ("DLHELPER_ANDROID_KEYSTORE_BASE64", "DLHELPER_ANDROID_KEYSTORE_PASSWORD", "DLHELPER_ANDROID_KEY_ALIAS", "DLHELPER_ANDROID_KEY_PASSWORD"):
        assert f"secrets.{secret}" in wf, f"发布工作流缺少签名 Secret 引用：{secret}"
    assert "GITHUB_OUTPUT" not in wf or "github-output" in wf
    assert "echo $KEYSTORE" not in wf and "echo \"$KEYSTORE\"" not in wf
    assert "android_version.py --check-existing" in wf
    assert "android_manifest.py generate" in wf and "android_manifest.py verify" in wf
    release_action = wf[wf.index("uses: softprops/action-gh-release@v2"):]
    files_match = re.search(r"files:\s*\|\s*\n((?:\s+out/[^\n]+\n?)+)", release_action)
    assert files_match, "softprops 发布步骤缺少 files 资产列表"
    files_lines = [line.strip() for line in files_match.group(1).splitlines() if line.strip()]
    assert "out/DLHelper-android-arm64-debug.apk" in files_lines and "out/android-update.json" in files_lines, f"发布资产缺 APK 或更新清单：{files_lines}"
    assert "assembleDebug" in wf and "gradle --no-daemon --console=plain assembleDebug" in wf
    assert "out/DLHelper-android-arm64-debug.apk" in wf
    assert "cp out/android-update.json" not in wf, "发布前不要改名或复制清单"
    assert "DLHELPER_ANDROID_KEYSTORE=\"$RUNNER_TEMP" in wf
    assert "release.p12" not in wf and "release.jks" in wf
    # 用户看到的发布说明必须与固定签名一致，不能把正式包描述成 debug 签名。
    body = wf.split("body: |")[-1]
    assert "这是 **debug 签名**" not in body, "release.yml 不得把正式 APK 描述为 debug 签名"
    assert "固定发布签名" in body and "android-update.json" in body, "Release 说明必须标明固定签名并指向更新清单"


def test_apk_contains_new_update_and_delete_classes_when_built():
    apk = REPO / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if not apk.exists():
        pytest.skip("还没有构建 APK（先跑 android/build_apk.ps1）")
    with zipfile.ZipFile(apk) as z:
        dex = b"".join(z.read(n) for n in z.namelist() if n.endswith(".dex")).decode("latin1")
    for cls in ("UpdateCore", "UpdateHttp", "UpdateInstaller", "UpdateUi", "UpdateCard", "LocalRecords", "LocalStore", "RecordActions"):
        assert cls in dex, f"APK 里缺少新类 {cls}"
    with zipfile.ZipFile(apk) as z:
        manifest_entries = [n for n in z.namelist() if n == "resources.arsc"]
    assert manifest_entries


def test_shipped_apk_has_minimal_new_permission_and_expected_installer_dex():
    apk = REPO / "dist-android" / "DLHelper-0.8.0-arm64.apk"
    if not apk.exists():
        pytest.skip("还没有分发包")
    aapt = REPO / "android-sdk" / "build-tools" / "35.0.0" / "aapt2.exe"
    if not aapt.is_file():
        pytest.skip("本机没有 Android build-tools 的 aapt2")
    result = subprocess.run([str(aapt), "dump", "badging", str(apk)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert result.returncode == 0, result.stderr
    badging = result.stdout
    assert "name='io.github.downloadhelper.mobile'" in badging
    assert "versionCode='800005'" in badging and "versionName='0.8.0'" in badging
    # 迁移后 Android 只打包 shared 解析层 + mobile 桥入口，不再带 Windows 专属下载适配。
    if "versionCode='800005'" in badging:
        with zipfile.ZipFile(apk) as z:
            imy = z.read("assets/chaquopy/app.imy")
        with zipfile.ZipFile(__import__("io").BytesIO(imy)) as z:
            names = set(z.namelist())
        assert "dlhelper/mobile.pyc" in names, "新版 APK 必须包含 Android Python 桥入口"
        assert "dlhelper/quark.pyc" in names and "dlhelper/adapters/netdisk/uc.pyc" in names, "新版 APK 必须包含共享解析层"
        assert "dlhelper/ghd.pyc" not in names, "ghd 是 Windows 专属下载适配，不应再打进 APK"
    declared = set(re.findall(r"uses-permission: name='([^']+)'", badging))
    assert "android.permission.INTERNET" in declared
    assert "android.permission.CAMERA" in declared
    assert "android.permission.REQUEST_INSTALL_PACKAGES" in declared
    for forbidden in ("android.permission.WRITE_EXTERNAL_STORAGE", "android.permission.READ_EXTERNAL_STORAGE", "android.permission.READ_MEDIA_IMAGES", "android.permission.INSTALL_PACKAGES", "android.permission.REQUEST_DELETE_PACKAGES"):
        assert forbidden not in declared, f"分发 APK 含了不应申请的权限：{forbidden}"
