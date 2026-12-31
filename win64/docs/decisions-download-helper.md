# 决策与实测记录

本目录的记录分成三份，按问题去读，不要整份读：

| 文件 | 内容 |
|---|---|
| `decisions-quark.md` | 夸克解析链路、会话绑定、直链时效等实测（F1~F20）|
| `decisions-baidu.md` | 百度解析链路、免登录边界、转存与大文件限制（F21~F50）|
| `decisions-packaging.md` | 打包体积构成、spec 泄漏、OCR 换栈（F1~F3/F5~F14）|
| `decisions-architecture.md` | 分层重构、反向依赖、分层守卫（F4 / D3）|
| `architecture.md` | 代码结构与模块职责 |

改动解析逻辑前：先读对应那份的 F 编号结论，再用 `tools/probes/` 复验。
