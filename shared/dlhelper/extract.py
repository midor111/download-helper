from __future__ import annotations
import re
from dlhelper.core.netdisks import BY_NAME as NETDISKS_BY_NAME
from dlhelper.core.netdisks import NETDISKS, label_of, netdisk_of_url, supported_links_text
SHARE_PATTERN = re.compile(NETDISKS_BY_NAME["quark"].pattern, re.IGNORECASE)
BAIDU_PATTERN = re.compile(NETDISKS_BY_NAME["baidu"].pattern, re.IGNORECASE)
PWD_PATTERNS = (
    re.compile(r"[?&]pwd=([A-Za-z0-9]{1,8})", re.IGNORECASE),
    re.compile(r"(?:提取码|提取碼|密码|密碼|访问码|存取代码)\s*[:：=]?\s*([A-Za-z0-9]{1,8})"),
    re.compile(r"(?:pwd|passcode)\s*[:：=]\s*([A-Za-z0-9]{1,8})", re.IGNORECASE),
)
_PWD_QUERY = PWD_PATTERNS[0]
_PWD_NAMES = PWD_PATTERNS[1:]


class ShareRef:
    __slots__ = ("key", "password", "source", "netdisk")

    def __init__(self, key: str, password: str = "", source: str = "text", netdisk: str = "quark") -> None:
        self.key = key
        self.password = password
        self.source = source
        self.netdisk = netdisk

    @property
    def url(self) -> str:
        spec = NETDISKS_BY_NAME.get(self.netdisk or "quark")
        return f"https://pan.quark.cn/s/{self.key}" if spec is None else spec.url(self.key)

    def __str__(self) -> str:
        return self.url + (f"  码:{self.password}" if self.password else "")

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, ShareRef) and other.key == self.key
                and other.password == self.password and other.netdisk == self.netdisk)

    def __hash__(self) -> int:
        return hash((self.netdisk, self.key, self.password))


class ExtractResult:
    __slots__ = ("items", "reason", "raw_text")

    def __init__(self, items: list[ShareRef] | None = None, reason: str = "", raw_text: str = "") -> None:
        self.items = items if items is not None else []
        self.reason = reason
        self.raw_text = raw_text

    @property
    def ok(self) -> bool:
        return bool(self.items)


_NETDISK_HOSTS = (
    "pan.quark.cn", "pan.baidu.com", "drive.uc.cn", "fast.uc.cn", "ilanzou.com",
    "feijipan.com", "feijix.com", "lanzou.com", "lanzoui.com", "lanzoux.com", "lanzoup.com", "lanzn.com",
)
_LINK_MARKERS = (*_NETDISK_HOSTS, "http://", "https://")


def _clip_at_next_link(tail: str) -> str:
    for marker in _LINK_MARKERS:
        pos = tail.find(marker)
        if pos >= 0:
            tail = tail[:pos]
    return tail


def _clip_after_prev_link(head: str) -> str:
    nl = head.rfind("\n")
    if nl >= 0:
        head = head[nl + 1 :]
    for marker in _NETDISK_HOSTS:
        pos = head.rfind(marker)
        if pos >= 0:
            rest = head[pos:]
            space = rest.find(" ")
            head = rest[space:] if space >= 0 else ""
    return head


def _find_password(text: str, start: int, end: int) -> str:
    def plausible(candidate: str) -> bool:
        if not candidate or (candidate.isdigit() and len(candidate) > 4):
            return False
        return 1 <= len(candidate) <= 8

    link_text = text[start:end]
    query_start = link_text.find("?")
    if query_start >= 0:
        match = _PWD_QUERY.search(link_text[query_start:])
        if match and plausible(match.group(1)):
            return match.group(1)
    tail = _clip_at_next_link(text[end : min(len(text), end + 64)])
    for pattern in _PWD_NAMES:
        match = pattern.search(tail)
        if match and plausible(match.group(1)):
            return match.group(1)
    window_start = max(0, start - 48)
    head = _clip_after_prev_link(text[window_start:start])
    for pattern in _PWD_NAMES:
        match = pattern.search(head)
        if match and plausible(match.group(1)):
            return match.group(1)
    return ""


def netdisk_of(share: object) -> str:
    explicit = getattr(share, "netdisk", "")
    if explicit:
        return explicit
    target = getattr(share, "url", None) or str(share or "")
    return netdisk_of_url(target) or "quark"


def extract_from_text(text: str, *, source: str = "text") -> ExtractResult:
    if not text or not text.strip():
        return ExtractResult(reason="输入为空")
    items: list[ShareRef] = []
    seen: set[tuple[str, str, str]] = set()
    taken: list[tuple[int, int]] = []
    for spec in NETDISKS:
        pattern = _PATTERNS.get(spec.name) or re.compile(spec.pattern, re.IGNORECASE)
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < used_end and used_start < end for used_start, used_end in taken):
                continue
            taken.append((start, end))
            key = match.group(1)
            password = _find_password(text, start, end)
            ref = ShareRef(key=key, password=password, source=source, netdisk=spec.name)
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


_PATTERNS = {spec.name: re.compile(spec.pattern, re.IGNORECASE) for spec in NETDISKS}


def _qr_texts(path: str) -> list[str]:
    try:
        from dlhelper.qr import decode_qr_texts
    except ImportError:
        return []
    try:
        return decode_qr_texts(path)
    except Exception:  # noqa: BLE001
        return []


_PASSWORD_ONLY_RE = re.compile(
    r"(?:pwd|password|提取码|密码)\s*[:：=]?\s*([A-Za-z0-9]{4,8})", re.IGNORECASE
)


def find_loose_password(text: str) -> str:
    if not text:
        return ""
    match = _PASSWORD_ONLY_RE.search(text)
    return match.group(1) if match else ""


def _fill_passwords_from(target: ExtractResult, donor: ExtractResult) -> None:
    for item in target.items:
        if item.password:
            continue
        for other in donor.items:
            if other.password and other.netdisk == item.netdisk:
                item.password = other.password
                break


def extract_from_image(path: str, *, source: str = "image") -> ExtractResult:
    qr_texts = _qr_texts(path)
    qr_result: ExtractResult | None = None
    for text in qr_texts:
        result = extract_from_text(text, source=source)
        if result.ok:
            qr_result = result
            break
    ocr_error = ""
    ocr_text = ""
    try:
        from dlhelper.ocr import ocr_image_text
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
        if ocr_result is not None:
            _fill_passwords_from(qr_result, ocr_result)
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
    return extract_from_text(clipboard.text() or "", source="clipboard")
