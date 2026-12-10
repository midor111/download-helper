# 打包与产物

AGENTS.md 只留结论，这里放细节。改 `dlhelper.spec` 前先读这份。

## 两个入口，体积差很多

| 产物 | 入口 | 体积 | 内容 |
|---|---|---|---|
| `dist/DownloadHelper/DownloadHelper.exe` | `tray_main.py` | ~294MB | 托盘，**含 cv2 / onnxruntime / rapidocr**，OCR 可用 |
| `dist/dl-helper/dl-helper.exe` | `main.py` | ~123MB | 命令行，**刻意裁掉 OCR**（`_CLI_DROP_KEYWORDS`） |

**别拿 CLI 版跑 `doctor` 然后以为打包坏了**：`_CLI_DROP_KEYWORDS` 里有
`cv2` / `onnxruntime` / `rapidocr` / `opencv`，CLI 版 doctor 报 OCR 缺失是**预期行为**。
要验 OCR 请用 `DownloadHelper.exe --doctor`，期望三项全 OK：

```
[OK]   二维码  cv2 5.1.0
[OK]   OCR     onnxruntime 1.32.0
[OK]   下载器  ...\ghd.EXE
```

## 不要在 spec 里删「看着没用」的 DLL

真实事故：`_DROP_BINARY_KEYWORDS` 里加过 `libscipy_openblas`，名字带 scipy 看着像科学计算
残留，**实际是 numpy 的 BLAS 后端**，是 `numpy/_core/_multiarray_umath` 的硬依赖。
删掉后 numpy 起不来，cv2 与 rapidocr 连锁 ImportError，界面报
「未安装 OCR 依赖，No module named 'rapidocr'」——这条报错完全是误导，
rapidocr 一直在包里，坏的是它脚下的 numpy。

```
DLL load failed while importing _multiarray_umath: 找不到指定的模块
```

看到这句就去查 `numpy.libs/` 里有没有 `libscipy_openblas64_*.dll`（19.6MB）。

同理 `onnxruntime/capi` 下的两个 DLL（`onnxruntime.dll` 21.6MB、
`onnxruntime_pybind11_state.pyd` 22.4MB）PyInstaller hook 不会自动收，
spec 里已显式收集。托盘包因此有 294MB，这是 OCR 能用的必要代价，**别去"优化"它**。

## 新增模块必须进 hiddenimports

`dlhelper.spec` 的 `hiddenimports` 是手写清单。**漏了不会报任何错**，只会静默缺少功能
（真实事故：百度三个模块漏了，源码测试全绿，发给用户的 exe 对着百度链接回「分享不存在」）。
`tests/test_packaging.py::TestSpecBundlesBaidu` 会拦住百度相关的遗漏；
新增其他模块时自己记得加，或者补一条同样的测试。

## 交付前必查产物时间

`dist/` 是构建产物，改源码**不会**自动更新它。真实踩坑：dist 里的 exe 是 11-23 构建的，
而百度支持 12-10 才加，结果源码测试全绿、发给用户的 exe 却完全没有百度能力。

```powershell
(Get-ChildItem dist -Recurse -Filter *.exe).LastWriteTime                  # 产物时间
(Get-ChildItem src/dlhelper -Filter *.py | Sort LastWriteTime -Desc)[0]    # 最新源码时间
```

产物早于源码就必须重跑：

```powershell
uv run pyinstaller dlhelper.spec --noconfirm --clean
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
`tests/test_packaging.py::TestCliDescriptionMentionsBaidu` 守着这条。
