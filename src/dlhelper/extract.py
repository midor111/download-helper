"""输入解析：从任意文本或图片里提取各网盘分享链接与提取码。

支持的输入形态（都是实测见过的真实格式）：
    我用夸克网盘给你分享了「夸克网盘使用指南.pdf」，点击链接或复制整段内容，
    打开「夸克APP」即可获取。 /~c9033cURCn~:/ 链接：https://pan.quark.cn/s/e7e9d4847ff7
    https://pan.quark.cn/s/abc123 提取码：abcd
    https://pan.quark.cn/s/abc123?pwd=abcd
    纯 key：e7e9d4847ff7（仅在明确要求时使用）

设计取舍：
- 链接形态只在 `core/netdisks.py` 定义一次，这里按那张表扫，不重复写正则。
  加网盘时「解析器支持了、输入解析没跟上」是踩过的坑（界面报「没有找到
  网盘分享链接」，其实解析器早就支持了）。
- 提取码必须邻近链接（同一行或紧邻的上下文），否则可能抓到无关数字。
- 图片先解二维码，再退回 OCR；两条都失败不抛异常，返回空结果并给出原因。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .core.netdisks import BY_NAME as NETDISKS_BY_NAME
from .core.netdisks import NETDISKS, label_of, netdisk_of_url, supported_links_text

# 链接形态统一来自 core/netdisks.py 的表，这里只是取引用。
SHARE_PATTERN = re.compile(NETDISKS_BY_NAME["quark"].pattern, re.IGNORECASE)
BAIDU_PATTERN = re.compile(NETDISKS_BY_NAME["baidu"].pattern, re.IGNORECASE)

# 提取码写法多样：提取码:abcd / 提取码 abcd / 密码：abcd / ?pwd=abcd / 码:abcd
PWD_PATTERNS = (
    re.compile(r"[?&]pwd=([A-Za-z0-9]{1,8})", re.IGNORECASE),
    re.compile(r"(?:提取码|提取碼|密码|密碼|访问码|存取代码)\s*[:：=]?\s*([A-Za-z0-9]{1,8})"),
    re.compile(r"(?:pwd|passcode)\s*[:：=]\s*([A-Za-z0-9]{1,8})", re.IGNORECASE),
)


@dataclass(slots=True)
class ShareRef:
    """一个解析出的分享引用。"""

    key: str
    password: str = ""
    source: str = "text"      # text / image / clipboard / drag
    netdisk: str = "quark"    # quark / baidu

    @property
    def url(self) -> str:
        """按网盘重建标准分享地址。

        必须逐家还原：不同网盘的路径形态不同（百度要 `1` 前缀、
        蓝奏云是一层路径、夸克是 `/s/`），用一条模板拼会拼出打不开的链接。
        """
        spec = NETDISKS_BY_NAME.get(self.netdisk or "quark")
        if spec is None:
            return f"https://pan.quark.cn/s/{self.key}"
        return spec.url(self.key)

    def __str__(self) -> str:
        return self.url + (f"  码:{self.password}" if self.password else "")

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, ShareRef)
            and other.key == self.key
            and other.password == self.password
            and other.netdisk == self.netdisk
        )

    def __hash__(self) -> int:
        return hash((self.netdisk, self.key, self.password))


@dataclass(slots=True)
class ExtractResult:
    """一次提取的完整结果，便于 UI 展示原因。"""

    items: list[ShareRef] = field(default_factory=list)
    reason: str = ""
    raw_text: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.items)


#: 判断「附近有没有另一条链接」用的标记。新加网盘要在这里补一个域，
#: 否则「夸克链接 + 换行 + UC 链接 提取码: xxxx」会把 UC 的提取码错配给夸克。
_NETDISK_HOSTS = (
    "pan.quark.cn",
    "pan.baidu.com",
    "drive.uc.cn",
    "fast.uc.cn",
    "ilanzou.com",
    "feijipan.com",
    "feijix.com",
    "lanzou.com",
    "lanzoui.com",
    "lanzoux.com",
    "lanzoup.com",
    "lanzn.com",
)

#: 截断窗口时也要认出来：http(s) 在最后，覆盖其余未列出的形态。
_LINK_MARKERS = (*_NETDISK_HOSTS, "http://", "https://")


def _clip_at_next_link(tail: str) -> str:
    """把窗口截到下一条分享链接之前，避免串到别的链接的提取码。"""
    for marker in _LINK_MARKERS:
        pos = tail.find(marker)
        if pos >= 0:
            tail = tail[:pos]
    return tail


def _clip_after_prev_link(head: str) -> str:
    """前置窗口只保留「上一条链接之后」的部分。

    注意不能直接把 head 从最后一条链接处截掉：
    「提取码 abcd 链接：https://...」里的提取码在链接**之前**，
    要保留下来。只有上一段里真的出现过并结束了的链接才需要裁掉。
    """
    # 首先要排除「上一行整条链接带着它自己的提取码」的情况：
    # 遇到换行就从最后一行开始看，避免把上一个链接的「提取码: xxxx」算进来。
    nl = head.rfind("\n")
    if nl >= 0:
        head = head[nl + 1 :]

    # 同一行内如果还残留链接本体，只保留其后部分
    for marker in _NETDISK_HOSTS:
        pos = head.rfind(marker)
        if pos >= 0:
            rest = head[pos:]
            space = rest.find(" ")
            if space >= 0:
                head = rest[space:]
            else:
                head = ""
    return head


def _find_password(text: str, start: int, end: int) -> str:
    """在链接附近找提取码。

    先看链接自身的 query，再看链接前后的有限窗口，避免抓到全文无关数字。
    """
    def plausible(candidate: str) -> bool:
        """提取码通常 4 位左右；纯数字超过 4 位多半是年份/分辨率/计数。"""
        if not candidate:
            return False
        if candidate.isdigit() and len(candidate) > 4:
            return False
        return 1 <= len(candidate) <= 8

    # 1) 链接自带的 ?pwd= 最可信
    #    只截 "?" 之后的部分：整段匹配会把路径里的字符也当成提取码
    #    （例如 .../s/abc12345 后面的空格与中文会被 [A-Za-z0-9] 规则放过）。
    link_text = text[start:end]
    query_start = link_text.find("?")
    if query_start >= 0:
        link_query = link_text[query_start:]
        for pattern in PWD_PATTERNS[:1]:
            match = pattern.search(link_query)
            if match and plausible(match.group(1)):
                return match.group(1)

    # 2) 链接后 64 字符（最常见：「链接：xxx 提取码：abcd」）
    #    必须在下一条链接处截断：否则「夸克链接 + 换行 + 百度链接 提取码: xxxx」
    #    会把百度那侧的提取码错配给夸克（实测踩到，表现为夸克报提取码错误）。
    tail = _clip_at_next_link(text[end : min(len(text), end + 64)])
    for pattern in PWD_PATTERNS[1:]:
        match = pattern.search(tail)
        if match and plausible(match.group(1)):
            return match.group(1)

    # 3) 链接前 48 字符（「提取码 abcd 链接：xxx」的写法）
    window_start = max(0, start - 48)
    head = _clip_after_prev_link(text[window_start:start])
    for pattern in PWD_PATTERNS[1:]:
        match = pattern.search(head)
        if match and plausible(match.group(1)):
            return match.group(1)

    return ""


def netdisk_of(share: object) -> str:
    """判断一个分享引用属于哪个网盘。

    网盘判断只在这里：命令行分流、界面文案都调它，避免各写一套字符串匹配。

    优先用对象自带的 `netdisk` 字段（`extract_from_text` 已经判定过）；
    拿不到才按 URL 反查。**不要**再用「是不是百度」这种二元判断：
    网盘已经不止两家，那样会把 UC / 蓝奏云全部当成夸克。
    """
    explicit = getattr(share, "netdisk", "")
    if explicit:
        return explicit
    target = getattr(share, "url", None) or str(share or "")
    return netdisk_of_url(target) or "quark"


def extract_from_text(text: str, *, source: str = "text") -> ExtractResult:
    """从文本里提取所有分享引用。"""
    if not text or not text.strip():
        return ExtractResult(reason="输入为空")

    items: list[ShareRef] = []
    seen: set[tuple[str, str, str]] = set()

    # 所有网盘共用同一套提取码规则，只是 pattern 与 netdisk 标识不同。
    #
    # 按「区间先到先得」认领，而不是每个正则各扫一遍全篇：
    # `ilanzou.com/s/XXX` 里有一整段 `lanzou.com/s/XXX`（`i` + `lanzou.com`），
    # 普通蓝奏云的正则必然能匹配上它，抠出来的 key 恰好也是 `XXX`——
    # 于是同一个链接产出两条结果，其中一条指向错误的网盘（实测踩到）。
    # 让先开始的那个区间占位，后来者只要有重叠就跳过。
    taken: list[tuple[int, int]] = []
    for spec in NETDISKS:
        pattern = re.compile(spec.pattern, re.IGNORECASE)
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < used_end and used_start < end for used_start, used_end in taken):
                continue
            taken.append((start, end))
            key = match.group(1)
            password = _find_password(text, start, end)
            ref = ShareRef(
                key=key, password=password, source=source, netdisk=spec.name,
            )
            marker = (ref.netdisk, ref.key, ref.password)
            if marker in seen:
                continue
            seen.add(marker)
            items.append(ref)

    if not items:
        return ExtractResult(
            reason=f"没有找到网盘分享链接（支持 {supported_links_text()}）",
            raw_text=text[:200],
        )
    return ExtractResult(items=items, raw_text=text[:200])


def _qr_texts(path: str) -> list[str]:
    """解二维码，任何失败都当成「没有二维码」。"""
    try:
        from .qr import decode_qr_texts
    except ImportError:   # 精简版没带 OpenCV
        return []
    try:
        return decode_qr_texts(path)
    except Exception:  # noqa: BLE001
        return []


# 独立提取码：文本里没有链接时，OCR 可能只读到「pwd:rh5v」「提取码 rh5v」
_PASSWORD_ONLY_RE = re.compile(
    r"(?:pwd|password|提取码|密码)\s*[:：=]?\s*([A-Za-z0-9]{4,8})",
    re.IGNORECASE,
)


def find_loose_password(text: str) -> str:
    """从一段没有链接的文本里抽出提取码。

    为什么要单独一个函数：extract_from_text 是「先找链接再找提取码」，
    没有链接就整个返回空。而真实分享截图里，二维码只放链接，
    提取码印在旁边的文字上——OCR 读到的正是这样一段「只有 pwd:rh5v」的文本，
    于是提取码被彻底丢掉（实测 2026-12-10）。
    """
    if not text:
        return ""
    match = _PASSWORD_ONLY_RE.search(text)
    return match.group(1) if match else ""


def _fill_passwords_from(target: ExtractResult, donor: ExtractResult) -> None:
    """用 donor 里的提取码补齐 target 中缺提取码的项。

    典型场景：二维码解出链接（无提取码），OCR 读到「pwd:rh5v」。
    两者是同一次识别，指向同一个分享，所以按 netdisk 对应即可。
    只在 donor 有、target 没有时补，不覆盖已经识别到的提取码。
    """
    for item in target.items:
        if item.password:
            continue
        for other in donor.items:
            if other.password and other.netdisk == item.netdisk:
                item.password = other.password
                break


def extract_from_image(path: str, *, source: str = "image") -> ExtractResult:
    """从图片里找出分享链接：先解二维码，再退回 OCR。

    顺序有依据（真实事故 2026-12-10）：用户选了一张分享截图，
    图里是二维码。只跑 OCR 时二维码被当成黑白方块，识别结果是一串乱码，
    界面看起来就是「点了没反应」。二维码本身 0.03 秒就能解出链接。

    两条路都失败时返回可读原因，绝不抛异常。
    """
    qr_texts = _qr_texts(path)

    # 两条路都要跑，不能二维码一命中就返回。
    # 实测（2026-12-10）：真实分享截图里二维码只放链接
    # （https://pan.baidu.com/s/1xxxx），提取码印在旁边的文字上（pwd: rh5v）。
    # 只认二维码会得到「有链接、没提取码」，用户还得手输提取码，
    # 而 OCR 明明已经把「pwd:rh5v」认出来了。
    qr_result: ExtractResult | None = None
    for text in qr_texts:
        result = extract_from_text(text, source=source)
        if result.ok:
            qr_result = result
            break

    ocr_error = ""
    ocr_text = ""
    try:
        from .ocr import ocr_image_text
    except ImportError as exc:
        ocr_error = f"OCR 模块不可用：{exc}"
    else:
        try:
            ocr_text = ocr_image_text(path)
        except Exception as exc:  # noqa: BLE001
            ocr_error = f"OCR 识别失败：{exc}"

    ocr_result: ExtractResult | None = None
    if ocr_text.strip():
        result = extract_from_text(ocr_text, source=source)
        if result.ok:
            ocr_result = result

    if qr_result is not None:
        # 二维码给了链接，但提取码常在 OCR 的文字里：补上去。
        if ocr_result is not None:
            _fill_passwords_from(qr_result, ocr_result)
        # OCR 那行没有链接（比如只有「pwd:rh5v」）时，ocr_result 是 None，
        # 但提取码还在 ocr_text 里，直接扫一遍补上。
        loose = find_loose_password(ocr_text)
        if loose:
            for item in qr_result.items:
                if not item.password:
                    item.password = loose
        return qr_result
    if ocr_result is not None:
        return ocr_result

    reasons: list[str] = []
    if qr_texts:
        shown = " / ".join(t[:60] for t in qr_texts[:2])
        reasons.append(f"二维码内容里没有网盘分享链接：{shown}")
    if ocr_error:
        reasons.append(ocr_error)
    if ocr_text.strip():
        reasons.append(f"图片识别到文字，但其中没有网盘分享链接。识别内容：{ocr_text[:120]}")
    elif not ocr_error:
        reasons.append("图片里既没有可解码的二维码，也没有识别到文字")
    if not reasons:
        reasons.append("图片里没有找到网盘分享链接")
    return ExtractResult(reason="；".join(reasons), raw_text=ocr_text[:200])


def extract_from_clipboard() -> ExtractResult:
    """从剪贴板取文本或图片。"""
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        return ExtractResult(reason=f"缺少 PySide6：{exc}")

    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return ExtractResult(reason="无法访问剪贴板")

    mime = clipboard.mimeData()
    if mime is not None and mime.hasImage():
        image = clipboard.image()
        if not image.isNull():
            from pathlib import Path
            import tempfile

            tmp = Path(tempfile.gettempdir()) / "dlhelper_clip.png"
            if image.save(str(tmp)):
                return extract_from_image(str(tmp), source="clipboard")
            return ExtractResult(reason="剪贴板图片保存失败")

    text = clipboard.text() or ""
    return extract_from_text(text, source="clipboard")