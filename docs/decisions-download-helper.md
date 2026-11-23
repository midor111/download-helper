# decisions-download-helper

> 决策记录根据 /grill 分轮讨论中的结论逐条追加，每条也包括理由；未确定的事项集中列在最后一节。
> 最近更新：2026-11-23

## 一、已核实的事实（不是假设）

### F1. Ghost Downloader 有完整 CLI
`E:\Application\Downloadtools\Ghost Downloader\bin\ghd.exe`
- 子命令：`add` / `wait` / `tasks` / `task` / `pause` / `start` / `remove` / `probe`
- 输出：stdout 单行 JSON，成功 `{"result": ...}`，失败 `{"error":{"code","message"}}`
- 退出码：0 成功 / 1 操作失败 / 2 用法错误
- 支持 `--select 0,3`（只下指定文件）与 `--folder`（指定目录）
- 未运行时自动后台拉起
→ 结论：流程第 5 步「推送进下载器」可以 100% 自动化，无需操作 GUI。

### F2. 解析站有正式 JSON API
- `GET /json/parser?url={分享链接}&pwd={密码}` → 直链 JSON（网页「下载链接」框就是它的渲染结果）
- `GET /json/getFileList?url=&pwd=` → 文件夹分享的文件列表
- `GET /parser?url=&pwd=` → 302 直接跳转下载
→ 结论：流程第 3、4 步也不需要爬网页，直接调 API。

### F3. 夸克大文件必须带账号 Cookie
README 原文：不超过 10MiB 可走原解析；更大的文件仅在会员接口确认**未过期 SVIP/VIP** 时使用该账号直链。
→ 3.8G 的 rar 无法用公共无认证接口解析，必须注入用户自己的夸克 Cookie。

### F4. 直链有效期极短
截图实测：`createTime` 12:10:06 → `expires` 12:16:40，约 **4 分钟**。
→ 「解析 → 推送下载」必须秒级串联；3.8G 文件能否在 token 过期后继续下载，是尚未验证的风险点。

## 二、已确定的决策

### D1. 拷打强度：细问
理由：用户选择「细问」。流程中存在两个硬约束（会员 Cookie、直链 4 分钟），且第 1、2 步的自动化会引入账号级操作，需要检查隐含假设而不是只补缺口。

### D2. 保留决策记录
理由：用户选择「要」。架构、Cookie 管理、失效重试等决策点较多，且涉及会反复回看的取舍。

### D3. 目标形态：一键全自动
用户明确选择「全都想一键搞定：给个链接，剩下的自己跑完」。
→ 由此推导出 G2：第 1 步（转存）、第 2 步（生成分享链接）也必须自动完成，需要调用夸克网盘的网页 API，而不是绕开它。
→ 这也意味着程序要持有用户账号凭证，属于账号级自动化，容错、限流、隐私都要单独设计。

## 三、尚未确定的问题
见文末「待定问题」清单。
### D4. 优先走原始链接，转存降级为兜底
结论：解析输入优先是「别人给的原始夸克分享链接」；只有在原始链接解析不通时，才走「转存到自己网盘 → 生成新分享链接」的老路。
理由：用户明确说「有原始的链接会更好」。转存是成本最高的一步：它占用 10G 配额、产生账号侧写入、还要多一次生成分享链接的账号操作。能省则省。
待验证：原始链接为什么在目前的手动流程里没被直接解析 —— 这是第二轮要问清的前提。

### D5. 空间受限 → 流水线而非批处理
结论：因为免费账号只有 10G，程序必须是「逐个文件搬运」的流水线：转存一个（或一批装得下的）→ 解析直链 → 推送下载 → 确认下载完成 → 删除以腾空间 → 下一个。
理由：用户明确说明不开会员、只有 10G、需要手动分文件下载。这意味着架构上必须有「磁盘标量 = 远端剩余空间」的容量调度，不能一次性转存整个资源包。
风险：单个文件超过 10G 时这条路走不通，需要单独确认是否存在。

### D6. 图片里的链接要能识别
结论：输入通道要支持图片，从图片中提取夸克分享链接（含提取码）。
理由：用户说「有的是图片」。常见形态是资源站介绍图、聊天截图里印着链接和提取码。
待确认：是用程序 OCR 自动提取，还是你自己看图后手动粘贴 —— 两者工作量差别很大。

## 三、尚未确定的问题
1. 原始分享链接能否被解析站直接解析（无 Cookie、大文件）？用户目前为何要转存？
2. 数据规模：单个文件最大多大？是否有超过 10G 的单文件？
3. 图片里的链接如何进入程序：OCR 还是手动粘贴？
4. 程序形态：本地 GUI / CLI / 托盘常驻 / 浏览器扩展？
5. 夸克 Cookie（会员）的来源与保存方式？
6. 直链 4 分钟过期时，长下载会不会中断？断点续传如何保证？
### F5. 夸克分享解析的真实调用链（读源码得出）
`QkTool.java` 解析一条分享链接：
1. `POST https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token` → 拿 `stoken`
2. `GET  .../share/sharepage/detail?pwd_id=&stoken=&pdir_fid=0&_size=50` → 文件列表（含 `fid`、`share_fid_token`、`size`）
3. `POST .../file/download` body `{fids,fids_token,pwd_id,stoken}` → `download_url` 直链
- 全程只用**分享方文件**的 fid，不涉及本人网盘 → **原始链接是可以直接解析的**，第 1、2 步在多数情况下可以删掉。
- 目录列表只取 `_page=1&_size=50`，超过 50 个文件不翻页（我们要自己补翻页）。

### F6. 大文件的判定与三条分支
`QuarkFamilyDownloadPolicy.java`：
- 阈值 `NORMAL_PARSE_MAX_BYTES = 10 * 1024 * 1024`（10MiB，等于阈值仍走普通解析）。
- 大于 10MiB 时先查会员：`GET /1/clouddrive/member`，只认 `member_type ∈ {SUPER_VIP, EXP_SVIP, Z_VIP, VIP, EXP_VIP}` 且 `exp_at` 未过期。
  - 会员有效 → 用账号 `/file/download` 直链（路径 A）
  - 非会员 → 只接受 H5 预览签发的 `https://dl-c-*.drive.quark.cn|drive.uc.cn` 地址，且必须通过"匿名探测前 64 字节确认是文件字节"（路径 B）
- 直链获取若返回 `23018 / download file size limit` → 才转入转存（路径 C：`/share/sharepage/save`）

### F7. 转存是兜底不是主路径
`saveAndDownload` 前先查本地缓存，服务端 `search_exit=true` 会复用已有文件不建副本。源码注释明确：先试分享直链，成功则无需转存。

### F8. Cookie 会自己过期，必须维护
- 需要 `__pus` 才能刷新 `__puus`；`GET .../auth/pc/flush` 返回 Set-Cookie 更新 `__puus`。
- 源码按 `PUUS_TTL_MS = 55 分钟` 提前刷新（服务器实际 1 小时）。
→ 我们自己的实现里必须原样带上这套刷新逻辑，否则跑一小时后全线失败。

### F9. 下载器能接住鉴权直链
`ghd add` 支持 `-H 'Name: Value'`（可重复）、`--select`、`-o`、`--name`、`--conflict`。
→ 非公开直链需要的 `Cookie / Referer / UA` 可以原样交给下载器。

### F10. 本机空间
C: 420G 可用 / D: 93G / E: 276G。

## 二·五、新增决策

### D7. 不依赖 lz.qaiu.top 公共站，自己实现解析层
结论：程序内部直接实现夸克的那 3 个 API（token→detail→download），把 qaiu 的实现当作参考而不是运行时依赖。
理由：
- 公共站有速率与配额风险，README 自己都写「请不要过度依赖 lz.qaiu.top」。
- 我们需要 50 个文件以外的翻页、需要单文件级别的直链、需要精确控制转存与删除 —— 这些都超出公共站接口的表达能力。
- 自己实现才能做「解析后立刻推进下载器」的秒级串联（直链 4 分钟过期）。
代价：夸克的接口一旦变化要自己跟。缓解：解析层做成可替换的 provider 接口，lz.qaiu.top 作为备用 provider 保留。

### D8. 免费账号下，10G 配额其实大部分场景用不上
结论：因为原始链接可直接解析，10G 配额只在「走路径 C（转存兜底）」时才被消耗。所以架构上应当把转存做成最后手段，且转存后必须立刻排队下载并在完成后删除。
理由：用户是非会员，路径 A 直接不可用；路径 B（H5）成功时完全不占配额。
「>10G 单文件」在用户回答中被排除（规模为 1~10G）。

---
## 四、实测验证结果（2026-11-23，真实接口）

### F11. 三条路径的实测结论
| 文件大小 | 取直链方式 | 实测 | 占 10G 配额 |
|---|---|---|---|
| ≤ 10MiB | 访客 `/file/download` | ✅ HTTP 200，1028784 字节，与 size 一致 | 否 |
| > 10MiB | `/file/download` | ❌ `code=23018 download file size limit` | 否 |
| > 10MiB | H5 `/share/sharepage/rich_text/preview` | ✅ 拿到 `dl-c-*.drive.quark.cn`，Range 206，`content-range: bytes 0-1023/3925963838` | 否 |
| 兜底 | 转存 `/share/sharepage/save` | 仅在 23018 且 H5 失败时需要 | **是** |

### F12. 访客直链必须带会话 Cookie
二分测试结果：
- A 裸请求 → 412
- B 仅 UA+Referer → 412
- C 仅 `Cookie: __sdid + __pugs` → **200**
- D 全套 → 200
→ 结论：对 `dl-guest-*` 主机，**UA/Referer 完全无效，只认会话 Cookie**。这两个 Cookie 由 token 接口(`__sdid`)和 download 接口(`__pugs`)下发，必须同会话取得、同会话使用。

### F13. H5 公开 CDN 无需任何鉴权
`dl-c-*.drive.quark.cn` 的地址：裸请求即可 206，不需要 Cookie/UA/Referer/会员，可作为纯公开直链直接交给下载器。

### F14. 下载器能正确接住两种直链
- 公开 CDN 直链：`ghd probe` 返回 `fileSize=3925963838`，与真实大小一致。
- 访客直链 + `Cookie: __sdid; __pugs`：`ghd add` 成功返回 taskId。

### F15. 文件夹分享是常态
实测三个分享，两个根目录就是文件夹（需递归 `pdir_fid` 进入），且单层 `_size=50` 上限会截断，必须自己翻页（`_page`）。

### F16. 排队陷阱（真实观察到）
本机 Ghost Downloader 并发上限 3，正被 19 个 GTA5 分卷（每个 3.81GB）占用，推入的 PDF 任务长期停在 `waiting`。而直链有效期约 4 分钟 → **排队等过期 = 失败**。

---

## 五、第二轮至第五轮定下的决策

### D9. 删除策略：下载完成立刻删
理由：用户选择「immediate」。10G 配额下这是唯一能持续跑的策略。触发条件必须是下载器报告 `completed`，不能靠猜测。

### D10. 入口形态：剪贴板截图 + 拖图 + 文字链接
理由：用户多选 clip / drag / link。不做文件夹监听（用户未选）。

### D11. Cookie 获取：自动读浏览器优先，失败则手动粘贴
理由：用户选「both」。
**补充实测结论**：H5 路径（大文件主力）根本不需要 Cookie；只有 ≤10MiB 访客直链需要 `__sdid+__pugs`（这两个是同会话的临时 Cookie，不是登录态）。因此**第一版可以完全不碰浏览器 Cookie**，把账号登录态需求降到最低。

### D12. OCR：本地 RapidOCR
理由：用户选 rapid。链接以 ASCII 为主，本地模型够用，且不必把截图传给第三方。

### D13. 排队冲突：等空位 + 失败自动重新解析重推
理由：用户选 wait_retry。实现要点：
- 推送前先查 `ghd tasks -s running`，可配置「空闲槽位数 ≥ N 才动手」。
- 直链下发后不立即认为成功，用 `ghd task <id>` 盯 `status`；若变 `failed` 或长时间 `waiting` 且超过直链寿命，则重新解析并重推（幂等，文件名去重）。
- 绝不主动 pause/kill 用户已有任务。

### D14. 多文件：先列清单勾选
理由：用户选 pick。文件动辄数十项、单卷 4G，先看清再下。

### D15. 通知：托盘气泡
理由：用户选 bubble。开始/完成/失败各一条。

### D16. 第一号验收用例：GTA5 分卷
用户的 19 个 3.81GB 分卷正是从夸克来的，作为端到端验收场景。
注意：这是 **.rar 分卷**，H5 预览对归档类文件是否同样签发地址尚未验证 → 这是下一步唯一的实测空白。

---

## 六、待定问题（收敛后）
1. **H5 路径对 .rar/.7z 归档文件是否成立**（视频已验证成立，归档未验证）—— 决定转存兜底的使用频率。
2. 转存后的删除接口（`/file/delete`）的具体参数尚未实现验证。
3. 提取码（`pwd`）分享的完整流程（token 接口带 passcode）尚未用真实加密分享验证。
4. 超大分享（>50 文件/多级目录）的翻页与递归上限策略。

---

## 七、时效性实测修正（重要）

### F17. 两种直链的有效期相差约 300 倍
从 `auth_key=<issue_ts>-<size>-<ttl>-<sig>` 解出：
- **H5 公开直链**（`dl-c-*.drive.quark.cn`）：`ttl = 76670 秒 ≈ 21.3 小时`。
- 访客直链（`dl-guest-*`）：截图显示约 4 分钟（`createTime 12:10:06 → expires 12:16:40`）。
→ 结论：**大文件不受 4 分钟限制**。用户真正要下载的 3.7GB 电影 / 4GB 分卷走 H5 路径，寿命 21 小时，排队策略安全。
→ 影响 D13：原先「排队会等过期」的担忧主要针对小文件，而小文件本身就下得快。策略调整为「小文件立即推、不排队；大文件可安心排队」。

### F18. rich_text/preview 按 fid 签发，与文件类型无关
同一分享内 8 个不同大小的 mkv（3.2~4.1GB）全部 `code=0` 且返回结构一致（`fid/pdir_fid/file_name/download_url/size/share`）。
→ 推断该接口对任意文件（含 .rar/.7z 归档）都应签发地址。归档类型尚未用真实样本实测，但风险已大幅降低。
→ 转存兜底仍需保留，仅作为最后手段。

### F19. 完整可用链路（已验证）
```
分享链接 (+可选提取码)
   └─ POST /share/sharepage/token        → stoken
      └─ GET  /share/sharepage/detail    → 文件树 (fid, share_fid_token, size)
         ├─ size ≤ 10MiB
         │   └─ POST /file/download → dl-guest 直链 (需同会话 __sdid+__pugs, 约4分钟)
         └─ size > 10MiB
             ├─ GET /share/sharepage/rich_text/preview (fr=h5) → dl-c 公开直链 (21小时, 免鉴权)
             └─ 失败 → 转存 /share/sharepage/save → 账号直链 (需会员; 然后立刻删除)
   └─ ghd add <直链> [-H "Cookie: ..."] → taskId
      └─ ghd task <id> 轮询 status → completed 后清理
```
### F20. fid_token 与 stoken 属同一次会话，跨会话复用必失败
实测（2026-11-23）：
- 同一个 `QuarkClient` 内 `list_files()` 后立刻 `get_direct_link()` → `preview` 成功，拿到 `dl-c-*` 直链。
- 解析用一个 client、取直链换另一个 client（即使分享相同、`fid_token` 原样传入）：
  `preview` 也不签发，回退到 `POST /file/download` 得 `code=41020`
  「转存文件token校验异常[e605... token校验异常]」。

原因：`share_fid_token` 是绑定在某个 `stoken` 会话上的凭证，换会话即失效。
→ 结论：**解析与下载必须共用同一个 stoken**。托盘分两阶段开 client，
  所以把 stoken 显式传下去（`QuarkClient.adopt_session`），不要去重新取 token。
→ 这个失败发生在「推送下载器」第一步，表现是「任务秒失败」，很容易被误判成下载器问题。
