package io.github.downloadhelper.mobile

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.widget.SwitchCompat

/** 顶部圆角、底部平直的“纸张”底。 */
internal fun Context.sheetBg(): GradientDrawable = GradientDrawable().apply {
    shape = GradientDrawable.RECTANGLE
    setColor(Palette.SURFACE)
    cornerRadii = floatArrayOf(
        dp(30).toFloat(), dp(30).toFloat(), dp(30).toFloat(), dp(30).toFloat(),
        0f, 0f, 0f, 0f,
    )
}

/** 小圆点（状态指示）。 */
internal fun Context.dot(color: Int, sizeDp: Int = 7): View = View(this).apply {
    background = GradientDrawable().apply {
        shape = GradientDrawable.OVAL
        setColor(color)
    }
    layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
}

/** GD 连接胶囊：● GD 已连接 / 未连上 / 未配置。 */
internal fun Context.connChip(): LinearLayout {
    val activity = this as MainActivity
    val (text, fg, bg, stroke) = when (activity.gdState) {
        MainActivity.GdState.CONNECTED -> Quad("GD 已连接", Palette.OK, Palette.OK_SOFT, null)
        MainActivity.GdState.OFFLINE -> Quad("GD 未连上", Palette.WARN, Palette.WARN_SOFT, null)
        MainActivity.GdState.UNCONFIGURED -> Quad("GD 未配置", Palette.INK2, Palette.CHIP_BG, Palette.LINE)
    }
    return LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        setPadding(dp(12), 0, dp(13), 0)
        background = rounded(bg, 16, stroke)
        layoutParams = LinearLayout.LayoutParams(WRAP, dp(32))
        addView(dot(fg, 7), LinearLayout.LayoutParams(dp(7), dp(7)).apply { marginEnd = dp(7) })
        addView(textView(text, 12.5f, fg, 600, 0.005f))
    }
}

internal data class Quad(val text: String, val fg: Int, val bg: Int, val stroke: Int?)

/** 底部 Tab 栏：下载 / 队列 / 设置。 */
internal fun Context.tabBar(active: Int): LinearLayout {
    val activity = this as MainActivity
    val bar = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        setBackgroundColor(Palette.SURFACE)
        setPadding(dp(12), dp(8), dp(12), dp(12))
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
        tag = "tabBar"
    }
    data class Tab(val page: Int, val icon: Int, val label: String)
    val tabs = listOf(
        Tab(MainActivity.PAGE_HOME, R.drawable.ic_inbox, "下载"),
        Tab(MainActivity.PAGE_QUEUE, R.drawable.ic_list, "队列"),
        Tab(MainActivity.PAGE_SETTINGS, R.drawable.ic_settings, "设置"),
    )
    tabs.forEach { t ->
        val on = t.page == active
        val tab = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, dp(8), 0, 0)
            layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
            isClickable = true
            setOnClickListener { activity.showPage(t.page) }
            background = ripple(null, 18, 0x1A2F6BFF)
        }
        val pill = FrameLayout(this).apply {
            background = if (on) rounded(Palette.ACCENT_SOFT, 15, 0x1F2F6BFF) else null
            layoutParams = LinearLayout.LayoutParams(dp(54), dp(30))
        }
        val icon = icon(t.icon, 23, if (on) Palette.ACCENT else Palette.INK3)
        (icon.layoutParams as LinearLayout.LayoutParams).gravity = Gravity.CENTER
        pill.addView(icon)
        tab.addView(pill)
        tab.addView(textView(t.label, 11.5f, if (on) Palette.ACCENT else Palette.INK3, if (on) 700 else 600, 0.02f, Gravity.CENTER).apply {
            layoutParams = LinearLayout.LayoutParams(WRAP, WRAP).apply { topMargin = dp(5) }
        })
        bar.addView(tab)
    }
    return bar
}

/** 小卡片的通用外壳。 */
internal fun Context.card(margins: Boolean = true, build: LinearLayout.() -> Unit): LinearLayout =
    LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = rounded(Palette.SURFACE, 22, Palette.LINE_SOFT)
        elevation = dp(1).toFloat()
        setPadding(dp(20), dp(18), dp(20), dp(18))
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { if (margins) bottomMargin = dp(14) }
        build()
    }

/**
 * 药丸形操作按钮：图标 + 文字作为一组水平居中，不再用 TextView 的 compound drawable
 * （那样图标会贴在左边缘、窄屏文字会换行被裁）。
 * 宽度由父容器通过 layoutParams 的 weight 下发；本函数不写死宽度。
 *
 * 尺寸是算过的：360dp 屏宽下，设置页两枚按钮等宽平分，每枚约 133dp；
 * 右侧“改地址和令牌”6 个汉字 + 图标 + 间距必须 <= 133dp 才不会被挤到换行/裁切。
 * 2026-12-14 用户真机反馈后字号由 13sp 调小一号到 12sp，留出富余量；
 * 内边距、图标、字号统一定在这里，测试会按这组常量复算预算。
 */
internal const val PILL_HEIGHT_DP = 46
internal const val PILL_PAD_H_DP = 6
internal const val PILL_ICON_DP = 16
internal const val PILL_ICON_GAP_DP = 6
internal const val PILL_LABEL_SP = 12f
internal const val PILL_LABEL_MIN_SP = 9.5f
internal const val PILL_LETTER_SPACING = 0.008f

internal class PillButton(val root: LinearLayout, val label: TextView)

internal fun Context.pillButton(
    text: String,
    iconRes: Int,
    primary: Boolean,
    onClick: () -> Unit,
): PillButton {
    val bg = if (primary) {
        gradient(Palette.ACCENT_HI, Palette.ACCENT_LO, 14)
    } else {
        gradient(0xFFFFFFFF.toInt(), 0xFFFAFBFD.toInt(), 14, Palette.LINE)
    }
    val label = textView(
        text, PILL_LABEL_SP, if (primary) Color.WHITE else Palette.INK,
        600, PILL_LETTER_SPACING, Gravity.CENTER,
    ).apply {
        isSingleLine = true
        maxLines = 1
        // 系统字体放大时自动缩到能放下为止（9.5~12sp），不换行、不裁字。
        setAutoSizeTextTypeUniformWithConfiguration(
            PILL_LABEL_MIN_SP.toInt(), PILL_LABEL_SP.toInt(), 1, TypedValue.COMPLEX_UNIT_SP,
        )
    }
    val iconBox = dp(PILL_ICON_DP + PILL_ICON_GAP_DP)
    val padH = dp(PILL_PAD_H_DP)
    val root = LinearLayout(this).apply {
        orientation = HORIZONTAL_ROW
        gravity = Gravity.CENTER
        minimumHeight = dp(PILL_HEIGHT_DP)
        setPadding(padH, 0, padH, 0)
        isClickable = true
        background = ripple(bg, 14, if (primary) 0x33FFFFFF else 0x1F2F6BFF)
        setOnClickListener { onClick() }
        addView(icon(iconRes, PILL_ICON_DP, if (primary) Color.WHITE else Palette.INK).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(PILL_ICON_GAP_DP)
        })
        addView(label)
        // 宽度变化时给文案一个不超过按钮剩余空间的 maxWidth，自动缩字号才会生效；
        // 不设权重，图标+文字仍作为一组居中。
        addOnLayoutChangeListener { v, _, _, _, _, _, _, _, _ ->
            val avail = v.width - padH * 2 - iconBox
            if (avail > 0 && label.maxWidth != avail) label.maxWidth = avail
        }
    }
    return PillButton(root, label)
}

private const val HORIZONTAL_ROW = LinearLayout.HORIZONTAL

/** 设置页的一行：标题 + 说明 + 右侧值/箭头。 */
internal fun Context.settingRow(
    title: String,
    subtitle: String,
    value: String? = null,
    valueColor: Int = Palette.INK2,
    onClick: (() -> Unit)? = null,
    trailing: View? = null,
): LinearLayout = LinearLayout(this).apply {
    orientation = LinearLayout.HORIZONTAL
    gravity = Gravity.CENTER_VERTICAL
    setPadding(dp(2), dp(14), dp(2), dp(14))
    if (onClick != null) {
        isClickable = true
        background = ripple(null, 12)
        setOnClickListener { onClick() }
    }
    val col = LinearLayout(this@settingRow).apply {
        orientation = LinearLayout.VERTICAL
        layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
    }
    col.addView(textView(title, 15f, Palette.INK, 600, 0.005f))
    col.addView(textView(subtitle, 12f, Palette.INK3, 400, 0.005f).apply {
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = dp(4) }
        setLineSpacing(0f, 1.25f)
    })
    addView(col)
    when {
        trailing != null -> addView(trailing)
        value != null -> {
            val v = LinearLayout(this@settingRow).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(WRAP, WRAP).apply { marginStart = dp(10) }
            }
            v.addView(textView(value, 13.5f, valueColor, 500, 0.005f))
            if (onClick != null) {
                v.addView(icon(R.drawable.ic_chevron_right, 17, Palette.INK3).apply {
                    (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4)
                })
            }
            addView(v)
        }
    }
}

/** 网盘标识（历史列表与队列用）：短字 + 渐变底色。 */
internal fun netdiskMark(netdisk: String): Triple<String, Int, Int> = when (netdisk) {
    "quark" -> Triple("夸", 0xFF4C86FF.toInt(), 0xFF2563EB.toInt())
    "baidu" -> Triple("百", 0xFF8B6DFF.toInt(), 0xFF5B43E8.toInt())
    "uc" -> Triple("U", 0xFF2DD4BF.toInt(), 0xFF0E9488.toInt())
    "lanzou" -> Triple("蓝", 0xFF22C2AE.toInt(), 0xFF0E9488.toInt())
    "ilanzou" -> Triple("享", 0xFFF59E0B.toInt(), 0xFFD97706.toInt())
    "feijipan" -> Triple("飞", 0xFFF472B6.toInt(), 0xFFDB2777.toInt())
    else -> Triple("网", 0xFF8291A6.toInt(), 0xFF5D6B80.toInt())
}

/** 字节数 → 人类可读（如 3.81 GB）。 */
internal fun humanSize(bytes: Long): String {
    if (bytes <= 0) return ""
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    var v = bytes.toDouble()
    var i = 0
    while (v >= 1024 && i < units.size - 1) {
        v /= 1024.0
        i += 1
    }
    return if (i == 0) "${bytes} B" else String.format(java.util.Locale.US, "%.2f %s", v, units[i])
}

/** 设置类页面里的输入字段：标题 + 圆角输入框，返回 EditText，parent 是整块 View。 */
internal fun Context.loginField(title: String, hint: String, number: Boolean = false): android.widget.EditText {
    val wrap = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = dp(10) }
    }
    wrap.addView(textView(title, 12.5f, Palette.INK2, 600, 0.01f).apply {
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = dp(5) }
    })
    val et = android.widget.EditText(this).apply {
        this.hint = hint
        setHintTextColor(0xFF9AA4B5.toInt())
        setTextColor(Palette.INK)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
        isSingleLine = true
        if (number) inputType = android.text.InputType.TYPE_CLASS_NUMBER
        background = rounded(0xFFF5F7FA.toInt(), 12, Palette.LINE)
        setPadding(dp(12), dp(11), dp(12), dp(11))
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
    }
    wrap.addView(et)
    return et
}
