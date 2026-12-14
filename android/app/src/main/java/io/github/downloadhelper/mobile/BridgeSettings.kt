package io.github.downloadhelper.mobile

import android.content.Context
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AlertDialog

/**
 * GD 桥接的配置面板。
 *
 * 为什么单独成文件：MainActivity 同时承担「界面 / 动作 / 配置 / 状态」四类职责，
 * 已经顶到项目 20KB 单文件上限。配置面板与主流程关系最松，所以先拆它——
 * 拆完之后两边各自变短，改配置不会碰到解析主流程。
 *
 * 三个字段都有默认值，留空即用默认：地址 127.0.0.1（手机自己跑 GD）、
 * 端口留空=依次探测、令牌留空=走系统分享兜底。
 */
object BridgePrefs {
    const val NAME = "dlhelper"
    const val HOST = "gd_host"
    const val PORT = "gd_port"
    const val TOKEN = "gd_token"

    const val DEFAULT_HOST = "127.0.0.1"

    fun of(context: Context) = context.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun host(context: Context): String =
        of(context).getString(HOST, DEFAULT_HOST) ?: DEFAULT_HOST

    fun port(context: Context): Int = of(context).getInt(PORT, 0)

    fun token(context: Context): String = of(context).getString(TOKEN, "") ?: ""

    /** 是否填过令牌。没填就只能走系统分享，界面要据此如实提示。 */
    fun isPaired(context: Context): Boolean = token(context).isNotBlank()
}

/**
 * 弹出配置面板。
 *
 * 这里用 AlertDialog 而不是自绘浮层：它承载的是「配置」而不是打断主流程的
 * 确认框。项目里禁止模态框的规则针对的是后者（会让界面像死掉的那个场景）。
 *
 * 保存后立刻回调 [onSaved]，让主界面刷新状态，而不是等下一次解析才发现配置变了。
 */
fun MainActivity.showBridgeSettings(onSaved: () -> Unit = {}) {
    val view = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(20), dp(16), dp(20), dp(4))
    }

    fun field(label: String, key: String, def: String, isNumber: Boolean = false) {
        view.addView(TextView(this).apply {
            text = label
            textSize = 13f
            setPadding(0, dp(8), 0, dp(4))
        })
        val prefs = BridgePrefs.of(this)
        val et = EditText(this).apply {
            // 数字字段（端口）空值表示「不指定」，所以 0 不能显示成 "0"。
            val current = if (isNumber) {
                prefs.getInt(key, 0).takeIf { v -> v > 0 }?.toString() ?: ""
            } else {
                prefs.getString(key, def) ?: def
            }
            setText(current)
            hint = def
            textSize = 15f
        }
        view.addView(et)
        et.tag = key to isNumber
    }

    field("GD 地址（手机自己跑 GD 就填 127.0.0.1）", BridgePrefs.HOST, BridgePrefs.DEFAULT_HOST)
    field("端口（留空＝依次探测 14370 等五个端口）", BridgePrefs.PORT, "", isNumber = true)
    field("配对令牌（GD → 设置 → 浏览器扩展里复制）", BridgePrefs.TOKEN, "")

    AlertDialog.Builder(this)
        .setTitle("Ghost Downloader 桥接")
        .setView(view)
        .setPositiveButton("保存") { _, _ ->
            val editor = BridgePrefs.of(this@showBridgeSettings).edit()
            // 遍历子控件而不是记三个变量：字段增删时这里不会错位。
            for (i in 0 until view.childCount) {
                val child = view.getChildAt(i)
                if (child !is EditText) continue
                val tag = child.tag as? Pair<*, *> ?: continue
                val key = tag.first as? String ?: continue
                if (tag.second == true) {
                    editor.putInt(key, child.text.toString().trim().toIntOrNull() ?: 0)
                } else {
                    editor.putString(key, child.text.toString().trim())
                }
            }
            editor.apply()
            onSaved()
        }
        .setNegativeButton("取消", null)
        .show()
}