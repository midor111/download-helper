"""安卓布局的硬约束：主行动按钮不能被写成 0 宽，且必须真的被加进竖直页面。

真实事故（2026-12-14，用户真机截图）：
    「取直链并推给 Ghost Downloader」按钮用
        LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f)
    建好，然后 addView 到**竖直**的 fileList 里。

    weight 只在横向容器里瓜分宽度；放进竖直容器时它分配的是高度，
    而宽度被显式写成 0 —— 按钮成了 0 宽，界面上完全看不到。
    用户那边表现为「解析成功了、也勾选了，但找不到发送按钮」。

    v2 界面重置后，主按钮工厂是 ViewKit.kt 的 ctaButton（次按钮统一用 Widgets.kt 的 pillButton）。
    这条测试改盯新的两个工厂，并要求主按钮真的被放进竖直容器。
    静态测试盯不到运行时渲染，但能盯住“写错的那一刻”。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KOTLIN_DIR = REPO / "android" / "app" / "src" / "main" / "java" / "io" / "github" / "downloadhelper" / "mobile"
MAIN = KOTLIN_DIR / "MainActivity.kt"
VIEWKIT = KOTLIN_DIR / "ViewKit.kt"
PICKER = KOTLIN_DIR / "FilePickerPage.kt"

#: 「宽度写死为 0」的写法。weight 必须由父容器下发，不能写在控件自己身上。
_ZERO_WIDTH = re.compile(r"LayoutParams\(\s*0\s*,")


def _function_body(text: str, name: str) -> str:
    """取出某个函数的函数体（兼容扩展函数写法）。"""
    match = re.search(r"fun\s+(?:Context\.|MainActivity\.)?" + name + r"\(", text)
    if match is None:
        raise AssertionError("找不到函数 " + name)
    start = match.start()
    nxt = text.find("\ninternal fun ", start + 1)
    if nxt < 0:
        nxt = text.find("\nprivate fun ", start + 1)
    return text[start : nxt if nxt > 0 else len(text)]


def test_button_builders_never_hardcode_zero_width():
    """按钮工厂内部不许出现 0 宽。

    判据只盯按钮工厂，不是全文件：横向容器里用
    LayoutParams(0, height, weight) 是正确用法（由父容器分配宽度）。
    事故形态是「工厂造出的按钮自带 0 宽，再被放进竖直容器」。
    """
    text = VIEWKIT.read_text(encoding="utf-8")
    for name in ("ctaButton",):
        body = _function_body(text, name)
        assert not _ZERO_WIDTH.search(body), (
            name + " 内部不能把宽度写成 0：它会被加进竖直容器，"
            "weight 在竖直方向上分配的是高度，结果按钮 0 宽、完全不可见（真实事故）"
        )


def test_button_builders_are_self_contained_widthwise():
    """按钮工厂产出的控件必须自己就是整行宽，调用方不需要再补 layoutParams。"""
    text = VIEWKIT.read_text(encoding="utf-8")
    for name in ("ctaButton",):
        body = _function_body(text, name)
        assert "LayoutParams.MATCH_PARENT" in body, (
            name + " 必须用 MATCH_PARENT 撑满宽度："
            "用 weight 的话，被放进竖直容器时会变成 0 宽（真实事故）"
        )


def test_start_button_is_added_to_a_vertical_action_bar():
    """开始按钮必须真的被加进竖直的操作栏，而不是被塞进横向容器后失效。"""
    text = PICKER.read_text(encoding="utf-8")
    assert "fun buildActionBar" in text, "找不到文件选择页的操作栏构建"
    idx = text.find("bar.addView(a.ctaButton(")
    assert idx >= 0, "「开始下载」主按钮应通过 ctaButton 工厂加入竖直操作栏"
    tail = text[idx : idx + 200]
    assert "ic_send" in tail and "开始下载" in tail, "主按钮文案/图标与设计稿不一致"
    assert "orientation = LinearLayout.VERTICAL" in text[:idx], "操作栏必须是竖直方向（MATCH_PARENT 宽度才成立）"


def test_system_bars_insets_are_handled():
    """Android 15 强制 edge-to-edge：必须设置透明系统栏 + 深色图标 + inset padding。

    真实事故（2026-12-14 真机截图）：标题「设置」压进了状态栏（白字图标看不见），
    底部 Tab 被手势条压住错位。修法是 SystemBars.kt 里的 applyEdgeToEdge。
    """
    src = (KOTLIN_DIR / "SystemBars.kt").read_text(encoding="utf-8")
    for needle in (
        "setDecorFitsSystemWindows(window, false)",
        "isAppearanceLightStatusBars = true",
        "isAppearanceLightNavigationBars = true",
        "WindowInsetsCompat.Type.systemBars()",
        "displayCutout()",
        "updatePadding(left = bars.left, top = bars.top, right = bars.right, bottom = 0)",
        "findViewWithTag<View>(\"tabBar\")",
        "baseBottom + bars.bottom",
    ):
        assert needle in src, "SystemBars.kt 缺少系统栏适配： " + needle
    main = MAIN.read_text(encoding="utf-8")
    assert "applyEdgeToEdge(container)" in main, "MainActivity 必须在 onCreate 调用 applyEdgeToEdge"
    assert "fitsSystemWindows = true" not in main, (
        "不要再用 fitsSystemWindows：会和 inset 监听器叠加成双重 padding"
    )


def _pill_constants(widgets: str) -> dict:
    """从 Widgets.kt 读出 pillButton 的尺寸常量（测试按真实源码复算宽度）。"""
    out = {}
    for name in (
        "PILL_HEIGHT_DP", "PILL_PAD_H_DP", "PILL_ICON_DP", "PILL_ICON_GAP_DP", "PILL_LABEL_SP",
    ):
        m = re.search(r"internal const val " + name + r"\s*=\s*([0-9.]+)f?\s*$", widgets, re.M)
        assert m, "Widgets.kt 缺少尺寸常量 " + name
        out[name] = float(m.group(1))
    return out


def test_settings_action_buttons_share_one_baseline():
    """设置页「测试连接」与「改地址和令牌」必须在同一条水平线上：同一行、同高、等宽、垂直居中。

    真实事故（2026-12-14 真机截图）：两个框一高一低、图标贴左、右边文案折成两行。
    """
    text = (KOTLIN_DIR / "SettingsPage.kt").read_text(encoding="utf-8")
    assert 'pillButton("测试连接"' in text, "测试连接按钮应使用 pillButton"
    assert 'pillButton("改地址和令牌"' in text, "改地址和令牌按钮应使用 pillButton"
    assert "a.secondaryButton(" not in text, "不要用会换行的 compound-drawable 按钮承载多字中文文案（用 pillButton）"

    # 找到承载两个按钮的 row 定义，之后的两个按钮必须都走同一套等宽等高参数。
    idx = text.find("val row = LinearLayout(a)")
    assert idx >= 0, "找不到两个按钮所在的横向 row"
    tail = text[idx : idx + 1800]
    assert "gravity = Gravity.CENTER_VERTICAL" in tail, "row 必须垂直居中，否则两按钮按基线错位"
    assert "isBaselineAligned = false" in tail, "横向 LinearLayout 默认按基线对齐，必须显式关掉"
    assert "LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f)" in tail, (
        "两个按钮必须同为 0 宽 + weight=1 + 固定高度 PILL_HEIGHT_DP，才能等高、等宽、顶底对齐"
    )
    assert tail.count("half(") >= 2, "两个按钮都必须用同一套等宽等高 LayoutParams（half）"
    assert "a.dp(46)" not in tail, "不要在调用处另写高度，统一走 PILL_HEIGHT_DP"
    # 两个按钮的 tag 都还在，方便后续静态/动态定位。
    assert 'tag = "testConnBtn"' in tail and 'tag = "editConnBtn"' in tail


def test_settings_action_buttons_fit_narrow_screen_on_one_line():
    """360dp 常见窄屏下，6 字文案 + 图标 + 内边距必须放得进等宽的一半按钮；且单行、可自动缩字号。

    真实事故（2026-12-14 真机截图）：「改地址和令牌」被折成两行并裁切。
    """
    widgets = (KOTLIN_DIR / "Widgets.kt").read_text(encoding="utf-8")
    c = _pill_constants(widgets)
    body = _function_body(widgets, "pillButton")
    assert "isSingleLine = true" in body, "pillButton 的文案必须单行"
    assert "gravity = Gravity.CENTER" in body, "图标+文字应作为一组居中，而不是贴着左边缘"
    assert "setAutoSizeTextTypeUniformWithConfiguration" in body, "字体放大时要能自动缩字号，防止裁字"
    assert "maxWidth" in body, "必须把文案最大宽度约束在按钮剩余空间内，autosize 才会生效"

    # 360dp 屏宽：body 左右各 22，card 左右各 20 → 一行 276；两按钮等宽、间距 10 → 每枚 133。
    screen_dp = 360
    page_pad = 22 * 2
    card_pad = 20 * 2
    gap = 10
    screen = (KOTLIN_DIR / "SettingsPage.kt").read_text(encoding="utf-8")
    assert "a.dp(22), a.dp(4), a.dp(22), a.dp(14)" in screen, "body 横向 padding 变了，请同步本测试的宽度预算"
    assert "setPadding(a.dp(20), a.dp(20), a.dp(20), a.dp(20))" in screen, "conn card padding 变了，请同步本测试的宽度预算"
    assert "half(a.dp(10))" in screen and "half(0)" in screen, "按钮间距变了，请同步本测试的宽度预算"
    button_dp = (screen_dp - page_pad - card_pad - gap) / 2
    content_dp = button_dp - c["PILL_PAD_H_DP"] * 2
    text_avail = content_dp - c["PILL_ICON_DP"] - c["PILL_ICON_GAP_DP"]
    # 字号已按真机反馈调小一号（12sp）：预算必须比调小前更宽松，且仍有余量。
    assert c["PILL_LABEL_SP"] <= 12.5, "字号应调小到 12sp 一档（2026-12-14 真机反馈）"
    label = "改地址和令牌"  # 最长的那个（6 字）
    # 汉字按 1em 估算，外加字距（letterSpacing = em 倍数）。
    text_need = len(label) * c["PILL_LABEL_SP"]
    assert text_need <= text_avail, (
        f"{label} 最长 {text_need:.1f}dp > 可用 {text_avail:.1f}dp（按钮 {button_dp:.1f}dp），窄屏会裁字；"
        "请调小 PILL_LABEL_SP / PILL_PAD_H_DP / PILL_ICON_DP"
    )
