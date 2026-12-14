package io.github.downloadhelper.mobile

import android.content.ClipboardManager
import android.content.Context
import android.content.SharedPreferences

/**
 * 剪贴板监听：系统 OnPrimaryClipChangedListener 事件驱动，不轮询。
 *
 * Android 10+ 限制后台读剪贴板，所以真实生效范围只有「本应用在前台时」；
 * 设置页的说明文字如实写了这一点。开关持久化在 SharedPreferences。
 */
object ClipWatcher {
    private const val PREFS = "dlhelper_clip"
    private const val KEY_ENABLED = "enabled"

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun isEnabled(context: Context): Boolean = prefs(context).getBoolean(KEY_ENABLED, false)

    fun setEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_ENABLED, enabled).apply()
    }

    /** 从任意文本里快速判断有没有网盘分享特征（真解析仍走 Python extract，不重复实现）。 */
    fun looksLikeShare(text: String): Boolean {
        if (text.isBlank() || text.length > 4000) return false
        val hosts = listOf(
            "pan.quark.cn/s/", "pan.baidu.com/s/", "drive.uc.cn/s/",
            "lanzou", "feijipan.com/s/", "ilanzou.com/s/",
        )
        return hosts.any { text.contains(it, ignoreCase = true) }
    }

    /** 读取当前剪贴板文本；空则返回空串。 */
    fun readText(context: Context): String {
        return try {
            val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val clip = cm.primaryClip ?: return ""
            if (clip.itemCount == 0) return ""
            val item = clip.getItemAt(0)
            if (item.text != null) item.text.toString() else item.coerceToText(context)?.toString().orEmpty()
        } catch (t: Throwable) {
            ""
        }
    }
}