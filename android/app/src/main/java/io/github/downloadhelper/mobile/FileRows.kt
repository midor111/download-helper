package io.github.downloadhelper.mobile

import android.graphics.Color
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import org.json.JSONObject

/**
 * 文件清单里的行。
 *
 * 单独成文件的原因与 BridgeSettings 一样：MainActivity 已顶到 20KB 单文件上限。
 * 这些是纯展示构件，不含业务判断，放在一起也不会与主流程抢位置。
 *
 * 注意默认不勾选：桌面版就是这个约定，避免用户误下一整批。
 */
fun MainActivity.fileRow(
    f: JSONObject,
    onChecked: (Boolean) -> Unit,
): Pair<View, CheckBox> {
    val row = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        setPadding(0, dp(10), 0, dp(10))
        gravity = Gravity.CENTER_VERTICAL
    }
    val check = CheckBox(this)
    // 复选框本身没有文字，读屏软件只能念「复选框」。补上它选的是哪个文件。
    check.contentDescription = "选择 " + f.optString("name")
    val name = TextView(this).apply {
        text = f.optString("name")
        textSize = 14f
        setTextColor(ContextCompat.getColor(this@fileRow, R.color.ink))
    }
    val info = TextView(this).apply {
        text = f.optString("size_text")
        textSize = 12f
        setTextColor(ContextCompat.getColor(this@fileRow, R.color.muted))
    }
    val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    col.addView(name)
    col.addView(info)
    row.addView(
        check,
        LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        ),
    )
    row.addView(col, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
    check.setOnCheckedChangeListener { _, isChecked -> onChecked(isChecked) }
    return row to check
}

/** 需要显式说明的限制（例如「这家的直链必须带请求头」），不能只写在状态栏里。 */
fun MainActivity.warningRow(text: String): View = TextView(this).apply {
    this.text = "⚠ " + text
    textSize = 13f
    setTextColor(ContextCompat.getColor(this@warningRow, R.color.warn))
    setPadding(dp(10), dp(10), dp(10), dp(10))
    background = fill(Color.parseColor("#FFF6E5"), dp(8).toFloat())
}