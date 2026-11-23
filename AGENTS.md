# AGENTS.md

给在这个仓库里工作的 agent 的规则。**每条规则都写明由什么拦住**——
表里有规则却没有东西拦住，说明它迟早会被犯。

## 规则表

| 规则 | 由什么拦住 |
|---|---|
| 交差前跑通 \`uv run pytest tests -q\` | 测试套件（112 项）+ CI |
| 界面改动附真实截图 | \`tools/verify/screenshot_ui.py\` 产出 docs/images/ |
| 新增的回归测试必须能抓住对应 bug | \`tools/verify/prove_test_catches_bug.py\` |
| 禁止模态对话框（QMessageBox 等） | 见下方「已修的坑」，目前靠人看 |

## 已修的坑（不要重犯）

### 1. GUI 里不要用模态对话框
\`QMessageBox\` 在无人值守/无头环境会**永久阻塞进程**。曾因此在
\`_accept()\` 里卡死整个程序，pytest 只输出一个点就再无响应。
需要提示就写进界面控件（\`_flash()\`）或走托盘气泡。

### 2. 按钮文案就是行为契约
「只选当前筛选结果」曾经只做了「选中可见行」，被过滤掉的文件仍保持勾选。
用户以为只下 8 个 mkv，实际连带下了隐藏的 txt/rar。
**新增按钮时先问：文案承诺了什么，代码是否真的做到了。**

### 3. 新写的测试要证明它能失败
\`tools/verify/prove_test_catches_bug.py\` 的做法值得照抄：
把 bug 注入回去 → 测试必须 FAILED → 恢复 → 必须 PASSED。
从没失败过的测试等于没写。注意：用 PowerShell 正则改 Python 代码
容易「看起来改了实际没改」，改用 Python 脚本做替换并加 assert 确认。

### 4. ghd 不去重
同一 URL 提交两次会产生两个任务，文件名变成 \`xx(1).pdf\`。
去重靠 \`downloader.Ledger\`（键为 \`share_key:fid\`）。

### 5. 直链 URL 里没有 filename
不显式传 \`--name\`，下载器会退化成 \`66c6f167....bin\`。

### 6. 装 pyside6-essentials 而不是 pyside6
完整包带 webengine（125MB），本项目用不到，实测容易卡在下载。

### 7. 4 位数字是合法提取码
别把 \`2023\` 当成年份过滤掉。排除规则是「纯数字且长度 > 4」。

### 8. Qt 在 offscreen 下退出码非零
pytest 明确输出 \`112 passed\`，但进程退出码可能是 1 或 0xC0000409。
CI 里用解析输出判定成败，不要直接依赖退出码。

## 改解析逻辑前

先读 \`docs/decisions-download-helper.md\`，每条接口行为都标了实测依据（F 编号）。
夸克没有公开文档，结论都来自真实请求。改完用 \`tools/probes/\` 重新验证。

## 目录约定

- \`src/dlhelper/\` 源码
- \`tests/\` 只放离线测试（不联网）
- \`tools/probes/\` 接口行为探针（需联网）
- \`tools/verify/\` 端到端验证与截图脚本
- \`docs/images/\` 界面截图，交差时附上
