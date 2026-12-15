package io.github.downloadhelper.mobile

import android.content.Context
import android.graphics.Color
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/**
 * GD 桥接配置（SharedPreferences 读写）与设置页。
 *
 * 设置页取代原来的 AlertDialog：连接状态、测试连接、改地址/令牌、百度账号（占位）
 * 都收在一页里；模态对话框的做法已移除（也顺带符合项目“禁用模态框”的约定）。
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

    fun save(context: Context, host: String, port: Int, token: String) {
        of(context).edit()
            .putString(HOST, host.ifBlank { DEFAULT_HOST })
            .putInt(PORT, port)
            .putString(TOKEN, token.trim())
            .apply()
    }
}

class SettingsPage(private val a: MainActivity) {

    val root = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(Palette.BG)
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }

    private val connSub = TextView(a)
    private val connDesc = TextView(a)
    private val connIco = android.widget.ImageView(a)
    private lateinit var testBtn: PillButton
    private lateinit var baiduBadge: TextView
    private lateinit var baiduValue: TextView
    private lateinit var clipSwitch: androidx.appcompat.widget.SwitchCompat
    private var editing = false
    private val updateCard = UpdateCard(a)

    // 编辑区控件
    private val editBox = LinearLayout(a)
    private var hostEdit: EditText? = null
    private var portEdit: EditText? = null
    private var tokenEdit: EditText? = null

    init {
        val head = LinearLayout(a).apply {
            setPadding(a.dp(24), a.dp(12), a.dp(24), a.dp(8))
        }
        head.addView(a.textView("设置", 31f, Palette.INK, 700, -0.02f))
        root.addView(head)

        val scroll = ScrollView(a).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            isFillViewport = true
            overScrollMode = View.OVER_SCROLL_NEVER
        }
        val body = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(a.dp(22), a.dp(4), a.dp(22), a.dp(14))
        }
        body.addView(buildConnCard())
        body.addView(buildBaiduCard())
        body.addView(buildAutoCard())
        body.addView(buildDownloadCard())
        body.addView(updateCard.root)
        body.addView(a.textView("解析引擎已就绪  ·  支持 6 个网盘  ·  版本 ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})", 12.5f, Palette.INK3, 400, 0.01f).apply {
            setPadding(a.dp(8), a.dp(4), a.dp(8), a.dp(8))
        })
        scroll.addView(body)
        root.addView(scroll)
        root.addView(a.tabBar(MainActivity.PAGE_SETTINGS))
    }

    // ———————————————————— GD 连接卡片 ————————————————————

    private fun buildConnCard(): View {
        val card = a.card {
            setPadding(a.dp(20), a.dp(20), a.dp(20), a.dp(20))
            val top = LinearLayout(a).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val icoBg = android.graphics.drawable.GradientDrawable().apply {
                orientation = android.graphics.drawable.GradientDrawable.Orientation.TOP_BOTTOM
                colors = intArrayOf(Palette.OK_SOFT, Palette.OK_SOFT)
                cornerRadius = a.dp(15).toFloat()
            }
            connIco.apply {
                setImageResource(R.drawable.ic_cloud)
                imageTintList = android.content.res.ColorStateList.valueOf(Palette.OK)
                scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
                background = icoBg
                layoutParams = LinearLayout.LayoutParams(a.dp(48), a.dp(48)).apply { marginEnd = a.dp(13) }
            }
            top.addView(connIco)
            val nameCol = LinearLayout(a).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
            }
            nameCol.addView(a.textView("Ghost Downloader", 17.5f, Palette.INK, 700, -0.008f))
            connSub.apply {
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
                typeface = a.typeface(400)
                setCompoundDrawablesRelativeWithIntrinsicBounds(0, 0, 0, 0)
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(4) }
            }
            nameCol.addView(connSub)
            top.addView(nameCol)
            addView(top)

            connDesc.apply {
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
                setTextColor(Palette.INK2)
                typeface = a.typeface(400)
                setLineSpacing(1.3f, 1f)
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(15) }
            }
            addView(connDesc)

            // 两个按钮必须在同一条水平线上：同一行、同一个固定高度、同一个 weight（等宽平分）。
            // LinearLayout 横向默认按子项基线对齐，这里显式关掉并改为垂直居中，
            // 否则两个内部结构不同的按钮可能被基线拉得一高一低。
            val row = LinearLayout(a).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                isBaselineAligned = false
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(16) }
            }
            val half = { endMargin: Int ->
                LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f).apply { marginEnd = endMargin }
            }
            testBtn = a.pillButton("测试连接", R.drawable.ic_refresh, primary = true) { a.testConnection() }
            testBtn.root.layoutParams = half(a.dp(10))
            testBtn.root.tag = "testConnBtn"
            row.addView(testBtn.root)
            val edit = a.pillButton("改地址和令牌", R.drawable.ic_edit, primary = false) { toggleEdit() }
            edit.root.layoutParams = half(0)
            edit.root.tag = "editConnBtn"
            row.addView(edit.root)
            addView(row)

            addView(editBox.apply {
                orientation = LinearLayout.VERTICAL
                visibility = View.GONE
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(14) }
            })
        }
        return card
    }

    private fun toggleEdit() {
        editing = !editing
        if (editing) {
            editBox.removeAllViews()
            hostEdit = field("GD 地址", BridgePrefs.host(a), "127.0.0.1（手机自己跑 GD 就填这个）", false)
            portEdit = field("端口", BridgePrefs.port(a).takeIf { it > 0 }?.toString() ?: "", "留空 = 依次探测 14370 等五个端口", true)
            tokenEdit = field("配对令牌", BridgePrefs.token(a), "GD → 设置 → 浏览器扩展里复制", false)
            editBox.addView(hostEdit!!.parent as View)
            editBox.addView(portEdit!!.parent as View)
            editBox.addView(tokenEdit!!.parent as View)
            val save = a.textView("保存", 15f, Color.WHITE, 600, 0.02f, Gravity.CENTER).apply {
                setOnClickListener { saveEdit() }
                isClickable = true
                minHeight = a.dp(46)
                background = a.ripple(a.gradient(Palette.ACCENT_HI, Palette.ACCENT_LO, 14), 14, 0x33FFFFFF)
                layoutParams = LinearLayout.LayoutParams(MATCH, a.dp(46)).apply { topMargin = a.dp(14) }
            }
            editBox.addView(save)
            editBox.visibility = View.VISIBLE
        } else {
            editBox.visibility = View.GONE
        }
    }

    private fun field(title: String, value: String, hint: String, number: Boolean): EditText {
        val wrap = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = a.dp(10) }
        }
        wrap.addView(a.textView(title, 12.5f, Palette.INK2, 600, 0.01f).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = a.dp(5) }
        })
        val et = EditText(a).apply {
            setText(value)
            this.hint = hint
            setHintTextColor(0xFF9AA4B5.toInt())
            setTextColor(Palette.INK)
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 15f)
            isSingleLine = true
            if (number) inputType = InputType.TYPE_CLASS_NUMBER
            background = a.rounded(0xFFF5F7FA.toInt(), 12, Palette.LINE)
            setPadding(a.dp(12), a.dp(11), a.dp(12), a.dp(11))
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
        }
        wrap.addView(et)
        return et
    }

    private fun saveEdit() {
        val host = hostEdit?.text?.toString()?.trim().orEmpty()
        val port = portEdit?.text?.toString()?.trim()?.toIntOrNull() ?: 0
        val token = tokenEdit?.text?.toString()?.trim().orEmpty()
        BridgePrefs.save(a, host, port, token)
        editing = false
        editBox.visibility = View.GONE
        a.onBridgeChanged()
        a.toast(if (token.isNotBlank()) "已保存：直链会走桥接推给 GD" else "已保存（未填令牌，仍走系统分享）")
    }

    // ———————————————————— 其余卡片 ————————————————————

    private fun buildBaiduCard(): View = a.card {
        val label = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        label.addView(a.textView("百度账号", 14.5f, Palette.INK, 700, 0.01f), LinearLayout.LayoutParams(0, WRAP, 1f))
        baiduBadge = a.textView("未登录", 11.5f, Palette.WARN, 700, 0.02f, Gravity.CENTER).apply {
            setPadding(a.dp(10), a.dp(4), a.dp(10), a.dp(4))
            background = a.rounded(Palette.WARN_SOFT, 9)
        }
        label.addView(baiduBadge)
        addView(label)
        val loginRow = a.settingRow(
            "登录态", "大文件需要登录后转存才能取直链",
            value = "去登录", valueColor = Palette.ACCENT,
            onClick = { a.openBaiduLogin() },
        ).apply { layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(2) } }
        baiduValue = (loginRow.getChildAt(1) as LinearLayout).getChildAt(0) as TextView
        addView(loginRow)
    }

    private fun buildAutoCard(): View = a.card {
        addView(a.textView("自动处理", 14.5f, Palette.INK, 700, 0.01f))
        clipSwitch = androidx.appcompat.widget.SwitchCompat(a).apply {
            isChecked = ClipWatcher.isEnabled(a)
            layoutParams = LinearLayout.LayoutParams(WRAP, WRAP).apply { marginStart = a.dp(10) }
            setOnCheckedChangeListener { _, checked ->
                if (checked == ClipWatcher.isEnabled(a)) return@setOnCheckedChangeListener
                ClipWatcher.setEnabled(a, checked)
                a.syncClipWatcher()
                a.toast(
                    if (checked) "已开启剪贴板监听：复制分享链接后回本应用会自动提示（仅在本应用前台时生效）"
                    else "已关闭剪贴板监听",
                )
            }
        }
        addView(a.settingRow("监听剪贴板", "复制分享链接后自动提示解析（仅本应用前台生效）", trailing = clipSwitch))
        addView(a.settingRow("接收其他应用分享", "文字和图片都能直接分享进来", trailing = enabledSwitch()))
    }

    private fun enabledSwitch(): View {
        val sw = androidx.appcompat.widget.SwitchCompat(a).apply {
            isChecked = true
            isEnabled = false
            alpha = 1f
            layoutParams = LinearLayout.LayoutParams(WRAP, WRAP).apply { marginStart = a.dp(10) }
        }
        return sw
    }

    private fun buildDownloadCard(): View = a.card {
        addView(a.textView("下载", 14.5f, Palette.INK, 700, 0.01f))
        addView(a.settingRow("取链失败时", "没令牌或 GD 没开时，改用系统分享"))
        addView(a.settingRow("保存位置", "下载由 GD 接管，目录跟着 GD 设置走"))
        addView(a.settingRow("回到首页下载", "去粘贴链接或推送文件", value = "去下载", valueColor = Palette.ACCENT, onClick = { a.showPage(MainActivity.PAGE_HOME) }))
    }

    /** 进入设置页或从系统安装授权页返回时调用，仅推进已下载包的授权状态。 */
    fun onShown() {
        refresh()
        updateCard.onShown()
    }

    // ———————————————————— 状态刷新 ————————————————————

    fun refresh() {
        val host = BridgePrefs.host(a)
        val port = BridgePrefs.port(a)
        val token = BridgePrefs.token(a)
        val state = a.gdState
        val (dotColor, sub) = when (state) {
            MainActivity.GdState.CONNECTED -> Palette.OK to "已连接  ·  $host:${if (port > 0) port else "14370"}"
            MainActivity.GdState.OFFLINE -> Palette.WARN to "未连上  ·  $host${if (port > 0) ":$port" else ""}"
            MainActivity.GdState.UNCONFIGURED -> Palette.INK3 to "未配置  ·  还没填配对令牌"
        }
        connSub.text = sub
        connSub.setTextColor(if (state == MainActivity.GdState.CONNECTED) Palette.INK2 else Palette.INK3)
        connSub.setCompoundDrawablesRelativeWithIntrinsicBounds(0, 0, 0, 0)
        connIco.imageTintList = android.content.res.ColorStateList.valueOf(dotColor)
        connDesc.text = when (state) {
            MainActivity.GdState.CONNECTED -> "下载由 GD 完成。现在会通过桥接送任务；夸克、UC、蓝奏云等直链不需要额外请求头也照样能下。"
            MainActivity.GdState.OFFLINE -> "填了令牌但连不上 GD（默认试 127.0.0.1:14370 等五个端口）。确认 GD 正在运行、令牌没填错，或到下面改地址。"
            else -> "下载由 GD 完成。先在 GD 的「设置 → 浏览器扩展」里复制配对令牌，点「改地址和令牌」填进来。"
        }
        testBtn.root.alpha = if (a.gdProbing) 0.6f else 1f
        testBtn.label.text = if (a.gdProbing) "连接中…" else "测试连接"

        // 百度账号状态跟着真实存储走；已保存的凭据不回显到界面。
        val logged = SecurePrefs.isLoggedIn(a)
        baiduBadge.text = if (logged) "已登录" else "未登录"
        baiduBadge.setTextColor(if (logged) Palette.OK else Palette.WARN)
        baiduBadge.background = a.rounded(if (logged) Palette.OK_SOFT else Palette.WARN_SOFT, 9)
        baiduValue.text = if (logged) "已登录" else "去登录"
        baiduValue.setTextColor(if (logged) Palette.OK else Palette.ACCENT)

        val clipOn = ClipWatcher.isEnabled(a)
        if (clipSwitch.isChecked != clipOn) clipSwitch.isChecked = clipOn
    }
}