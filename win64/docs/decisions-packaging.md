# 打包与体积：决策记录

> 本文记录 2026-12-11 /grill 讨论的**打包与体积**结论。
> 代码分层那部分拆到了 `docs/decisions-architecture.md`。
> 每条 F 编号是实测事实，每条 D 编号是已确定的决策（含理由）。

## 〇、先纠正一个错误结论

初轮判断「cv2 那 86MB 只为解二维码，换 zxing-cpp 一天省 86MB」是**错的**。

实测依据：

```
$ uv run python -c "import rapidocr_onnxruntime, sys; print('cv2' in sys.modules)"
True

rapidocr_onnxruntime METADATA:
  Requires-Dist: opencv-python>=4.5.1.48
  Requires-Dist: numpy<3.0.0,>=1.19.5
  Requires-Dist: Shapely, pyclipper, onnxruntime, Pillow, PyYAML, six, tqdm
```

→ cv2 是 **OCR 的硬依赖**，不是二维码的。只把二维码换成 zxing-cpp，一字节都省不下来。
→ 要砍 cv2，必须先换掉 OCR 引擎。这是两个不同的决策，不能混为一谈。


## 一、体积相关的事实（F）

### F1. 体积构成（dist/DownloadHelper/_internal，实测 2026-12-11）

| 组件 | 体积 | 归属 |
|---|---|---|
| `cv2/cv2.pyd` | **86.3 MB** | OCR（rapidocr 强依赖）|
| `onnxruntime/` | **44.1 MB** | OCR 推理 |
| `numpy.libs/` + `numpy/` | **26.3 MB** | OCR（numpy 2.5.5）|
| `rapidocr_onnxruntime/models` | **15.4 MB** | OCR 模型（PP-OCRv4 det+rec）|
| `PIL/` | 12.9 MB | OCR（Pillow）|
| `Shapely.libs` + `shapely` + `pyclipper` | 4.1 MB | OCR（几何后处理）|
| **OCR 栈小计** | **189.1 MB** | |
| `PySide6/` | **73.6 MB** | 界面 |
| 其余（Python 运行时、基础 DLL）| ~23 MB | |

- `dist/DownloadHelper` = 293.6 MB（exe 7.8 + _internal 285.9）
- `dist/dl-helper` = 123.1 MB（exe 7.8 + _internal 115.4）
- 两个 zip 合计约 417 MB，其中 Python 运行时 + Qt 是**重复的两份**

### F2. spec 的 excludes 对 DLL 无效（已确认的 bug）

`dlhelper.spec` 第 93-132 行 excludes 了 `QtQuick/QtQml/QtPdf/QtOpenGL`，
但产物里这些 DLL 全部存在：

```
Qt6Quick.dll 6.44 / Qt6Qml.dll 5.14 / Qt6Pdf.dll 4.41 / Qt6OpenGL.dll 1.90
Qt6QmlModels.dll 0.97 / Qt6VirtualKeyboard.dll 0.40 / Qt6QmlMeta.dll 0.15
translations/ 99 个 .qm 共 6.7 MB（其中 qtbase_zh* 只有 0.26 MB）
```

原因：`excludes` 只作用于 **Python 模块导入**，这些是 `QtWidgets.pyd` 的二进制依赖，
PyInstaller 按 DLL 依赖图无条件收集。**真正该用的是 `_prune()` 的二进制关键字表**
—— 但 `_prune(a_tray)` 的关键字表里只有 opencv_ffmpeg/opengl32sw/vulkan/d3dcompiler，没有 Qt。

可裁剪：Qt DLL **21.2 MB** + translations **6.4 MB** = **27.6 MB**。

### F3. 启动耗时不是代码问题

```
dl-helper.exe --help  第 1 次: 15040 ms
                      第 2 次: 175 ms
                      第 3 次: 185 ms
```

15 秒只出现在构建后首次运行（Windows Defender 扫描新解压的 DLL + 文件缓存冷）。
第二次起 175ms。**换 Rust 对这个数字的改善用户不可感知。**

单项 import 成本（源码侧）：`onnxruntime` 960ms / `cv2` 145ms / `numpy` 123ms / `httpx` 820ms(cum)。
`ocr.py` 已做延迟加载，所以 OCR 栈不进入启动路径。


### F5/F6. 候选替代方案（决策前的调研，结论见 P6）

- QR：`zxing-cpp` 3.2.2 wheel **1.19 MB**，纯 C++，无需 cv2；
  `pyzbar` 0.78 MB 但依赖系统 libzbar DLL 且已停更 → **选 zxing-cpp**
- OCR：`winrt`（~2 MB，需系统语言包）、`tesserocr`（22.1 MB + tessdata）、
  移除 OCR（违反 AGENTS.md 规则）→ **实测后选 tesserocr**

## 二、体积相关的决策（D）

### D1. 先做 Python 重构，Rust 推迟到有实测瓶颈之后
结论：**不重写 Rust**。按 A 方案（纯 Python 重构 + 打包修正）执行；B 方案（核心层抽 Rust via PyO3）
仅在 A 完成后、且某个模块被实测证明是瓶颈时才考虑。C 方案（全 Rust 重写 GUI）不采用。

理由：三条诉求里没有一条是「Python 太慢」。实测启动瓶颈在打包与 Defender，不在语言；
性能瓶颈在网络（网盘接口 RTT）。274 个测试是最贵资产，Rust 重写会毁掉大半。
Rust 换来的是强类型边界，但那是**架构问题**，用 Protocol/分层就能解决，不必换语言。


### D2. 四个「乱」全部处理，但优先级不同
用户确认「四个都要」，按性价比排序执行：

| # | 乱象 | 处理 | 预期收益 |
|---|---|---|---|
| 1 | 垃圾文件（Qt 泄漏 + 99 个 .qm）| 修 spec 的 `_prune` | **-27.6 MB** |
| 2 | 两个包重复 | 托盘包增加 `--cli`（保留轻量 CLI 包）| 见 D4 |
| 3 | 源码无分层 | Ports & Adapters 重构（见 `decisions-architecture.md`）| 消除 4 处反向依赖/环 |
| 4 | `_internal` 平铺 | **不做** | PyInstaller 硬约束，改造成本高于收益 |

第 4 项是伪需求——用户不打开 `_internal`，且 onedir 的平铺结构
需要动 bootloader 的 sys.path，风险远大于收益。

### D4. 让托盘包具备完整 CLI 能力（实际没有删掉第二个 exe）
原计划：只发 `DownloadHelper.exe`，命令行走 `DownloadHelper.exe --cli <子命令>`。
用户也选了「合并」。

**实际做到的**：`--cli` 分发完整可用（两个网盘分支 + doctor 都验证过），
但**没有删掉 `dl-helper` 入口与它的 zip**。最终 release 仍发布两个 zip：

| 包 | 体积 | 用途 |
|---|---|---|
| `DownloadHelper-0.6.0-win64.zip` | 156.6 MB | 托盘 + `--cli` |
| `dl-helper-0.6.0-win64.zip` | 91.9 MB | 轻量命令行（命令行用户不必下 156 MB）|

理由（为什么保留）：`--cli` 方案在 F9 里被推翻过一次——`console=False`
的 GUI 子系统进程，父进程根本不等待，输出与提示符错位。
最终改成 `console=True` + 托盘 detach 才可用。这一步消耗了原计划的
「删掉第二个 exe」的时间，而保留轻量 CLI 包对用户反而更省下载。

**记录在这里是为了不把「合并」误记成「只发一个包」**。

### D5. 测试约束：317 passed 是护栏，passed 数不得下降
结论：重构期间允许调整测试的**内部调用方式**（如 import 路径、类名），但
`uv run pytest tests -q` 的 passed 数必须保持不降（重构后 348 passed）。

理由：用户选择「按建议来」。这是 A 方案能快速推进的唯一保障，也是判断重构是否走歪的唯一客观信号。

### D6. 产物内容断言进 CI
结论：在 `win64/tests/test_packaging.py` 增加产物检查，并在 `release.yml` 的「校验产物」步骤断言：

- `_internal` 中**不得出现** `Qt6Quick/Qt6Qml/Qt6Pdf/Qt6OpenGL/Qt6Qml*`
- `_internal/PySide6/translations` 只保留 `qtbase_zh*`（或整体移除）
- 若 OCR 已替换，`_internal` 中不得出现 `cv2`、`onnxruntime`
- 反向断言：OCR 能力必须真能跑（不能只查「模块在不在」，要实际识别一张图）

理由：27.6 MB 垃圾能活到今天，唯一原因是**没有任何 CI 步骤检查产物内容**。
`release.yml` 只检查了 `icon.ico` 存在和 `--help` 里有 `Baidu`。
不补这条，今天修完下个月还会漏回来。此条应同时写入 `AGENTS.md` 规则表。


## 三、四个开关的最终裁决（2026-12-11）

### D7. OCR：Windows OCR 实测失败，否决（对应 Q-A）
结论：**Windows OCR 不可用，不采用**。保留 rapidocr。186 MB 无法通过这条路线砍掉。

实测过程（2026-12-11，`winrt-Windows.Media.Ocr` 4!10.0.28000.2957）：

- ✅ 系统已装 `zh-Hans-CN` 语言包，Python 侧可调通，**速度极快**（23~145 ms vs rapidocr 1600~2850 ms）
- ❌ **URL 必然识别错误**：`abc123` 被识别成 `abcl23`（数字 1 → 小写 l）。
  1x/2x/3x/4x 四种缩放全部失败，无一例外。
- ❌ 中文被拆成偏旁部首：`分享链接` → `彡享钅连扌妾`，`文件` → `文亻牛`，`合计` → `合讠十`
- ❌ 拉丁字母混淆：`BDUSS` → `8DLlSS`，`GB` → `G8`，`COOKIE` → `Cookie` 位置错乱

放大 2 倍能修好拉丁串（`30.74GB` 和文件名正确），但修不好 URL 里的 `1→l`，也修不好中文。

→ 判据：这个工具的输入是「分享截图」，**链接错一个字符整条流程就废**。
   速度再快 30 倍也不能用。

理由：实测数据说话。原本的收益预期（-186 MB）不成立，P4 取消。

### D7.1 → 最终走了 tesserocr 路线
当时的预估是净省 135 MB；实测结果是 **-115.5 MB**（见 F12）。
差别在于 `tesserocr.libs` 有 55 MB 而不是预估的 22 MB（F11）。

### D8. （已被 F9 推翻）AttachConsole 方案
> `console=False` 下父进程根本不等待；最终方案见 F9.1。保留此条记录排除过程。

当时的结论：`console=False` 的 `DownloadHelper.exe`，`--cli` 子命令时
「重定向优先 + AttachConsole 兜底 + 临时文件最后兜底」。
实测（见 F7）证明「先 AttachConsole」会**破坏已有的重定向**。

### F7. AttachConsole 的实测边界（4 个最小探针 exe）

```
# 场景 A：stdout 重定向到文件，先 AttachConsole 再写 CONOUT$
direct_stdout=ok    → "DIRECT_STDOUT_MARKER" 出现在文件里 ✅
attach=1            → AttachConsole 返回成功
conout=ok           → CONOUT$ 打开成功
                    → 但 "CONOUT_MARKER" 没出现在文件里 ❌

# 场景 B：无重定向，从 cmd 调用
attach=1 / WriteConsoleA=1 written=20 / 光标 0,0 → 0,1
                    → 但父控制台看不到 ❌
```

结论：AttachConsole 会先 `FreeConsole` 掉已继承的句柄（重定向目标丢失）；
手动 `FreeConsole` 后再 attach 会让 windowed 进程**直接崩溃**。**禁止调用它**。

### F9. **F7 的整个方向是错的**：GUI 子系统下 cmd/PowerShell 根本不等待

用户实测截图暴露了 F7 方案的根本缺陷：

```
PS ...> ./DownloadHelper.exe --cli --help
PS ...> usage: dl-helper [-h] {ls,link,get,...}
        ^^^^^^^ 提示符已经返回了，输出才到
```

根因（PE 头实测）：`console=False` → Subsystem=2 (GUI)，
`console=True` → Subsystem=3 (Console)。
**Windows 的 cmd/PowerShell 不等待 GUI 子系统进程**——父进程立刻打印下一个
提示符，子进程随后把输出写进同一个控制台，于是错位。

这不是 AttachConsole 能解决的，是**子系统语义**。F7 里「attach 成功、光标移动」
的观测都是真的，但父进程根本没在等。

### F9.1 正确方案：console 子系统 + 托盘按需 detach

实测两条关键数据：

```
# CLI 模式：PowerShell 确实等待了，输出有序（耗时 1338 ms）
# 托盘模式：hidden → FreeConsole=1 → console_after=0
#           → QApplication created OK → window shown → clean exit
```

→ **console=True 完全可行**：
- CLI 模式什么都不用做，父进程正常等待、正常收输出
- 托盘模式 `ShowWindow(SW_HIDE)` + `FreeConsole()` 脱离，
  顺序必须是先隐藏再脱离（反了会闪一下），且必须在 **Qt 初始化之前**
- 代价：双击时可能闪一下控制台窗口（SW_HIDE 已尽量压掉）

→ **F7 的 AttachConsole 方案整体废弃**，`console_bridge` 重写为
`detach_console_for_gui()` + `cli_ready()`。测试改为断言
「spec 里必须是 console=True」「代码里不许再出现 AttachConsole」。

### F9.2 用户终端复验通过（2026-12-11）

用户在自己的 PowerShell 里跑 `./DownloadHelper.exe --cli --help`，截图确认：

```
PS ...> ./DownloadHelper.exe --cli --help
usage: dl-helper [-h] {ls,link,get,pick,tray,login,doctor} ...
夸克 / 百度网盘分享解析 Quark / Baidu（列文件树 / 取直链）
...（完整帮助）...
PS ...> _                        ← 提示符在输出之后，顺序正确
```

对比修复前的同一命令：

```
PS ...> ./DownloadHelper.exe --cli --help
PS ...> usage: dl-helper [-h] ...      ← 提示符先返回，输出后到，挤在一行
```

→ **console 子系统方案确认有效**，P2 闭环。

遗留观察项：双击启动时是否闪控制台窗口。用户未报告异常，
若后续有人反馈明显闪烁，备选方案是退回两个 exe（托盘 windowed + CLI console），
代价是发布矩阵回到两份、多带 153MB 重复运行时。

### F8. 现状 `DownloadHelper.exe` 不认识任何 CLI 参数

实测：`DownloadHelper.exe --cli --help` 会**直接启动托盘并阻塞**（没有控制台输出，
进程一直挂着）。`tray_main.main()` 只认 `--doctor` 和 `--login`，其余一律进托盘分支。

→ 合并前必须先在 `tray_main.main()` 加参数分发：`--cli` 时转交 `dlhelper.cli.main()`。

### D9. 确认不上 Rust（对应 Q-C）
结论：**D1 维持不变，不重写 Rust**。
理由：用户明确「我自己长期偶尔维护」。单人长期维护的项目，Rust 的编译工具链、
交叉编译、CI 复杂度是净负担；274 个测试是唯一护栏，重写会毁掉大半。
架构问题用 Protocol + 分层解决，不必换语言。

### D10. 允许拆分 baidu.py（对应 Q-D）
结论：`baidu.py`（20203 B，已超 20KB）拆成 `adapters/netdisk/baidu/` 子包：
`client.py` / `transfer.py` / `parse.py`。同步更新 `win64/tests/test_baidu.py` 的 monkeypatch 目标。
理由：用户同意。不拆则永远违反 20KB 约定，且该文件是百度链路的核心，继续膨胀会失控。


## 五、P1 / P2 / P6 执行结果

### P1：修 spec 的 Qt 泄漏（2026-12-11）

| 项 | 改动 | 结果 |
|---|---|---|
| Qt DLL 裁剪 | `_DROP_BINARY_KEYWORDS` 增加 qt6quick/qt6qml/qt6pdf/qt6virtualkeyboard | `_internal/PySide6` 73.6 → **49.5 MB** |
| 翻译裁剪 | `_prune()` 增加 datas 过滤，只留 `qtbase_zh*` | 99 个 .qm → **2 个** |
| 产物断言 | `win64/tests/test_packaging.py` 新增 3 个 class | 注入前实测 FAILED，能抓住现存垃圾 |

```
DownloadHelper  293.6 MB → 269.6 MB   (-24.0 MB, -8.2%)
dl-helper       123.1 MB → 116.3 MB   (-6.8 MB)
```

比预期（-27.6 MB）少 3.6 MB，因为 `Qt6OpenGL.dll`(1.9MB) 刻意保留——
Qt6Gui 的软件渲染路径可能用到它，删了有黑屏风险。

#### 顺带修掉的一个真实缺陷（测试污染系统）

跑测试时发现 `test_baidu.py::test_anon_cookie_is_fetched_not_bduss` 失败，
排查后确认**与本次改动无关**，是一个存在已久的测试缺陷：

- `win64/tests/test_login.py:82` 的 `test_no_eoferror_when_stdin_is_not_tty` 传了
  `bduss="fakebduss"`，走完成功路径后调用 `save_baidu_login()`
- 后者执行 `subprocess.run(["setx", "DLHELPER_BAIDU_BDUSS", "fakebduss"])`
  —— **真的写进了注册表的用户级环境变量**
- 后果：跑一次测试，开发机的百度登录态就被永久改成 `fakebduss`；
  症状出现在另一个文件里（匿名 Cookie 用例），清临时目录也修不好

修复：`test_login.py` 加 autouse fixture 拦 `subprocess.run` 与
`credential_store.save_baidu_login`；新增 `TestLoginNeverWritesRealEnvironment`。
细节见两个文件各自的 docstring。

prove-it：注入 bug → FAILED，报错精确指出 `setx ... realtest_bduss`；恢复后 PASSED。

### P2：合并单包 + --cli（2026-12-11）

| 项 | 文件 | 说明 |
|---|---|---|
| 控制台桥接 | `win64/dlhelper/console_bridge.py`（新建）| 重定向优先，三级兜底 |
| `--cli` 分发 | `tray_main.py` | 最先判断，剥掉前缀后交给 `cli.main()` |
| 测试 | `win64/tests/test_console_bridge.py`（新建）| 7 个用例锁住 F7 的三条结论 |

#### 输出桥接的三级顺序

```
1. stdout 已重定向（管道/文件）  → 直接写，绝不 AttachConsole
2. 有真实父控制台               → AttachConsole + CONOUT$
3. 都没有（双击启动带 --cli）    → 写 %TEMP%\dlhelper_cli_<pid>.log 并提示路径
```

prove-it：改回「无条件先 attach」→ `TestRedirectTakesPriority` FAILED；恢复后 PASSED。

#### 第二次踩坑：测试不能指望环境干净

修完 setx 污染后测试**仍然失败**——因为开发机 shell 里**本来就带着**
`DLHELPER_BAIDU_BDUSS=fakebduss`（上次 `setx` 的注册表残留，新终端都继承）。

→ 修法不是「再清一次」，而是新增 `tests/conftest.py` 全局隔离。
细节见该文件 docstring。验证：**故意注入 `polluted_value` 再跑全量，331 passed。**

### P6：OCR 栈整体替换（2026-12-11）

#### 用户的一句话改变了判断

> 「我这个图片其实只需要识别二维码，对 OCR 要求不高」

这句话把 OCR 从「主路径」降成「兜底」。之前否决 Windows OCR 的理由
（URL 识别错、中文拆偏旁）依然成立，但**它不适用于 tesserocr**——
tesserocr 的 URL 识别是对的，只是中文长句会串行，而中文长句不参与决策。

### F10. 三条实测结论

**1. zxing-cpp 完全替代 cv2，且更快**

```
图片                        zxing-cpp    cv2
深色背景+白卡 300x270         12.6 ms    8.8 ms
缩小版 180x162（模拟压缩）     1.3 ms    4.6 ms
原始二维码 256x256            1.5 ms    6.3 ms
```

小图上快 3~4 倍。**缩小到 180×162 仍能解出**（用户截图在聊天窗里就是被压过的）。

**2. tesserocr 的 URL 识别正确，中文是短板**

```
AUTO          URL完整=True   https://pan.quark.cn/s/abc123def456  ✅
SINGLE_BLOCK  URL完整=True   ✅
SPARSE_TEXT   URL完整=True   ✅

提取码：2023   -> '提取码: 2023'    ✅
密码：x7k2     -> '密码: x7k2'      ✅
共10个文件·合计30.74GB -> '合计 3074GB'  ❌ 小数点丢失（不参与决策）
```

关键：`abc123` 里的数字 `1` 不会被认成 `l`——这正是 Windows OCR 的死穴。

**3. tesserocr 的 PyTessBaseAPI 不是线程安全的**

实测崩溃：`Windows fatal exception: access violation`，
pytest 只留下这一行，没有 Python 异常栈。
触发场景是托盘在 `TaskRunner` 后台线程调 OCR，与主线程撞上。

→ `ocr.py` 必须加锁，且 `SetImage` + `GetUTF8Text` 要在**同一把锁**里完成
（中间被插进来换图会串图）。

### F11. tesserocr 的体积真相

wheels 只有 22MB，但解出来的 `tesserocr.libs` 是 **55MB**：

```
31.58 MB  icudt78.dll      ← ICU 完整数据包
 6.87 MB  libcrypto-3-x64.dll
 2.79 MB  tesseract55.dll
 2.60 MB  icuuc78.dll
 2.59 MB  leptonica.dll
 ... 共 28 个 DLL
```

**逐项隔离测试过：28 个 DLL 一个都删不掉**。
删 `icudt78` 后 `LoadLibrary(tesseract55.dll)` 直接失败
（实测：`Could not find module ...`）。

→ 这 31.58MB 是硬成本，无法通过裁剪规避。

### F12. 最终体积

```
                     改前        改后        变化
DownloadHelper     269.6 MB    154.1 MB    -115.5 MB (-43%)
dl-helper          116.3 MB     89.3 MB     -27.0 MB
```

移除 cv2(86.3) + onnxruntime(44.1) + numpy(26.3) + rapidocr(15.4)，
加入 tesserocr.libs(55.0) + tessdata(6.3) + zxing-cpp(1.8)。

### F13. 踩到的三个坑

1. **旧依赖仍在 venv 里**：只改 `pyproject.toml` 不够，`uv pip uninstall`
   真的卸掉 opencv/onnxruntime/rapidocr/shapely/pyclipper，
   否则 PyInstaller 照样收集（实测第一版产物仍是 182.9MB，numpy 26MB 还在）。
2. **numpy 是 pytest 的 dev 依赖**：即使运行时零引用，也会被打进包。
   → spec 的 `excludes` 显式排除 `numpy`。
3. **CLI 包一度涨到 175.4MB**：新栈（tesserocr 55MB）被收进了 CLI 版。
   → `_CLI_DROP_KEYWORDS` 补 `tesserocr/tesseract55/icudt/icuuc/leptonica/zxingcpp`。

### D11. doctor 改成「真的解一张码」

原来的自检查 `win64/tests/assets/qr_quark.png`——但打包后 `tests/` 不在包内，
doctor 永远报「无夹具，未做实测解码」，**等于没验证**。

→ 改成当场用 `qrcode` 生成一张，再走 `decode_qr_texts` 解它：

```
[OK]   二维码  zxing-cpp ?（实测解出 https://pan.quark.cn/s/selfcheck）
```

这才符合 `AGENTS.md` 的规则「打包后 OCR 必须真能用（不是模块在就算）」。

### F14. 用户真机端到端验证通过（2026-12-11 17:04）

打包后的 exe 上实测，两条都过：

1. `--cli doctor` 三项全 OK，二维码那行显示「**实测解出**」而非「模块在」
2. 托盘「从图片识别…」选真实分享截图 → 解析出 `461684cceb53`，
   勾选窗口正确列出 **Stellaris 5 个文件 · 合计 18.44GB**

→ **二维码主路径 + OCR 兜底的新栈在真机上可用**，P6 闭环。

