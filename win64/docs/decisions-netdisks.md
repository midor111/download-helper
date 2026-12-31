# 新增网盘：实测事实与决策记录

> 本文记录 2026-12-11 新增 **UC 网盘 / 蓝奏云 / 蓝奏云优享 / 小飞机盘** 时
> 逐条核对出来的接口事实。每条 F 编号都是抓源码 + 真实请求验证过的，
> 不是凭印象写的；每条 D 编号是据此做的决策（含理由）。
>
> 接口事实来源：`OpenListTeam/OpenList` 与 `nfd-parser/netdisk-fast-download`
> 两个仍在维护的开源实现（2026-12-11 抓取对应驱动源码逐个核对）。

## 一、为什么这四家能一起做

### F1. 蓝奏云优享与小飞机盘是**同一套接口**
两家的差异只有三个常量：

| | 蓝奏云优享 | 小飞机盘 |
|---|---|---|
| base | `https://apis.ilanzou.com` | `https://api.feijipan.com` |
| 免登录前缀 | `unproved` | `ws` |
| AES 密钥 | `lanZouY-disk-app` | `dingHao-disk-app` |

接口路径、参数名、签名算法逐字一致。

### D1. 做成「一个基类 + 两张常量表」，不做两份实现
→ `adapters/netdisk/panshare.py` 是唯一实现，
`ilanzou.py` / `feijipan.py` 各自只有 `name` 与 `site` 两个字段。

理由：复制粘贴的那一份**一定会漂移**。两家接口今天一样，明天改一家时，
两份代码只有一份被改到，表现为「另一家突然不能用了」且极难定位。
`test_provider_ports.py::test_ilanzou_and_feijipan_differ_only_in_site`
把这条钉死：两个类的差异字段必须恰好是 `name` 与 `site`。

## 二、加密与反爬（最容易抄错的部分）

### F2. AES 密钥是**两层**的
配置里给的是 Base64 密文，要先 `AES/ECB/PKCS5Padding` 解一层才得到真密钥：

```
_CIPHER_KEY_FJ = "YbQHZqK/PdQql2+7ATcPQHREAxt0Hn0Ob9v317QirZM="  → dingHao-disk-app
_CIPHER_KEY_IZ = "1uQFS3sNeHd/bCrmrQpflXREAxt0Hn0Ob9v317QirZM="  → lanZouY-disk-app
```

### D2. 密钥**惰性**解，且测试断言解出来的明文
→ `core/signing.py` 的 `_key()`。

两个理由：
1. 抄错 Base64 里的一位，解出来仍是**合法的 16 字节密钥**，不会报错，
   只是所有签名都不对（接口回 400）。所以必须有测试断言明文，
   否则「跑起来不报错」会被误认为「实现对了」。
2. 不在模块导入时解：密钥只在**真正用到签名的
   那家网盘**首次调用时解，而不是让整个 `dlhelper` 起不来。
   早期用 `pycryptodome`，依赖缺失时就会在这里才失败；2026-12-31 起改为 `core/signing.py` 内的纯 Python
   AES-128/ECB（同文件、无第三方依赖，便于 Android 裁剪掉 Crypto），语义与固定向量由 `win64/tests/test_aes.py` 钉住。

### F3. 蓝奏云的 `acw_sc__v2` 是重排 + 异或
页面先回一个只有 JS 的挑战页，里面 `var arg1='...'`。
按固定位置表重排 40 个字符，再与固定掩码逐字节异或，得到 Cookie 值。

### D3. 挑战页必须能被识别，否则表现为「找到 0 个文件」
→ `core/signing.py::extract_arg1` + 各 Provider 的「带 Cookie 重放一次」。

这条特别值得记：挑战页是 **HTTP 200 + 正常 HTML**，不是错误码。
不识别就会把挑战页当成真实页面解析，结果是空文件列表——
用户看到的是「解析成功但 0 个文件」，完全看不出是被反爬拦了。

### F4. 飞机盘的会员接口要求固定格式的 21 位 uuid
`UUID4` 的 36 位会被拒。且必须先打一次 `buy/vip/list`（2024-05-12 规则改动），
否则后续列表回空。

## 三、链接形态

### F5. 蓝奏云路径只有**一层**，且主域一直在换
`/<key>`（文件）或 `/b<key>`（目录），少数新版 `/s/<key>`。
域名见过 `lanzou.com` / `lanzoui` / `lanzoux` / `lanzoup` / `lanzn` / `lanzoub` 等。

### D4. 正则写 `/(?:s/)?[A-Za-z0-9_-]+`，不写 `/s?/`
后者要求两条斜杠，`/iABC123` 会**全部漏掉**（实测踩到）。
这条由 `test_netdisks.py::test_lanzou_single_level_path` 与
`test_provider_ports.py::test_lanzou_share_key_from_single_level_path` 守着。

### F6. `ilanzou.com` 里含一整段 `lanzou.com`
所以普通蓝奏云的正则**必然**能匹配优享链接，且抠出的 key 恰好相同。

### D5. 用「区间先到先得」认领，而不是每个正则各扫一遍
→ `extract.py` 的 `taken` 区间表。

只加 `exclude` 字段不够：`spec.matches()` 拿到的若是子串片段
（`lanzou.com/s/XXX`，没有 `i`），排除规则认不出来。
实测症状是**一个链接出两条结果**，其中一条指向 `www.lanzou.com/XXX`——打不开。
由 `test_netdisks.py::test_ilanzou_link_not_claimed_twice` 守着。

### D6. 链接形态只在 `core/netdisks.py` 定义一次
注册表与输入解析都从这张表取。

理由：「解析器支持了、输入解析没跟上」是踩过的坑——用户粘了链接，
界面回「没有找到网盘分享链接」，但解析器其实早就支持了。

## 四、分层落地

### D7. 加网盘只动三处，编排层零改动
1. `adapters/netdisk/` 写一个 Provider
2. `registry.py` 里 `registry.register(...)` 一行
3. `core/netdisks.py` 加一条链接形态

这正是 `docs/architecture.md` 里「加一个新网盘」承诺的形态，
本次是第一次真正按它扩展，**验证了那个承诺成立**：
`app/` / `downloader.py` / `flow.py` 一行没改。

### F7. UC 与夸克接口同源但有三处不同
| | 夸克 | UC |
|---|---|---|
| 域名 | `drive-pc.quark.cn` | `pc-api.uc.cn` |
| `pr` 参数 | `ucpro` | `UCBrowser` |
| 列目录 | `sharepage/detail` | `transfer_share/detail`（且必须带 passcode） |

### D8. UC 先走 H5 预览，失败才退回 `file/download`
与夸克同构（见 `decisions-quark.md` F13）：预览签的是免鉴权公开地址，
不用带 Cookie、不会因会话过期而 41020。`file/download` 只在预览失败时兜底。

## 五、UC 真实分享端到端实测（2026-12-11 跑通）

用真实分享 `https://drive.uc.cn/s/30621834ace54`（「PPT精选模板」，5 个 rar，
共 5.75GB）走完了整条链路：

| 环节 | 实测结果 |
|---|---|
| token | `stoken` 拿到，免登录 |
| 列目录 | 5 个文件，2 层目录扫描，文件名/体积与网页版一致 |
| 取直链 | `via=preview`（H5 预览签发），`dl-c-sz.drive.uc.cn` 公开地址 |
| HEAD 校验 | `200`，`content-length=2721788113`，与列表里的 2.53GB 一致 |
| GET 下载 | `200`，真实读到 262144 字节 |
| **ghd 完整下载** | `结果: {'done': 1}`，落盘 **105,060,795 字节**，与声明的 105,060,795 完全一致 |

→ UC 这一家是**完整验证过**的，不只是「接口能连」。

### F8. UC 链接走 CLI 曾报「分享不存在」（已修）

真实缺陷，实测复现：

- Provider 直接调用 → 列出 5 个文件，一切正常
- `dl-helper ls/link/get <同一个 UC 链接>` → **「解析失败：分享已失效: 分享不存在」**

根因不在 Provider，而在 `client_factory.make_client`：它是重构前的兼容垫片，

```python
if netdisk_of(share) == "baidu":
    return BaiduClient(...)
return QuarkClient(...)      # ← 其余全部当夸克
```

两家网盘时这是对的；加了三家新网盘后，**CLI 把它们的链接全塞给了夸克**。
而用户日常用的就是 CLI/托盘入口，所以这个缺陷比「Provider 没写」更致命。

### D9. `make_client` 改为统一走注册表
保留「认不出来退回夸克」的旧兜底语义，但已注册的网盘一律按注册表认领。
由 `win64/tests/test_cli_routing.py` 逐家守着：每个网盘的链接必须落到对应客户端类，
而不是 `QuarkClient`。

同时记录一个行为变化：**夸克现在也返回 `QuarkProvider`**（注册表里的薄适配器），
不再是裸 `QuarkClient`。两者接口一致，已逐条核对 CLI 只用到
`list_files` / `get_direct_link` / `download_headers` 三个协议成员。

## 六、已知未验证项

1. **蓝奏云 / 蓝奏云优享 / 小飞机盘**：接口都能连通（占位 key 会得到各自的业务
   错误，说明协议与签名链路是通的），但**没有用真实分享跑通完整下载**——
   手上没有可用的真实链接。
2. **蓝奏云 2026-10 改版**的 `/fn?` 内页签名：按页面自带的
   `wp_sign` / `ajaxdata` 解析，未用真实页面验证。
3. **蓝奏云错误页识别已验证**：真实访问不存在的分享，服务端回 200 + 「取消分享」
   页，解析器给出的是「分享已失效或文件已取消分享」，而不是静默返回 0 个文件。
4. **蓝奏云目录分享**的 `filemoreajax.php` 表单参数抠取：依赖页面 JS 结构，
   改版即失效（失败时给的是明确错误，不会静默出错）。
