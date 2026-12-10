# 百度大文件：转存与取链（实测记录）

> 从 `decisions-baidu.md` 拆出（原文件超 20KB 上限）。
> 这里记录「大文件为什么下不了 / 能不能下」的全部事实，包括一次真实误判的修正。
> 每条 F 编号都是真机请求得到的；标注「尚未实测」的就是没验证，不要当结论用。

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

### F48. 转存后取链失败——**当时的归因是错的**（2026-12-10 修正）
| 取链方式 | 当时的结果 |
|---|---|
| `api/filemetas` **target=[fs_id]** | `errno=12` + `info[0].errno=31021` |
| `rest/2.0/xpan/multimedia` filemetas | `errno=9019 need verify` |
| `api/download` fidlist | `errno=2` |
| `pcs.baidu.com/rest/2.0/pcs/file`（无签名） | `error_code=31066` |

**当时的结论是「31021 = 非会员的下载接口限制」。这条结论已被推翻，不要再引用。**

三个独立开源项目对 31021 的定义一致，全是「网络错误」而非权限错误：
- `cssxsh/baidu-client` `OTHER.md:59` → `31021 | network error`
- `qjfoidnh/BaiduPCS-Go` `docs/file_data_apis_error.md:12` → `31021 | network error`
- `PeterDing/BaiduPCS-Py` `errors.py:46` → `31021: "网络错误"`

真正的权限类错误码是另一组：`31044 user is not authorized`、`31064 file is not authorized`。
31021 属于 310xx 网络层段（31001 db query、31002 db connect、31021 network error、31022 cannot access server）。

**真正的错因：参数形态用错了。** `/api/filemetas` 上：

| 参数 | 正确语义 | 当时怎么用的 |
|---|---|---|
| `target` | **路径**数组，且要用 POST 放进 body | 传了 fs_id（当 GET query） |
| `fsids` | **fs_id** 数组，GET query | 没用 |

把 fs_id 递给一个要路径的参数，服务端拿 fs_id 当路径查不到文件，
回一个网络层错误——`31021`、`31066`（file does not exist，路径错）都能对上。

正确形式有两种（见 `PeterDing/iScript` `pan.baidu.com.py:1549` 与 `CYQawa/YunX` `BaiduApi.kt:826`）：
```python
# 形态 A：POST + body，target 是路径
POST /api/filemetas   body: target=json.dumps(["/文件名.rar"])   params: dlink=1&web=1&app_id=250528&bdstoken=...
# 形态 B：GET + query，fsids 是 fs_id
GET  /api/filemetas?dlink=1&fsids=["<fs_id>"]&bdstoken=...&clienttype=0&app_id=250528&web=1
```

**尚未验证**（因为本机没有 BDUSS/STOKEN，见 F48b）：修正参数后能否真的取到 dlink。
不要再把 31021 当成「百度不让免费账号下」的证据。

### F49. 大文件分享接口即使登录态完整也不给链
同一账号、完整 Cookie 再试 158MB：
```
sharedownload -> errno=0，但 list 是 2176 字符的 base64
解出来 1632 字节密文（16 的倍数，AES 体量）
```
试过的密钥：md5 明文、md5 原文、md5(md5)、前 16 字节、零 IV / 前16字节 IV —— **全部解不出**。
→ 这个加密串不是「给客户端的加密直链」，客户端本来就不该解它。

### F48b. 修正后的状态：卡在「没凭证实测」，不是「百度不让下」
本机（2026-12-10 晚）`DLHELPER_BAIDU_BDUSS` 与 `DLHELPER_BAIDU_STOKEN` 都未配置，
因此 F48 的修正**无法实测**。匿名 Cookie 能解析分享，但读自己网盘一律 `errno=-6`（未登录）：
```
GET target=[fs_id]      -> errno=-6
GET fsids=[fs_id]       -> errno=-6
GET target=[/路径]      -> errno=-6
POST target=[/路径]     -> errno=-6
```
四种形态在**未登录**时错误码完全相同，说明区分不出参数对错——必须带 BDUSS 才有意义。

### F48c. locatedownload 是主流正路（待实测）
BaiduPCS-Go / BaiduPCS-Py / BaiduPCS-Rust / YunX / xiaomu 下载**自己网盘**文件时，
主路径都是 `pcs.baidu.com/rest/2.0/pcs/file?method=locatedownload`，自算 `rand` 签名：
```
rand = SHA1( SHA1(BDUSS) + uid + "ebrcUYiuxaZv2XGu7YKYKxUrqfnOfpDF" + time + devuid )
```
当时记录的是 `error_code=31066`，而 31066 = file does not exist → **路径传错**，不是权限问题。
注意：转存返回的 `to` 字段才是正确 path；文件名含特殊字符要 URL 编码；必须带 `devuid/rand/time`。

### F51. 大文件取链**已实测打通**（2026-12-10 第五轮，真实 BDUSS+STOKEN）
用真实凭证实测 158MB 文件（`/高清电子版-Effective Java（中文版第3版）.rar`）：

```
POST /api/filemetas   body: target=["/高清...rar"]   -> errno=0, info[0].errno=0
                                                       -> dlink 长度 294
GET  同 URL  fsids=[727133082838806]                 -> errno=0，同一个 dlink
GET  dlink（跟随 302，Range: bytes=0-1048575）
     -> 206, 收到 1048576 字节
     -> Content-Range: bytes 0-1048575/165851472
     -> 最终 host: xafj-ct10-2.baidupcs.com
```

→ **两种参数形态都成功**（POST+body 路径、GET+query fs_id），拿到的 dlink 完全一致。
→ **206 + 完整 Content-Range 说明这条直链真实可下载，不只是「取到了地址」。**
→ F48/F50 里「大文件被非会员权限挡住」的结论**彻底推翻**。
   31021/31066 确实是参数传错（fs_id 递给了要路径的 target）导致的。

### F52. 转存时的两个真坑（实测）
1. **`/disk/home` 会 302 到 `/disk/main?from=homeFlow`**，这是站内跳转不是掉登录态。
   旧代码只看 `status_code == 302` 就抛「没登录」，把整条转存路径挡死。
   正确判断：跟随跳转后看最终 URL 有没有 `passport`。
2. **302 的响应体是空的**，sign1/sign3 在跳转后的页面里。必须用
   `follow_redirects=True` 的客户端取。新版页面可能已没有 sign，此时
   **不带 sign/timestamp 也能转存成功**（实测），不要传空串。
3. `errno=2 message=文件已存在` 不是失败：之前转存过同一文件就会这么回。
   文件已在网盘根目录，直接用文件名拼路径取链即可。

### F50. 当前可行的能力边界（**最终修正**）
| 文件大小 | 匿名 | BDUSS | BDUSS+STOKEN |
|---|---|---|---|
| ≤ ~48MB | ❌ 链过期 | ✅ 实测 206 | ✅ |
| 大文件 | ❌ ENC | ❌ ENC | ✅ **转存 + filemetas 取链，实测 206** |

→ **「大文件配上 BDUSS+STOKEN 就能下」成立，已实测**（158MB 真下到字节）。
→ 走的是 `/share/transfer` + `/api/filemetas`，不是 locatedownload。
→ **剩余限制只有速度**：免费账号约 100–300 KB/s，并发须为 1，单次 Range ≤5MB
   （超了回 `errno=31326`）。3.8GB 在此速度下要 4–10 小时。
   这是「慢」，不是「下不了」。