# 百度网盘解析：实测记录

> 从 `decisions-download-helper.md` 拆出（原文件已超 20KB 上限）。
> 每条 F 编号都是 2026-12-10 真实请求得到的，不是推测。
> 百度改版频繁，翻新前先用 `tools/probes/` 验证。
## 八、百度网盘（2026-12-10）

### F21. «ikooc/baidujiexi_app» 自己不解析百度，它是另一个解析站的客户端
读该仓库全部源码得出（`api/app/config.php` + `lib/core/api_client.dart` + `lib/core/crypto.dart`）：
- 仓库里的 PHP 只有 `GET/POST /api/app/config.php`，作用是**下发行配置**，
  内容是 `apiBase` / `siteOrigin` / `referer` / `fallbackBases` / `defaultMode`。
  它不碰 pan.baidu.com，也不做任何解析。
- 真正的解析在远端站点 `https://file.mdx.wang`（配置里的默认 `apiBase`），
  客户端只是一层层调它：
  1. `GET /api/session` → `{token, ttl}`（老版本直接带 `secret`）
  2. `POST /api/session/attest` → 用行为指纹换 `secret`（要求 `token` 拿到后 ≥1.6s）
  3. `GET /api/captcha` → 曲线滑块题（无拼图缺口，只要顺着 `curve` 拖到最右）
  4. `POST /api/downloadConvertUrl` → SSE 流，逐帧吐 `downloadLinks`
- 请求必须带站点的 `Origin`/`Referer`，敏感 POST 另带 `x-session-token` 与 `x-client-sign`。
  签名算法在 `crypto.dart`：`FNV-1a 64` + `djb2 32` 拼起来，输入是 `<secret>|<分享链接>`，
  覆盖的是链接字符串，不是 JSON 体。滑块题的答案是常量（轨道宽 300 − 40 + 46/2）。

→ 结论：**这条路绕不开别人的服务器**。所谓「开源」只开源了客户端和配置接口，
  解析逻辑与账号都在 `file.mdx.wang` 后面，站点一改版或一关停，客户端立刻失效；
  而且它和你现在「靠网站解析」的做法是同一类，只是换了个站。
→ 因此本次接的是**原生协议**，参照 `yuantuo666/baiduwp-php` 的实测实现，不依赖任何第三方解析站。

### F22. 百度分享解析的真实链路（原生协议）
1. `POST /share/wxlist?channel=weixin&version=2.2.2&clienttype=25&web=1`
   body: `&shorturl=<surl>&dir=&root=1&pwd=<码>&page=1&num=1000&order=time`
   header: `User-Agent: netdisk`、`Cookie: BDUSS=...`、`Referer: https://pan.baidu.com/disk/home`
   → 文件列表 + `seckey` + `shareid` + `uk`。
2. `GET /share/tplconfig?...&fields=sign,timestamp`（UA 必须是 `netdisk;pan.baidu.com`）
   → `sign` + `timestamp`，**服务端签发**，约 300 秒有效。
3. `seckey` → `randsk`：base64url 变体，`- ~ _` 分别换成 `+ = /`（解错会得 errno=118）。
4. `POST /api/sharedownload?...&sign=&timestamp=&web=1`
   body: `encrypt=0&extra={"sekey":"<randsk>"}&fid_list=[<fs_id>]&primaryid=<shareid>&uk=<uk>&product=share&type=nolimit`
   → `list[0].dlink`，约 8 小时有效。
5. `HEAD dlink`（`User-Agent: LogStatistic`）→ 302 的 `Location` 才是真实地址。

关键约束（都实测过，写错就报错）：
- `surl` 必须带开头的 `1`，少一位就 `errno=2`。
- 两个接口的 UA 不能混用：list 只认 `netdisk`，tplconfig 只认 `netdisk;pan.baidu.com`。
- **必须登录**：无 `BDUSS` 时 wxlist 与 sharedownload 都被拒，百度没有夸克那样的免鉴权公开 CDN。
- 直链认 UA：dlink 与真实地址都只按 `LogStatistic` 校验，换 UA 就 403。
- 根目录返回的 `isdir` 实测是字符串 `"0"`/`"1"`，直接当真值用会把文件当目录。
- 5MiB 以下可直接用 dlink；更大的必须解 302，且真实地址有 `tsl=0` 才算没被限速。

### F23. 与夸克的差异决定了两套客户端不能合并
| | 夸克 | 百度 |
|---|---|---|
| 登录态 | 可匿名；大文件才要 Cookie | 全程必须 BDUSS |
| 会话令牌 | `stoken`（第一步换取） | 就是 `BDUSS` 本身，没有换取环节 |
| 直链签名 | `preview` 当场签发 dl-c 公开地址 | `tplconfig` 签发 sign（300s）+ dlink（8h） |
| 是否再跳转 | 否 | 是，必须解一次 302 |
| 下载头 | 公开链无需任何头 | 必须固定 UA |
→ 结论：`BaiduClient` 复用 `models` 与 `Downloader`（两者都只依赖
  `share_key` / `get_direct_link` / `download_headers` / `list_files` 四个方法），
  但不复用 `QuarkClient` 的会话逻辑。错误类型统一继承 `QuarkError`，
  这样 `cli` 与托盘原有的 `except QuarkError` 不用改动就能兜住百度解析失败。

### F24. 环境变量约定
`DLHELPER_BAIDU_BDUSS`：允许直接放 BDUSS 值，也允许粘整段 Cookie 或 `BDUSS=xxx`，
客户端会自己截取。显式传参优先于环境变量。
没有配好时 `list_files()` 立刻抛 `BaiduTokenError` 并说明怎么配，不会发出无意义的请求。


## 九、百度网盘：2026-12-10 真实实测（修正 F22）

> 这一节全部是**真实发请求**得到的，样本用 GitHub 公开仓库里的分享链接。
> 上一节 F22 里「5MiB 以下走 dlink」这类写法**已被证伪**，以本节为准。

### F25. wxlist 的 query 参数缺一个就回 9019，看起来像风控其实是参数错
实测（匿名，假 BDUSS，同一个公开分享）：
```
POST https://pan.baidu.com/share/wxlist                -> errno=9019 need verify
POST https://pan.baidu.com/share/wxlist?channel=weixin&version=2.2.2&clienttype=25&web=1 -> errno=0 正常返回
```
两者 **body 完全相同**，只差 URL 上的四个 query。一开始误判成「风控/频率限制」，
于是做了冷却 25 秒、拉长间隔、换 urllib/httpx 等一堆对照，全部无效——因为压根不是风控。
→ 结论：`channel` / `version` / `clienttype` / `web` 四个 query **一个都不能少**。
→ 教训：`errno=9019 need verify` 在百度这里至少有两层含义，先怀疑参数，再怀疑风控。

### F26. sharedownload 的 clienttype 不能瞎填
```
clienttype=12 -> errno=9019 need verify
clienttype=8  -> errno=8001 need verify
clienttype=0 或省略 -> errno=0 / errno=4（能进正常流程）
```
→ 结论：**clienttype 用 0 或不传**。网上抄来的 `clienttype=12` 会让整个请求被拦。

### F27. 错误细节在 errtype 里，不在 errno 里
真实返回长这样：
```json
{"errno": -130, "errtype": "mispwd-9", "data": {"list": [], "fileNums": 0}}
```
- `mispwd-9` / `mispw_9` → 需要提取码，或提取码错误
- `mis_105` → 分享不存在/已失效
- `mis_2` / `mis_4` → 目录不存在
→ 结论：只看 `errno` 会把「提取码错」当成未知错误。必须解析 `errtype`。

### F28. 匿名能拿到文件列表，但拿不到明文直链
实测走完 wxlist（有提取码）→ tplconfig → sharedownload，**errno=0**，但：
- `list` 不是数组，是一个 **300+ 字符的 base64 加密串**；
- 解密要从分享页的 `sign`/`timestamp` 派生的密钥做 AES，服务端只认真实账号绑定解出来；
- 用假 BDUSS 时，`errdno=0` 只是「请求被受理」，不代表拿到可下载地址。

实测结果矩阵（同一个账号环境）：
| 文件大小 | 结果 |
|---|---|
| 8.16MB | **拿到了明文 dlink**：`https://d.pcs.baidu.com/file/...` |
| 158MB | 返回加密串，客户端判定为「无有效账号」并停下 |
→ 结论：**大文件必须真实 BDUSS，这是百度的产品限制，不是实现问题**。
→ 因此代码里把「加密串」显式识别成本地错误 `BaiduTokenError`，
  不要把它当 URL 交给下载器（否则下载器会拿一串 base64 去请求，报莫名其妙的错）。

### F29. 匿名可验证的部分（不需要账号）
以下都已实测通过，代码相应分支可信：
- `parse_share_link`：真实链接 + 「密码: xxxx」文本，surl/提取码都正确
- `decode_seckey`：真实 seckey 解出 32/44 字符 randsk
- `wxlist`：真实分享返回 `shareid` / `uk` / `seckey` / 文件列表（含 158MB 那个）
- `tplconfig`：真实签发 40 位 hex `sign` + `timestamp`
- `sharedownload` 的请求组装与 `errno=0` 判定

### F30. 仍必须真实 BDUSS 才能确认的部分
- 加密串的解密（密钥派生方式未公开，第三方站靠真实账号侧解）
- 大文件 302 之后真实地址的形态与限速判断（`tsl=0`）
- 真实账号下的 errno 取值是否和匿名时一致
→ 这三条**没有实测**，代码里按保守分支处理，不做假设。


## 十、百度免登录实测（2026-12-10 第二轮，修正 F28/F29 的错误结论）

> 上一节 F28 写的「大文件必须真实 BDUSS」**是错的**。用对方法后，匿名也能拿到明文直链。

### F31. 免登录成立的关键：必须先拿一份匿名 Cookie
实测三组对照（同一分享、同一时间、同一代码路径）：
```
完全不带 Cookie        -> wxlist 直接 errno=9019 need verify
带访问首页得到的匿名 Cookie -> 正常解析，能拿到明文 dlink
带任意 BDUSS（哪怕假的）    -> 同样正常
```
所以此前的失败不是「没有账号权限」，而是**请求里一个 Cookie 都没有**。
百度对完全无状态的请求直接拦，对匿名 Cookie 放行。

→ 做法：客户端初始化时 `GET https://pan.baidu.com/`，从 Set-Cookie 收集
  `BAIDUID` / `csrfToken` / `PANPSC` 等，拼成 Cookie 头带在后续请求上。
  **不需要用户配置 BDUSS**。

### F32. ENC 加密串主要是限流，不是权限
同一批 24 个样本，两种节奏对比：
| 节奏 | 结果 |
|---|---|
| 每个请求间隔 ~0.8s（连续刷） | 11 URL / 9 ENC |
| 每个请求间隔 8s | 全部 URL |
→ 短时间连续请求会返回 ENC，隔开就恢复。代码里遇到 ENC 先等 `ENC_RETRY_DELAY`
  重试一次再报错，已把最常见的误判消掉。

### F33. 超大文件仍会稳定返回 ENC（这条没解决）
放慢到 10 秒间隔后，158MB / 127MB 依然 ENC。全量分布：
```
2.02 ~ 48.56MB  -> 几乎都是 URL
51.73MB 起      -> 大面积 ENC
```
但边界不干净：0.34MB、6.53MB、14.86MB 也出现过 ENC（间隔够长时 6.53MB 会转成 URL）。
→ 结论：**中小文件免登录可用，超大文件不保证**。这是百度侧的策略，不是实现缺陷。
→ 代码行为：遇到 ENC 重试一次，仍失败则抛 `BaiduTokenError` 并说明「该文件需要登录态」，
  不会把加密串当 URL 交给下载器。

### F34. dlink 的 dstime 偏移 3601 秒（重要）
拿到的 dlink 形如：
```
https://d.pcs.baidu.com/file/<id>?fid=...&dstime=<签名时刻>&sign=...&expires=1h
```
实测 `dstime` 恒比当前时间早 **3601 秒**，直接 GET 回：
```json
{"error_code": 31360, "error_msg": "expire time out error"}
```
`31360` 正是「下载链接超时」。也就是说：**匿名拿到的 dlink 签名已经过期**，
能拿到地址 ≠ 能下下来。带 Cookie、带 UA、带 Referer 都不改变这个结果。
→ 这条**没有解决**，需要真实 BDUSS 才能确认登录态下 dstime 是否正常。
→ 因此不能对外宣称「百度链接已经能像夸克一样下载」。

### F35. 托盘接入已完成的与未完成的
已完成（离线可验证）：
- `extract.py` 同时识别 `pan.quark.cn/s/` 与 `pan.baidu.com/s/1`，`ShareRef` 带 `netdisk`
- `make_client()` 按 `netdisk` 分流，密码沿用 `ShareRef` 的提取码
- 界面文案不再只写夸克（托盘提示、tooltip、输入框 placeholder）
- 23 条百度相关测试，含「提取码跨链接串位」两个方向的回归

未完成：
- 托盘端到端「复制百度链接 → 真的把文件下下来」：卡在 F34 的 dlink 过期
- 需要真实 BDUSS 才能验证登录态下的完整下载


## 十一、真实 BDUSS 验证结果（2026-12-10 第三轮，决定性）

> 用真实账号跑通全链路，修正上一节 F33/F34 的推断。

### F36. dstime 偏移的原因确认：匿名与登录态差 3600 秒
| 状态 | dstime 相对当前时间 | 直链可用性 |
|---|---|---|
| 匿名（仅匿名 Cookie） | **滞后 3601 秒** | 403 `31360 expire time out` |
| 带真实 BDUSS | **滞后 1 秒** | **可用** |
偏移量恰好等于 URL 里 `expires=1h` 的 3600 秒。
→ 上一节推断成立：匿名签名被刻意标成「一小时前签发」，加上 1 小时有效期就卡在过期边缘。
→ **有 BDUSS 时签名正常，直链真实可用。**

### F37. 登录态下真实下载验证通过
```
file: Java8新特性详解.rar 10.66MB
via : sharedownload | ttl: 28800
GET  dlink (跟随302) -> 206, 1024 bytes
final host: xafj-cm10-2.baidupcs.com
```
- dlink 会 302 到 `*.baidupcs.com`，跟随后的地址支持 `Range`，回 206 部分内容；
- **必须同时带 UA(`LogStatistic`) 与 Cookie**，只带 UA 会 403。
→ `download_headers()` 已改为同时返回 UA 与 Cookie。

### F38. 大文件即使用真实 BDUSS 也不签发直链
同一账号、同一时刻：
| 文件 | 结果 |
|---|---|
| 8.16MB / 10.66MB | 明文 dlink，可下载 |
| 51.73MB / 158.17MB | **仍是加密串**，重试无效 |
→ 所以 F28 里「大文件需要 BDUSS」的说法也不准确：**大文件是百度侧根本不向匿名分享接口签发直链**，
  与登录与否无关。标准绕法是「转存到自己网盘再从网盘取链」。

### F39. 转存路径当前走不通（凭证不全）
实测：
- `GET /rest/2.0/xpan/nas?method=uinfo` 返回 `errno=0`，`baidu_name=midor1111` → BDUSS 本身有效；
- 但 `GET /disk/home` 返回登录页，`bdstoken` 取不到；
- `POST /share/transfer` 因此回 `errno=2 转存路径错误`。
→ 原因：网页端会话还需要 `STOKEN` 等配套 Cookie，只有 BDUSS 不足以驱动 `disk/home`。
→ 结论：**转存路径需要完整的浏览器 Cookie 组，不是单一个 BDUSS 能撑起来的**。
  这次没有继续，因为它需要用户交出更多凭证，超出必要范围。

### F40. 频率限制会触发验证码
短时间反复解析同一分享会回 `errno=-20`（触发验证码）。
→ 代码把它单独映射成 `BaiduCaptchaError` 并提示稍后重试；
  实际使用时不要在秒级内反复重解析同一链接。

### F41. 最终能力边界（对外可以这么讲）
| 能力 | 匿名 | 带 BDUSS |
|---|---|---|
| 识别分享链接、解析文件列表 | ✅ | ✅ |
| 中小文件拿到可用直链并下载 | ❌（dstime 被标过期） | ✅ 实测 206 |
| 大文件（约 50MB 以上） | ❌ ENC | ❌ ENC（需转存） |
→ 所以「百度能像夸克一样免登录下载」**不成立**；
  「免登录能解析」成立但拿到的链下不动；**配上 BDUSS 后中小文件可正常下载**。


## 十二、GitHub 现成项目调研 + 大文件转存（2026-12-10）

### F42. 为什么夸克能靠第三方站，百度不行
这不是实现水平问题，是两个网盘的产品策略不同：

| | 夸克 | 百度 |
|---|---|---|
| 分享直链 | `rich_text/preview` 按 fid 签发 `dl-c-*` **公开 CDN**，免鉴权 | `sharedownload` 需要账号上下文 |
| 匿名可用性 | 匿名即可拿到可下载地址 | 匿名拿到的 dlink `dstime` 被标成「1 小时前」，CDN 判过期 |
| 大文件 | preview 不分大小 | 约 50MB 以上只回 AES 加密串，不签发直链 |
| 第三方站怎么活 | 直接转发公开 CDN | 必须自己维护一堆真实账号做「转存」 |
→ 结论：**夸克的第三方站是「转发」，百度的第三方站是「代持账号」**。
  前者零成本，后者要养号池——这就是为什么百度解析站总是要登录、限次数、动不动就挂。

### F43. GitHub 上的候选项目
| 项目 | 星 | 语言 | 最近更新 | 鉴权模型 | 能否直接用 |
|---|---|---|---|---|---|
| `qjfoidnh/BaiduPCS-Go` | 6089 | Go | 2026-09 | BDUSS + 网页登录态 | 思路可借鉴，Go 需重写 |
| `yuantuo666/baiduwp-php` | 6320 | PHP | 2024-04 | 服务端养号池 | 已借鉴其接口参数 |
| `monkeyWie/gopeed-extension-baiduwp` | 2130 | JS | 2026-03 | 同上 | 同构思路 |
| `ly0/baidupcsapi` | 1243 | Python | 2019-02 | BDUSS | 太旧，接口已变 |
→ 结论：**没有「一个库 import 进来就能免登录解析百度」的东西**，
  因为障碍在服务端策略，不在客户端代码。

### F44. 从 BaiduPCS-Go 学到的转存签名（已移植）
`baidupcs/internal/panhome/parse.go` + `sign.go` + `netdisksign/sign2.go`：
1. `GET /disk/home`（UA `Mozilla/5.0`，只带 BDUSS）
2. 从 HTML 正则抽 `sign1` / `sign3` / `timestamp`：
   `"sign1":"(.*?)"[\s\S]*"sign3":"(.*?)","timestamp":(\d*?),`
3. 签名 = `Base64(RC4(key=sign3, data=sign1))`
4. 拿 `bdstoken`（`/api/gettemplatevariable`）
5. `POST /share/transfer`（带 sign/timestamp/bdstoken/sekey）
→ 已等价移植到 `baidu_parse._sign2()`（RC4 逐行对齐 sign2.go），
  `BaiduClient.transfer_and_link()` 走完整流程。

### F45. 实测：当前 BDUSS 撑不起转存
| 接口 | 结果 |
|---|---|
| `xpan/nas?method=uinfo` | ✅ `errno=0`，`baidu_name=midor1111`，`uk=1103380600808` |
| `rest/2.0/xpan/file?method=list` | ❌ `errno=-6`（未登录） |
| `api/quota` | ❌ `errno=-6` |
| `GET /disk/home` | ❌ 302 到 `passport.baidu.com` 登录页 |
→ 说明这份 BDUSS 只能过轻量校验，**不是完整网页登录态**。
→ 转存路径因此抛 `BaiduTokenError` 并明确说明缺什么，不静默失败。
→ 需要的是浏览器登录 pan.baidu.com 后**整组 Cookie**（含 `STOKEN`），不是单一个 BDUSS。


## 十三、BDUSS + STOKEN 实测（2026-12-10 第四轮）

### F46. 加 STOKEN 后登录态才完整
| 接口 | 只有 BDUSS | BDUSS + STOKEN |
|---|---|---|
| `xpan/nas?method=uinfo` | ✅ errno=0 | ✅ |
| `rest/2.0/xpan/file?method=list` | ❌ errno=-6 | ✅ errno=0，能列文件 |
| `api/gettemplatevariable` (bdstoken) | ❌ 空 | ✅ 拿到 |
| `GET /disk/home` | ❌ 302 → passport 登录页 | ✅ 302 → `/disk/main`（正常跳转）|
→ 结论：**BDUSS 只管「这个请求属于谁」，STOKEN 才是「这个会话已登录」**。
  之前所有「登录态不完整」的判断，缺的都是 STOKEN。

### F47. 转存真的成功了
```
POST /share/transfer  参数: shareid/from/sekey/bdstoken
body: fsidlist=[<真实fs_id>]&path=/
-> errno=0
   extra.list[0].to = /文件名.rar
   extra.list[0].to_fs_id = 727133082838806
```
关键点：
- **`path` 必须是 `/`**。传 `/dlhelper` 这种不存在的目录会回 `errno=2 转存路径错误`；
- `sekey` 用解码后的 randsk；
- 实测**不需要** `sign`/`timestamp`（新版已去掉 `/disk/main` 页面里的 sign1/sign3）；
- 转存后文件确实出现在自己网盘根目录，xpan list 能查到。

### F48. 但转存后仍取不到直链（卡在这里）
| 取链方式 | 结果 |
|---|---|
| `api/filemetas` target=[fs_id] | `errno=12` + `info[0].errno=31021` |
| `rest/2.0/xpan/multimedia` filemetas | `errno=9019 need verify` |
| `api/download` fidlist | `errno=2` |
| `pcs.baidu.com/rest/2.0/pcs/file` | `error_code=31066` |
→ `31021` 官方未公开；结合 `vip_type=0`（免费账号），判断为**非会员的下载接口限制**。
→ 也就是说：**转存这一步通了，但从自己网盘换直链这一步被百度卡住**。

### F49. 大文件分享接口即使登录态完整也不给链
同一账号、完整 Cookie 再试 158MB：
```
sharedownload -> errno=0，但 list 是 2176 字符的 base64
解出来 1632 字节密文（16 的倍数，AES 体量）
```
试过的密钥：md5 明文、md5 原文、md5(md5)、前 16 字节、零 IV / 前16字节 IV —— **全部解不出**。
→ 这个加密串不是「给客户端的加密直链」，客户端本来就不该解它。

### F50. 当前可行的能力边界（最终）
| 文件大小 | 匿名 | BDUSS | BDUSS+STOKEN |
|---|---|---|---|
| ≤ ~48MB | ❌ 链过期 | ✅ 实测 206 | ✅ |
| 大文件 | ❌ | ❌ ENC | ❌ 转存成功但取链被限 |

→ 对得起用户的说法：**「中小文件配上 BDUSS 就能下」成立**；
  「大文件也能下」不成立，卡点是非会员的接口权限，不是我们的实现。
