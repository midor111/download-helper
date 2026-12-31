# AGENTS.md

六个网盘（夸克 / 百度 / UC / 蓝奏云 / 蓝奏云优享 / 小飞机盘）分享链接
→ Ghost Downloader 下载任务。托盘常驻 + 命令行两套入口；代码按平台分为 `win64/`、`android/`，两端共用的解析层在 `shared/dlhelper/`。

交差前：`uv run pytest win64/tests -q`（或 `uv run pytest -q`；当前以实际输出为准：**593 passed**；部分环境有 4 skipped）。
判据用 passed/failed 计数，**不要用进程退出码**（Qt 在 Windows 上不可靠）；
数字漂移时以实际输出为准并顺手改这一行。

## 规则表（细节都在对应测试里）

| 规则 | 由什么拦住 |
|---|---|
| 禁止模态对话框 | `test_picker.py::test_no_modal_dialog_is_used` + `test_image_recognition.py::TestWindowImageButton` |
| 图片识别真的出结果（二维码优先 + OCR 兜底） | `test_image_recognition.py::TestImageExtractUsesQr` |
| 打包后 OCR 真能用（doctor 当场生成一张码再解它） | `win64/tests/test_doctor.py` + `release.yml` |
| tesserocr 调用加锁 | `ocr.py::_lock()` |
| 点击后立刻有状态、识别在后台跑 | `test_image_recognition.py::TestTrayImagePathIsAsyncAndReports` |
| 托盘下载链路真能跑通；解析与下载共用 stoken | `test_tray_download_path.py` |
| 状态提示不能撒谎 | `test_status_honesty.py` |
| 界面改动要真渲染截图核对 | `win64/tools/verify/screenshot_*.py`；`test_login_panel.py::TestPanelLayoutIsUsable` |
| 用户能看到的入口做在主窗口上 | `test_login_panel.py::TestMainWindowEntry` |
| 图标真的接上 | `test_icon.py` |
| 新增模块进 spec 的 hiddenimports | `test_packaging.py::TestSpecBundlesBaidu` |
| `--help` 覆盖网盘；产物无旧 Qt 大件 | `test_packaging.py::TestCliDescriptionMentionsBaidu` / `TestBuiltArtifactsAreClean` |
| 依赖方向单向（core←ports←app←adapters/ui/cli/infra） | `test_layering.py` |
| 新网盘链接只被一个网盘认领；Provider 实现端口全部成员；CLI 认新网盘 | `test_netdisks.py` / `test_provider_ports.py` / `test_cli_routing.py` |
| 单文件 ≤20KB | `.git/hooks/pre-commit` + `test_android_project_rules.py`（安卓源）|
| 安卓桥接报文与 GD 协议一致 | `test_android_bridge_protocol.py` + `test_android_kotlin_parity.py` |
| APK 里真有 Python 源码；dist 与 build 产物同一份；新类在包里 | `test_android_packaging.py` |
| 安卓权限最小化：INTERNET+CAMERA+REQUEST_INSTALL_PACKAGES，无存储权限；扫码不依赖 GMS | `test_android_features.py` + `test_android_records_update.py` |
| 安卓已解析/队列记录可删可清且互不影响；应用内更新校验版本、可信源与 SHA-256、系统安装确认 | `test_android_records_update.py` + `android/jvm_test.ps1` |
| 百度凭据 Keystore 加密、不落明文/日志 | `test_android_features.py::test_baidu_credentials_are_encrypted_with_keystore` |
| 回归测试先证明会失败（注入 bug → FAILED → 恢复 → PASSED） | `win64/tools/verify/prove_*.py` |

## 这个项目特有的坑（详细记录见 docs/）

- **线程**：Qt 控件只能在主线程；后台要碰界面走 `TrayApp.after()` / 信号+队列，
  不要 `QMetaObject.invokeMethod(...Q_ARG(object, func))`。超过 100ms 的活不进 TaskRunner。
- **图片**：用户输入常是「一张只有二维码的截图」。`extract_from_image` 先 `qr.py`（zxing-cpp）再退 `ocr.py`，
  两条都失败要给可读原因；别把顺序反过来。选图不用 `QFileDialog`（会像界面死掉），走 `picker.ImagePicker`。
- **夸克**：`fid_token` 与 `stoken` 同会话绑定，跨阶段要带 stoken（否则 41020）；4 位数字提取码不能当年份过滤。
- **百度**：`/share/wxlist` 少一个 query 就 9019，且完全不带 Cookie 也 9019（先 `_ensure_anon_cookie()`）；
  ≥50MB 走「转存 + filemetas」（读 `docs/decisions-baidu-transfer.md`）。
- **新网盘**：AES 密钥两层、蓝奏云反爬是 HTTP 200+HTML、路径只有一层、`ilanzou.com` 含 `lanzou.com`、
  优享与飞机盘共用基类不复制；细节见 `docs/decisions-netdisks.md`。
- **界面**：高度别写死（用 `max(380, sizeHint().height())`）；提示单独占一行；
  改动一律跑 `win64/tools/verify/screenshot_*.py` 看图——断言全绿只有截图看得出来。
- **状态提示**：读 `runner.busy`，订阅 started/finished/failed，定时器兜底；失败必须带原因。
- **打包**：`excludes` 对 DLL 无效，必须走 `_prune()` 关键字表；OCR 栈已换为 zxing-cpp+tesserocr
  （rapidocr/cv2/onnxruntime 不再引入）；新模块漏 hiddenimports 不报错只缺功能；交付前比对产物时间。详见 `docs/packaging.md`。
- **安卓**：`chaquopy.sourceSets` 的 `srcDir` 必须用仓库根绝对路径（相对路径会指到不存在的 android/src）；
  构建用 PowerShell 7（`pwsh -File android/build_apk.ps1`）；每次构建会自动同步 `dist-android/`，两处哈希必须一致；
  Chaquopy 资产由 `android/prune_python_assets.py` 挂在 Gradle 生成任务 `doLast` 上裁剪，不要直接改 `build/python/assets`；
  设计 token/组件只在 `ViewKit.kt`/`Widgets.kt`；单文件 ≤20KB。状态见 `docs/android-status.md`。

## 改代码前

- 改解析逻辑：先读 `win64/docs/decisions-quark.md` / `decisions-baidu.md` / `decisions-netdisks.md`，改完用 `win64/tools/probes/` 复验。
- 写新函数/新规则前：先搜项目里有没有现成的，不要重复定义。
- 提交被 pre-commit 拒了：照报错把文件按功能拆开再提交。
- 新增回归测试：必须证明它会失败（注入 bug → FAILED → 恢复 → PASSED）。

## 目录

- `shared/dlhelper/` 两端共用核心（分层见 `win64/docs/architecture.md`）：`core/` `ports/` `adapters/netdisk/` `app/` 与共享顶层模块（`quark.py` `baidu*.py` `extract.py` `ocr.py` `qr.py` `models.py` `errors.py` `credential_store.py`）。
- `win64/dlhelper/` Windows 端真实实现：`ui/`（Qt 主窗口/勾选器/托盘/登录/主题）、`adapters/download/`（ghd 与调度）、`infra/`（config/task_runner/single_instance/console_bridge）、`cli/`（命令行入口包）、`app/flow.py`（Windows 组合根）。顶层旧名模块是兼容别名。
- `win64/` 下的 `tray_main.py`、`main.py`、`dlhelper.spec`、`assets/`、`tests/`、`tools/`、`docs/` 为 Windows 入口、打包配置、资源、离线测试、探针与文档。
- `android/` 手机版（Kotlin + Chaquopy）；`android/python/dlhelper/mobile.py` 是 Python 桥接入口；`android/app/build.gradle.kts` 挂载 `shared/` 与 `android/python/` 两个包根，不复制解析层。
- `tools/release/` 两端共用的版本规则与安卓更新清单工具（Gradle、CI 与测试调用）；根 `README.md`、`pyproject.toml`、`uv.lock`、`.github/` 保留在仓库根。

改图标跑 `win64/tools/make_icon.py`，不要手改 png。