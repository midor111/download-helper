# 贡献指南

## 开发环境

```powershell
git clone https://github.com/midor111/download-helper.git
cd download-helper
uv sync
uv pip install -e .
uv pip install pytest
```

可选依赖：

```powershell
uv pip install pyside6-essentials        # 图形界面
uv pip install zxing-cpp tesserocr qrcode Pillow  # 图片识别（二维码 + OCR 兜底）
uv pip install pyinstaller               # 打包
```

## 跑测试

```powershell
uv run pytest win64/tests -q
```

图形界面测试需要无头模式：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
uv run pytest win64/tests/test_picker.py -q
```

## 改解析逻辑前先看这里

`win64/docs/decisions-quark.md` 与 `win64/docs/decisions-baidu.md` 记录每条接口行为的实测依据（F 编号）。
夸克没有公开文档，结论都来自真实请求。改 `quark.py` 前先读，
改完用下面的探针重新验证。

## 验证脚本

| 脚本 | 作用 |
|---|---|
| `win64/tools/probes/probe_quark.py` | 单条分享的完整解析流程 |
| `win64/tools/probes/probe_paging.py` | 分页上限与翻页行为 |
| `win64/tools/probes/check_ttl.py` | 直链有效期解析 |
| `win64/tools/verify/verify_m1.py` | 直链真实可下载（联网） |
| `win64/tools/verify/verify_ocr.py` | OCR 端到端（联网无需，本地跑） |

## 几个容易踩的坑

统一记在 [`AGENTS.md`](AGENTS.md) 与 `win64/docs/` 下对应文档，
只维护那一份。其中多数已被测试拦住，改动前先跑一遍测试更省事。

## 提交约定

- 提交信息用中文或英文均可，说清改了什么、为什么。
- 涉及接口行为的改动，同步更新对应的 `win64/docs/decisions-*.md`。
- 新增功能请带测试。
