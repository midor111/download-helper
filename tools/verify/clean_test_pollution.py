"""清理被测试污染的真实界面配置（只删一个已知文件）。"""
import json
import sys
from pathlib import Path

target = Path.home() / ".dlhelper" / "ui.json"
if target.exists():
    print("清理前内容:", target.read_text(encoding="utf-8").strip()[:200])
    target.unlink()
    print("已删除:", target)
else:
    print("不存在，无需清理:", target)
