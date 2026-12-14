package io.github.downloadhelper.mobile

import android.content.Context
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.CheckBox
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject

/**
 * 文件清单行与提示条。
 *
 * 视觉：选中的行进浅蓝底 + 蓝色实心勾，文件类型做同色系渐变方块；
 * 默认仍不勾选（与桌面版一致，避免误下一整批）。
 */

/** 文件类型 → (短标签, 渐变顶色, 渐变底色)。 */
internal fun extBadge(name: String): Triple<String, Int, Int> {
    val ext = name.substringAfterLast('.', "").lowercase()
    return when (ext) {
        "pdf" -> Triple("PDF", 0xFFFF6B6B.toInt(), 0xFFE0353B.toInt())
        "mkv" -> Triple("MKV", 0xFF5B93FF.toInt(), 0xFF2563EB.toInt())
        "mp4", "mov", "m4v" -> Triple("MP4", 0xFF2DD4BF.toInt(), 0xFF0E9F8C.toInt())
        "zip", "rar", "7z" -> Triple("ZIP", 0xFFFFB547.toInt(), 0xFFF08A00.toInt())
        "apk" -> Triple("APK", 0xFFA28BFF.toInt(), 0xFF6D4EF0.toInt())
        "txt", "md", "log" -> Triple("TXT", 0xFF8291A6.toInt(), 0xFF5D6B80.toInt())
        else -> Triple(if (ext.length in 1..4) ext.uppercase() else "FILE", 0xFF8FA0B8.toInt(), 0xFF64748B.toInt())
    }
}

internal fun Context.fileIcon(name: String, sizeDp: Int = 46): TextView {
    val (label, top, bottom) = extBadge(name)
    val radius = if (sizeDp >= 46) 14 else 13
    return textView(label, if (sizeDp >= 46) 11f else 10.5f, 0xFFFFFFFF.toInt(), 750, 0.04f, Gravity.CENTER).apply {
        gravity = Gravity.CENTER
        setPadding(0, 0, 0, 0)
        background = gradient(top, bottom, radius)
        layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
    }
}

internal class FileRowView(
    val row: View,
    val check: CheckBox,
    val nameView: TextView,
) {
    var file: JSONObject? = null
    var checked: Boolean = false
        private set

    fun setChecked(value: Boolean, notify: Boolean = true) {
        if (checked == value) return
        checked = value
        if (notify) check.isChecked = value else {
            check.setOnCheckedChangeListener(null)
            check.isChecked = value
            attachListener()
        }
        syncBackground()
    }

    private var listener: ((Boolean) -> Unit)? = null

    private fun attachListener() {
        check.setOnCheckedChangeListener { _, isChecked ->
            checked = isChecked
            syncBackground()
            listener?.invoke(isChecked)
        }
    }

    fun bindListener(onChange: (Boolean) -> Unit) {
        listener = onChange
        attachListener()
    }

    private fun syncBackground() {
        val c = check.context
        row.setBackgroundColor(if (checked) Palette.ACCENT_SOFT else 0x00000000)
    }
}

internal fun MainActivity.fileRow(
    f: JSONObject,
    onChecked: (Boolean) -> Unit,
): FileRowView {
    val row = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        setPadding(dp(10), dp(11), dp(10), dp(11))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
    }
    val check = CheckBox(this).apply {
        contentDescription = "选择 " + f.optString("name")
        buttonTintList = android.content.res.ColorStateList.valueOf(Palette.ACCENT)
        layoutParams = LinearLayout.LayoutParams(dp(36), dp(40))
    }
    val icon = fileIcon(f.optString("name"))
    val name = TextView(this).apply {
        text = f.optString("name")
        setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 15f)
        setTextColor(Palette.INK)
        typeface = this@fileRow.typeface(600)
        maxLines = 1
        ellipsize = android.text.TextUtils.TruncateAt.END
    }
    val info = TextView(this).apply {
        text = f.optString("size_text")
        setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 12.5f)
        setTextColor(Palette.INK3)
        typeface = this@fileRow.typeface(400)
    }
    val col = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
            marginStart = dp(12)
            marginEnd = dp(8)
        }
    }
    col.addView(name)
    col.addView(info, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(3) })
    row.addView(check)
    row.addView(icon, LinearLayout.LayoutParams(dp(46), dp(46)).apply { marginEnd = dp(2) })
    row.addView(col)

    val view = FileRowView(row, check, name)
    view.file = f
    view.bindListener { onChecked(it) }
    return view
}

/** 需要显式说明的限制（例如百度直链要请求头、大文件要登录），不藏在状态栏里。 */
internal fun MainActivity.warningRow(text: String, tone: Tone = Tone.WARN): View {
    val box = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.TOP
        setPadding(dp(12), dp(11), dp(12), dp(11))
        background = rounded(
            if (tone == Tone.ERROR) Palette.ERR_SOFT else Palette.WARN_SOFT, 14,
        )
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(10)
        }
    }
    val iv = ImageView(this).apply {
        setImageResource(R.drawable.ic_warn)
        imageTintList = android.content.res.ColorStateList.valueOf(if (tone == Tone.ERROR) Palette.ERR else 0xFFB26D0E.toInt())
        layoutParams = LinearLayout.LayoutParams(dp(18), dp(18)).apply { topMargin = dp(1); marginEnd = dp(9) }
    }
    val tv = TextView(this).apply {
        this.text = text
        setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
        setTextColor(if (tone == Tone.ERROR) Palette.ERR else 0xFF7A4A08.toInt())
        typeface = this@warningRow.typeface(500)
        setLineSpacing(0f, 1.35f)
    }
    box.addView(iv)
    box.addView(tv, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
    return box
}
