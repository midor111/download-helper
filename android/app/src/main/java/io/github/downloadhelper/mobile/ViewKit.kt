package io.github.downloadhelper.mobile

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * 视觉基元：颜色、圆角、渐变、水波纹、文字与按钮工厂。
 *
 * 视觉 token 与组件工厂：中性冷灰底 + 信号蓝 + 柔光渐变（原 v2 设计稿已落为这里的代码，草稿已移除）。
 * 所有页面只从这里取 token，不在业务代码里写死色值，改主题只改这一处。
 */

/** 全局色板（v2）。 */
object Palette {
    const val BG = 0xFFF1F3F7.toInt()
    const val SURFACE = 0xFFFFFFFF.toInt()
    const val INK = 0xFF0F1520.toInt()
    const val INK2 = 0xFF4A5668.toInt()
    const val INK3 = 0xFF7F8A9C.toInt()
    const val LINE = 0xFFE4E8EF.toInt()
    const val LINE_SOFT = 0xFFEEF1F5.toInt()
    const val ACCENT = 0xFF2F6BFF.toInt()
    const val ACCENT_HI = 0xFF4382FF.toInt()
    const val ACCENT_LO = 0xFF2563EB.toInt()
    const val ACCENT_SOFT = 0xFFEBF1FF.toInt()
    const val ACCENT_TEXT = 0xFF1F55E0.toInt()
    const val BTN_OFF = 0xFFEBEFF6.toInt()
    const val BTN_OFF_TEXT = 0xFF586578.toInt()
    const val CHIP_BG = 0xFFF0F2F7.toInt()
    const val CHIP_TEXT = 0xFF3D4859.toInt()
    const val OK = 0xFF0E7A55.toInt()
    const val OK_SOFT = 0xFFE3F5EC.toInt()
    const val WARN = 0xFF8F5305.toInt()
    const val WARN_SOFT = 0xFFFFF4E2.toInt()
    const val ERR = 0xFFB42318.toInt()
    const val ERR_SOFT = 0xFFFDECEA.toInt()
    const val SNACK_BG = 0xFF1F2735.toInt()
    const val SNACK_ACTION = 0xFF8FB4FF.toInt()
    const val SNACK_OK = 0xFF5FE0AB.toInt()
    const val SNACK_WARN = 0xFFFFC66B.toInt()
    const val SNACK_ERR = 0xFFFF9A8F.toInt()
}

/** 消息语气：只影响图标/文字颜色，不整行染色。 */
enum class Tone { OK, INFO, WARN, ERROR }

internal fun Context.dp(v: Int): Int = (v * resources.displayMetrics.density + 0.5f).toInt()

/** 圆角实心（或描边）底。 */
internal fun Context.rounded(color: Int, radiusDp: Int, stroke: Int? = null, strokeDp: Int = 1): GradientDrawable =
    GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        setColor(color)
        cornerRadius = dp(radiusDp).toFloat()
        if (stroke != null) setStroke(dp(strokeDp).coerceAtLeast(1), stroke)
    }

/** 垂直渐变底，可选 1px 描边。 */
internal fun Context.gradient(
    top: Int,
    bottom: Int,
    radiusDp: Int,
    stroke: Int? = null,
): GradientDrawable = GradientDrawable(
    GradientDrawable.Orientation.TOP_BOTTOM,
    intArrayOf(top, bottom),
).apply {
    shape = GradientDrawable.RECTANGLE
    cornerRadius = dp(radiusDp).toFloat()
    if (stroke != null) setStroke(dp(1).coerceAtLeast(1), stroke)
}

/** 水波纹反馈（按下时有涟漪，不再是一块“死”的色块）。 */
internal fun Context.ripple(content: Drawable?, radiusDp: Int, color: Int = 0x262F6BFF): RippleDrawable {
    val mask = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        setColor(Color.WHITE)
        cornerRadius = dp(radiusDp).toFloat()
    }
    return RippleDrawable(ColorStateList.valueOf(color), content, mask)
}

internal fun Context.typeface(weight: Int): Typeface = when {
    weight >= 700 -> Typeface.create("sans-serif", Typeface.BOLD)
    weight >= 500 -> Typeface.create("sans-serif-medium", Typeface.NORMAL)
    else -> Typeface.create("sans-serif", Typeface.NORMAL)
}

/** 文字工厂：所有文字样式都走这里，保证字重/字距一致。 */
internal fun Context.textView(
    label: String,
    sizeSp: Float,
    color: Int,
    weight: Int = 400,
    letterSpacingEm: Float = 0f,
    gravity: Int = Gravity.START,
): TextView = TextView(this).apply {
    text = label
    setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
    setTextColor(color)
    typeface = this@textView.typeface(weight)
    if (letterSpacingEm != 0f) letterSpacing = letterSpacingEm
    this.gravity = gravity
    includeFontPadding = false
}

/** 图标：从 drawable 矢量取图并着色。 */
internal fun Context.icon(resId: Int, sizeDp: Int, tint: Int): ImageView = ImageView(this).apply {
    setImageResource(resId)
    imageTintList = ColorStateList.valueOf(tint)
    scaleType = ImageView.ScaleType.FIT_CENTER
    layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
}

internal const val MATCH = ViewGroup.LayoutParams.MATCH_PARENT
internal const val WRAP = ViewGroup.LayoutParams.WRAP_CONTENT

/**
 * 主行动按钮（“开始下载”）。
 *
 * **宽度必须是 MATCH_PARENT**：真实事故里把 0 宽 + weight 的按钮加进竖直容器，
 * 按钮变成 0 宽、用户完全看不见（见 docs/android-selfcheck.md）。
 * 这里在工厂内部就写死整行宽，调用方只负责把它放进**竖直**容器。
 */
internal fun Context.ctaButton(label: String, iconRes: Int? = null, onClick: () -> Unit): TextView {
    val bg = gradient(Palette.ACCENT_HI, Palette.ACCENT_LO, 18)
    return textView(label, 17f, Color.WHITE, 700, 0.035f, Gravity.CENTER).apply {
        setOnClickListener { onClick() }
        isClickable = true
        isFocusable = true
        if (iconRes != null) {
            setCompoundDrawablesRelativeWithIntrinsicBounds(iconRes, 0, 0, 0)
            compoundDrawablePadding = dp(9)
            compoundDrawableTintList = ColorStateList.valueOf(Color.WHITE)
        }
        minHeight = dp(54)
        setPadding(dp(20), 0, dp(20), 0)
        background = ripple(bg, 18, 0x33FFFFFF)
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(54))
    }
}

/** 小号筛选 chip（全选 / 全不选 / 反选 / 只选筛选结果）。 */
internal fun Context.chip(label: String, onClick: () -> Unit): TextView =
    textView(label, 13f, Palette.CHIP_TEXT, 600, 0.01f, Gravity.CENTER).apply {
        isSingleLine = true
        setOnClickListener { onClick() }
        isClickable = true
        background = ripple(gradient(0xFFF3F5F9.toInt(), 0xFFEEF1F6.toInt(), 11), 11)
        layoutParams = LinearLayout.LayoutParams(0, dp(36), 1f).apply {
            marginStart = dp(4)
            marginEnd = dp(4)
        }
    }

/** 1dp 细分隔线。 */
internal fun Context.hairline(color: Int = Palette.LINE_SOFT): View = View(this).apply {
    setBackgroundColor(color)
    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1).coerceAtLeast(1))
}
