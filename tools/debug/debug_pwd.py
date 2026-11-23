"""调试：为什么 2023 被当成密码。"""
import re
import sys

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from dlhelper.extract import PWD_PATTERNS, SHARE_PATTERN, _find_password

text = "https://pan.quark.cn/s/abc12345 提取码：2023"
m = SHARE_PATTERN.search(text)
print("链接:", m.group(0), "start=", m.start(), "end=", m.end())
print("tail:", repr(text[m.end():]))
print("find_password ->", repr(_find_password(text, m.start(), m.end())))
print()

for i, p in enumerate(PWD_PATTERNS):
    for match in p.finditer(text):
        print(f"pattern[{i}] matched {match.group(1)!r} at {match.start()}")
