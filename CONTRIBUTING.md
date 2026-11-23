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
uv pip install rapidocr-onnxruntime      # 图片识别
uv pip install pyinstaller               # 打包
```

## 跑测试

```powershell
uv run pytest tests -q
```

图形界面测试需要无头模式：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
uv run pytest tests/test_picker.py -q
```

## 改解析逻辑前先看这里

`docs/decisions-download-helper.md` 里记录了每一条接口行为的**实测依据**（F 编号）。
夸克的接口没有公开文档，结论都来自真实请求验证。改 `quark.py` 之前请先读，
并用 `tools/probes/` 里的脚本重新验证。

## 验证脚本

| 脚本 | 作用 |
|---|---|
| `tools/probes/probe_quark.py` | 单条分享的完整解析流程 |
| `tools/probes/probe_paging.py` | 分页上限与翻页行为 |
| `tools/probes/check_ttl.py` | 直链有效期解析 |
| `tools/verify/verify_m1.py` | 直链真实可下载（联网） |
| `tools/verify/verify_ocr.py` | OCR 端到端（联网无需，本地跑） |

## 几个容易踩的坑

1. **不要用模态对话框**。托盘程序常无人值守，`QMessageBox` 会永久阻塞进程。
   需要提示就写进界面控件或走托盘气泡。
2. **ghd 不会去重**。同一个 URL 提交两次会产生两个任务，文件名还会变成 `xx(1).pdf`。
   去重靠 `downloader.Ledger`。
3. **直链 URL 里没有 filename**。不显式传 `--name`，下载器会退化成
   `66c6f167....bin` 这种名字。
4. **装 pyside6-essentials 而不是 pyside6**。完整包带 webengine（125MB），
   本项目用不到，实测容易卡在下载。
5. **4 位数字是合法提取码**。别把 `2023` 当成年份过滤掉。

## 提交约定

- 提交信息用中文或英文均可，说清改了什么、为什么。
- 涉及接口行为的改动，同步更新 `docs/decisions-download-helper.md`。
- 新增功能请带测试。
