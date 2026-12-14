package io.github.downloadhelper.mobile

import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat

/**
 * 界面的视觉构件：尺寸换算、圆角底、卡片、按钮。
 *
 * 单独成文件的原因：MainActivity 承担主流程（解析 → 勾选 → 推送），
 * 而这些是纯样式、不含业务判断。放在一起会把主流程挤到 20KB 上限，
 * 每次改一处按钮都要先挪别的东西。
 *
 * 改这里时注意 `test_android_layout.py`：按钮必须自己就是整行宽，
 * 不许在工厂内部把宽度写成 0（见下面对 [primaryButton] 的说明）。
 */

/** dp 转像素。整个界面只用这一处换算，避免各处写法不一。 */
internal fun MainActivity.dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

/** 圆角实心底。明亮扁平风格的“扁平偏移底面”就靠它。 */
internal fun MainActivity.fill(color: Int, radius: Float): GradientDrawable =
    GradientDrawable().apply {
        setColor(color)
        cornerRadius = radius
    }

/** 白实心卡片：细彩边 + 圆角，是这一屏的主要容器。 */
internal fun MainActivity.card(): LinearLayout {
    val box = LinearLayout(this)
    box.orientation = LinearLayout.VERTICAL
    box.background = GradientDrawable().apply {
        setColor(Color.WHITE)
        cornerRadius = dp(16).toFloat()
        // 边线用主题色，而不是灰色：明亮扁平靠彩色边线区分职责。
        setStroke(dp(1), ContextCompat.getColor(this@card, R.color.card_border))
    }
    val pad = dp(16)
    box.setPadding(pad, pad, pad, pad)
    box.layoutParams = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT,
        ViewGroup.LayoutParams.WRAP_CONTENT,
    ).apply { bottomMargin = dp(12) }
    return box
}

/** 卡片内的小标题。 */
internal fun MainActivity.label(text: String): TextView = TextView(this).apply {
    this.text = text
    setTextColor(ContextCompat.getColor(this@label, R.color.ink))
    textSize = 16f
    setPadding(0, 0, 0, dp(8))
}

/**
 * 主按钮。
 *
 * **宽度必须是 MATCH_PARENT。** 真实事故（2026-12-14，用户真机截图）：
 * 这里原先写的是 `LayoutParams(0, WRAP_CONTENT, 1f)`，而按钮被 addView 到
 * **竖直**的 fileList 里。weight 只在横向容器里分配宽度；竖直容器里它分配
 * 高度，宽度被显式写成 0 —— 按钮成了 0 宽，界面上完全看不到。
 * 用户看到的是「文件解析出来了、也勾选了，但找不到发送」。
 *
 * 需要平分宽度时由**父容器**下发 weight，不要写死在按钮自己身上。
 */
internal fun MainActivity.primaryButton(text: String, onClick: () -> Unit): Button =
    Button(this).apply {
        this.text = text
        isAllCaps = false
        textSize = 15f
        setTextColor(Color.WHITE)
        background = fill(ContextCompat.getColor(this@primaryButton, R.color.accent), dp(10).toFloat())
        setOnClickListener { onClick() }
        layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        )
    }

/** 次按钮。与主按钮同样的宽度约定，只是白底彩边。 */
internal fun MainActivity.secondaryButton(text: String, onClick: () -> Unit): Button =
    Button(this).apply {
        this.text = text
        isAllCaps = false
        textSize = 15f
        setTextColor(ContextCompat.getColor(this@secondaryButton, R.color.accent))
        background = fill(Color.WHITE, dp(10).toFloat()).apply {
            setStroke(dp(1), ContextCompat.getColor(this@secondaryButton, R.color.accent))
        }
        setOnClickListener { onClick() }
        layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        )
    }