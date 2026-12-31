# 打包与产物

AGENTS.md 只留结论，这里放细节。改 `win64/dlhelper.spec` 前先读这份。

## 两个入口，体积差很多

| 产物 | 入口 | 内容 |
|---|---|---|
| `dist/DownloadHelper/DownloadHelper.exe` | `tray_main.py` | 托盘，**含 zxing-cpp + tesserocr OCR**，二维码/OCR 可用 |
| `dist/dl-helper/dl-helper.exe` | `main.py` | 命令行，**刻意裁掉 OCR**（`_CLI_DROP_KEYWORDS`） |

**别拿 CLI 版跑 `doctor` 然后以为打包坏了**：`_CLI_DROP_KEYWORDS` 里裁掉了
OCR 依赖，CLI 版 doctor 报 OCR 缺失是**预期行为**。要验 OCR 请用
`DownloadHelper.exe --doctor`，二维码项会**当场生成一张码再解它**。

## OCR 栈换过：别再引入 cv2 / onnxruntime / rapidocr / numpy

2026-12-11 从 `rapidocr+cv2+onnxruntime`（约 270MB）换成 `zxing-cpp+tesserocr`（约 154MB）。
用户的原话是「我只需要识别二维码，对 OCR 要求不高」，二维码是主路径、OCR 只是兜底。
历史决策与逐项实测（含 `tesserocr.libs` 里 28 个 DLL 一个都删不掉）见
`docs/decisions-packaging.md`。`release.yml` 的「校验产物」步骤会检查产物里不许残留旧 OCR 栈。

## 新增模块必须进 hiddenimports

`win64/dlhelper.spec` 的 `hiddenimports` 是手写清单。**漏了不会报任何错**，只会静默缺少功能
（真实事故：百度三个模块漏了，源码测试全绿，发给用户的 exe 对着百度链接回「分享不存在」）。
`win64/tests/test_packaging.py::TestSpecBundlesBaidu` 会拦住百度相关的遗漏；
新增其他模块时自己记得加，或者补一条同样的测试。

## 交付前必查产物时间

`dist/` 是构建产物，改源码**不会**自动更新它。真实踩坑：dist 里的 exe 是 11-23 构建的，
而百度支持 12-10 才加，结果源码测试全绿、发给用户的 exe 却完全没有百度能力。

```powershell
(Get-ChildItem dist -Recurse -Filter *.exe).LastWriteTime                  # 产物时间
(Get-ChildItem shared/dlhelper,win64/dlhelper -Recurse -Filter *.py | Sort LastWriteTime -Desc)[0]    # 最新源码时间
```

产物早于源码就必须重跑：

```powershell
uv run pyinstaller win64/dlhelper.spec --noconfirm --clean
```

发版时这条已经自动化：`release.yml` 的「校验产物」步骤直接跑产物验百度能力，
不过就 exit 1 拦住发布。

## 验证产物**真的**带百度

别只 grep 字符串，PYZ 里是压缩的：

```powershell
& dist/dl-helper/dl-helper.exe ls "https://pan.baidu.com/s/1xxxx"
# 期望：报 errtype=mis_105（百度专用字段），而不是「分享不存在」

& dist/dl-helper/dl-helper.exe --help
# 描述应是「夸克 / 百度网盘分享解析 Quark / Baidu」
```

`--help` 里那个 ASCII 的 `Quark / Baidu` 不是装饰：CI runner 默认代码页不是 UTF-8，
中文会按 GBK 解码成乱码（已实测），所以 `release.yml` 的自检只能认 ASCII 标识。
`win64/tests/test_packaging.py::TestCliDescriptionMentionsBaidu` 守着这条。
