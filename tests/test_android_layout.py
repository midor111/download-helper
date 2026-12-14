"""安卓布局的硬约束：按钮不能被写成 0 宽。

真实事故（2026-12-14，用户真机截图）：
    「取直链并推给 Ghost Downloader」按钮用
        LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f)
    建好，然后 addView 到**竖直**的 fileList 里。

    weight 只在横向容器里瓜分宽度；放进竖直容器时它分配的是高度，
    而宽度被显式写成 0 —— 按钮成了 0 宽，界面上完全看不到。
    用户那边表现为「解析成功了、也勾选了，但找不到发送按钮」。

    构建绿、单元测试绿、安装也正常，只有真机截图能看出来。
    所以这条测试盯的是**源码里的布局写法**，而不是运行时——
    我们跑不到真机的 UI 线程，但写错的那一刻是可以被静态逮住的。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KOTLIN_DIR = REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile"
MAIN = KOTLIN_DIR / "MainActivity.kt"
#: 按钮工厂住在 ViewKit.kt（从 MainActivity 拆出来，免得主流程顶到 20KB）。
VIEWKIT = KOTLIN_DIR / "ViewKit.kt"

#: 「宽度写死为 0」的写法。weight 必须由父容器下发，不能写在控件自己身上。
_ZERO_WIDTH = re.compile(r"LayoutParams\(\s*0\s*,")


def _function_body(text: str, name: str) -> str:
    """取出某个函数的函数体。

    注意要兼容扩展函数写法 `fun MainActivity.primaryButton(...)`：
    直接找 "fun primaryButton(" 是找不到的（这条测试自己踩过一次）。
    """
    match = re.search(r"fun\s+(?:MainActivity\.)?" + name + r"\(", text)
    if match is None:
        raise AssertionError("找不到函数 " + name)
    start = match.start()
    nxt = text.find("\ninternal fun ", start + 1)
    if nxt < 0:
        nxt = text.find("\nprivate fun ", start + 1)
    return text[start : nxt if nxt > 0 else len(text)]


def test_button_builders_never_hardcode_zero_width():
    """按钮工厂内部不许出现 0 宽度。

    注意判据只盯**按钮工厂**，不是全文件：横向容器里用
    `LayoutParams(0, WRAP_CONTENT, weight)` 是**正确**用法
    （由父容器分配宽度），不能一棍子打死。
    事故的形态是「工厂造出的按钮自带 0 宽，再被放进竖直容器」。
    """
    text = VIEWKIT.read_text(encoding="utf-8")
    for name in ("primaryButton", "secondaryButton"):
        body = _function_body(text, name)
        assert not _ZERO_WIDTH.search(body), (
            name + " 内部不能把宽度写成 0：它会被加进竖直容器，"
            "weight 在竖直方向上分配的是高度，结果按钮 0 宽、完全不可见（真实事故）"
        )


def test_button_builders_are_self_contained_widthwise():
    """按钮工厂产出的控件必须自己就是整行宽，调用方不需要再补 layoutParams。"""
    text = VIEWKIT.read_text(encoding="utf-8")
    for name in ("primaryButton", "secondaryButton"):
        body = _function_body(text, name)
        assert "MATCH_PARENT" in body, (
            name + " 必须用 MATCH_PARENT 撑满宽度："
            "用 weight 的话，被放进竖直容器时会变成 0 宽（真实事故）"
        )


def test_send_button_is_added_to_a_vertical_list():
    """发送按钮必须真的被加到界面上，而且是以整行宽的方式加。"""
    text = MAIN.read_text(encoding="utf-8")
    assert "sendButton()" in text, "找不到发送按钮的构建"
    # 发送按钮的 addView 必须带 MATCH_PARENT
    idx = text.find("val send = sendButton()")
    assert idx >= 0, "发送按钮应先用局部变量接住，再显式 addView（便于给出整行宽参数）"
    chunk = text[idx : idx + 400]
    assert "MATCH_PARENT" in chunk, "发送按钮 addView 时必须是 MATCH_PARENT 宽"