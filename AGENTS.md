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

### 13. 耗时工作必须在后台线程
托盘的 `share_detected` 曾直接调用 `_handle_share_interactive`，
而它会轮询下载任务到结束（可能几小时）。实测 2 秒阻塞期间，
100ms 定时器只触发 1 次（正常约 20 次）——界面完全卡死。
**任何可能超过 100ms 的操作都要走 `TaskRunner`。**

### 14. 退出要清理资源
只调 `app.quit()` 不会关闭线程池，非守护线程会让进程挂住不退。
`TrayApp._on_quit()` 负责停定时器、关线程池、清缓存。

### 15. 测试不要碰用户真实目录
曾把临时路径写进真实的 `~/.dlhelper/ui.json`，污染用户配置并让测试互相干扰。
配置路径一律读 `DLHELPER_HOME` 环境变量，测试指向临时目录。

### 16. 「记住上次设置」要接全线
`TrayApp.folder` 原来只从构造参数赋值，界面里改的目录不会回传，
下完一次又用回旧目录。新增设置项时，确认「读 → 用 → 写回」三处都接上。

### 17. 新增模块要同步打包配置
`dlhelper.spec` 的 `hiddenimports` 是手写清单，新增模块后不补就会打出缺模块的 exe。
**改完代码重新打包并试运行一次。**

### 18. Qt 控件只能在主线程创建和 exec
第二轮为修「界面卡死」，把 `_handle_share_interactive` 整体丢进后台线程，
而它内部会 `QApplication.instance() + FilePickerDialog.exec()`。
实测后台 exec() 报：
```
QObject::startTimer: current thread's event dispatcher has already been destroyed
```
打包后的 Qt 会直接崩进程且不抛 Python 异常 —— 表现为「点了就闪退」。

**正确划分**：网络/子进程在后台；一切 Qt 控件在主线程。
需要弹窗时，用 `app.after(callback)` 把控制权交回主线程。

### 19. 不要用 Q_ARG(object) 传 Python 函数
`QMetaObject.invokeMethod(..., Q_ARG(object, func))` 会抛
`Unable to find a QMetaType for "object"`，异常被吞后回调静默丢失。
正确做法：自定义一个 Qt 信号，跨线程 `emit()` 时自动排队到接收者线程。

### 20. 托盘程序必须有一个可见的主窗口
只用 `QSystemTrayIcon` 时，用户双击 exe 只会看到通知区多个小图标，
会以为程序没启动。启动时调用 `show_main_window()`；
关闭窗口应 `event.ignore() + hide()` 收进托盘，而不是退出。

### 21. 要防多实例
重复双击会起多个进程：抢托盘图标、复制一次触发两次下载。
用命名互斥量（`single_instance.InstanceLock`）挡住，
第二个实例改写信号文件让已有实例把窗口唤到前台。

### 22. Qt 在 Windows 上进程退出码不可靠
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