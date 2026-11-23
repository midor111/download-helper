# AGENTS.md

给在这个仓库里工作的 agent 的规则。**每条规则都写明由什么拦住**——
表里有规则却没有东西拦住，说明它迟早会被犯。

## 规则表

| 规则 | 由什么拦住 |
|---|---|
| 交差前跑通 \`uv run pytest tests -q\` | 测试套件（131 项）+ CI |
| 界面改动附真实截图 | \`tools/verify/screenshot_ui.py\` → docs/images/ |
| 新增的回归测试必须能抓住对应 bug | \`tools/verify/prove_ui_fixes.py\` |
| 界面必须与 Ghost Downloader 同风格 | \`src/dlhelper/file_row.py\` + \`theme.py\`（唯一实现处） |
| 禁止模态对话框（QMessageBox 等） | \`tests/test_picker.py::test_no_modal_dialog_is_used\` |

## 已修的坑（不要重犯）

### 1. GUI 里不要用模态对话框
\`QMessageBox\` 在无人值守/无头环境会**永久阻塞进程**。曾因此在
\`_accept()\` 里卡死整个程序，pytest 只输出一个点就再无响应。
需要提示就写进界面控件（\`_flash()\`）或走托盘气泡。
**现在有测试扫描源码来拦这条。**

### 2. 按钮文案就是行为契约
「只选筛选结果」曾经只做了「选中可见行」，被过滤掉的文件仍保持勾选。
用户以为只下筛选出的 8 个 mkv，实际连带下了隐藏的 txt/rar。

### 3.  Qt 的托盘图标不支持拖放
\`QSystemTrayIcon\` **没有** \`setAcceptDrops\` 方法。曾直接调用导致
程序启动即崩溃。正确做法是内部挂一个 1x1 透明 \`QWidget\` 接收 drop 事件。

### 4. 别写「定义了但没使用」的类
\`DropTrayIcon\` 曾定义完整却从未实例化，导致拖图功能实际不生效。
**新增类后立刻接线，并补一条断言它在用。**

### 5. 同一个类只能有一份定义
重写文件时若只替换了前一处，文件末尾的旧定义会覆盖新版，
表现为「改了没效果」。改完用 \`grep '^class '\` 确认没有重复。

### 6. blockSignals 会切断状态同步
\`set_checked\` 曾为「避免循环」而阻断信号，结果批量操作后
底部统计和开始按钮状态不更新。中断信号传播前先想清楚谁依赖它。

### 7. 初始化顺序：先填数据再算统计
\`_update_summary()\` 在 list 填充前调用会得到「当前显示 0 个」。
构造函数里在 \`_populate()\` 之后再做统计。

### 8. 新写的测试要证明它能失败
\`tools/verify/prove_ui_fixes.py\` 的做法值得照抄：
注入 bug → 测试必须 FAILED → 恢复 → 必须 PASSED。
判据用 pytest 输出的 passed/failed 计数，**不要用进程退出码**。

### 9. ghd 不去重
同一 URL 提交两次会产生两个任务，文件名变成 \`xx(1).pdf\`。
去重靠 \`downloader.Ledger\`（键为 \`share_key:fid\`）。

### 10. 直链 URL 里没有 filename
不显式传 \`--name\`，下载器会退化成 \`66c6f167....bin\`。

### 11. 装 pyside6-essentials 而不是 pyside6
完整包带 webengine（125MB），本项目用不到，实测容易卡在下载。

### 12. 4 位数字是合法提取码
别把 \`2023\` 当成年份过滤掉。排除规则是「纯数字且长度 > 4」。

### 13. Qt 在 Windows 上进程退出码不可靠
pytest 明确输出 \`131 passed\`，但进程退出码可能是 1 或 0xC0000005。
CI 与验证脚本一律解析输出判定成败。

## 界面规范

视觉语言对齐 Ghost Downloader（Fluent Design），配色取自其真实窗口采样：

| 用途 | 浅色 | 深色 |
|---|---|---|
| 页面背景 | \`#F0F0F0\` | \`#1F1F1F\` |
| 卡片 | \`#FFFFFF\` | \`#2C2C2C\` |
| 主色 | \`#0078D7\` | \`#4CC2FF\` |
| 正文 | \`#1A1A1A\` | \`#F2F2F2\` |

改界面只改 \`theme.py\` 与 \`file_row.py\`，不要在业务代码里散落样式。

## 改解析逻辑前

先读 \`docs/decisions-download-helper.md\`，每条接口行为都标了实测依据（F 编号）。
夸克没有公开文档，结论都来自真实请求。改完用 \`tools/probes/\` 重新验证。

## 目录约定

- \`src/dlhelper/\` 源码
- \`tests/\` 只放离线测试（不联网）
- \`tools/probes/\` 接口行为探针与外部参考采集（需联网）
- \`tools/verify/\` 端到端验证与截图脚本
- \`docs/images/\` 界面截图，交差时附上
