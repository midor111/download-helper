package io.github.downloadhelper.mobile

import android.graphics.Color
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import org.json.JSONObject

/**
 * 百度账号页（非模态，整页进入）：登录态、去登录/退出登录与凭据表单。
 *
 * 凭据只存 SecurePrefs（Keystore AES-GCM）；界面不回显已保存的值，
 * 只显示「已登录 / 未登录」。保存前先调 Python 侧 verify_baidu_login
 * （与桌面端同一判据：能取到 bdstoken），验证通过才写入并注入进程环境。
 */
class BaiduLoginPage(private val a: MainActivity) {

    val root = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(Palette.BG)
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }

    private val statusBadge = android.widget.TextView(a)
    private val statusDesc = android.widget.TextView(a)
    private var formBox = LinearLayout(a)
    private var bdussEdit: EditText? = null
    private var stokenEdit: EditText? = null
    private val msgView = android.widget.TextView(a)
    private var busy = false
    private var loginBtn: PillButton? = null

    init {
        val head = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(16), a.dp(12), a.dp(24), a.dp(8))
        }
        val back = android.widget.FrameLayout(a).apply {
            background = a.ripple(null, 20)
            layoutParams = LinearLayout.LayoutParams(a.dp(40), a.dp(40)).apply { marginEnd = a.dp(6) }
            isClickable = true
            setOnClickListener { a.leaveBaiduLogin() }
        }
        back.addView(a.icon(R.drawable.ic_back, 22, Palette.INK).apply {
            (layoutParams as LinearLayout.LayoutParams).gravity = Gravity.CENTER
        })
        head.addView(back)
        head.addView(a.textView("百度账号", 28f, Palette.INK, 700, -0.02f), LinearLayout.LayoutParams(0, WRAP, 1f))
        root.addView(head)

        val scroll = ScrollView(a).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            isFillViewport = true
            overScrollMode = View.OVER_SCROLL_NEVER
        }
        val body = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(a.dp(22), a.dp(4), a.dp(22), a.dp(24))
        }

        // 登录态卡片
        body.addView(a.card {
            val row = LinearLayout(a).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            row.addView(a.textView("登录态", 15f, Palette.INK, 700, 0.01f), LinearLayout.LayoutParams(0, WRAP, 1f))
            statusBadge.apply {
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 12f)
                typeface = a.typeface(700)
                setPadding(a.dp(11), a.dp(4), a.dp(11), a.dp(4))
            }
            row.addView(statusBadge)
            addView(row)
            statusDesc.apply {
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
                setTextColor(Palette.INK2)
                typeface = a.typeface(400)
                setLineSpacing(1.25f, 1f)
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(12) }
            }
            addView(statusDesc)
            val actions = LinearLayout(a).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(16) }
            }
            val btn = a.pillButton("去登录", R.drawable.ic_edit, primary = true) { showForm() }
            btn.root.layoutParams = LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f)
            btn.root.tag = "baiduLoginToggle"
            actions.addView(btn.root)
            loginBtn = btn
            addView(actions)
            addView(a.textView("大文件（约 50MB 以上）需要登录后转存才能取直链。登录只在手机本地生效，不会上传凭据；可随时退出登录。", 12.5f, Palette.INK3, 400, 0.005f).apply {
                setLineSpacing(1.25f, 1f)
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(14) }
            })
        })

        body.addView(a.card {
            addView(a.textView("怎么取 BDUSS 和 STOKEN", 14.5f, Palette.INK, 700, 0.01f))
            addView(a.textView("电脑浏览器登录 pan.baidu.com → 按 F12 → Application → Cookies → https://pan.baidu.com，复制 BDUSS 与 STOKEN 两行的 Value；整段 Cookie 也可以直接粘进来，会自动拆开。", 13f, Palette.INK2, 400, 0.005f).apply {
                setLineSpacing(1.3f, 1f)
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(10) }
            })
        })

        msgView.apply {
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
            typeface = a.typeface(500)
            setLineSpacing(1.25f, 1f)
            setPadding(a.dp(4), a.dp(4), a.dp(4), a.dp(8))
            visibility = View.GONE
        }
        body.addView(msgView)

        formBox.orientation = LinearLayout.VERTICAL
        formBox.layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(2) }
        body.addView(formBox)
        scroll.addView(body)
        root.addView(scroll)
    }

    /**
     * 只更新登录态文案，绝不动表单。
     * 真实事故（2026-12-14 真机截图）：showForm() 末尾调 refresh()，
     * 而这里原来有一句「未登录就 formBox.removeAllViews()」——刚建好的表单被当场清掉，
     * 用户点「去登录」看起来毫无反应。表单的清空只发生在退出登录/保存成功时。
     */
    fun refresh() {
        val logged = SecurePrefs.isLoggedIn(a)
        statusBadge.text = if (logged) "已登录" else "未登录"
        statusBadge.setTextColor(if (logged) Palette.OK else Palette.WARN)
        statusBadge.background = a.rounded(if (logged) Palette.OK_SOFT else Palette.WARN_SOFT, 10)
        statusDesc.text = if (logged) {
            "已保存百度登录态（加密存储），有效期内可转存大文件。"
        } else {
            "还没登录。普通文件仍可免登录解析；大文件需要登录后转存。"
        }
        loginBtn?.label?.text = if (logged) "重新登录" else "去登录"
    }

    /** 进入页面时调用：未登录直接展示表单，已登录只显示状态。 */
    fun onShown() {
        busy = false
        hideMessage()
        if (SecurePrefs.isLoggedIn(a)) {
            formBox.removeAllViews()
            refresh()
        } else {
            showForm()
        }
    }

    private fun showForm() {
        if (busy) return
        formBox.removeAllViews()
        hideMessage()
        // 两个框都允许贴整段 Cookie：Python 侧 normalize_baidu_login 会自动拆出 BDUSS 与 STOKEN。
        bdussEdit = a.loginField("BDUSS", "粘贴 BDUSS，或整段 Cookie（含 BDUSS= 与 STOKEN=）", false)
        stokenEdit = a.loginField("STOKEN（可留空）", "若上面贴的是整段 Cookie 可留空；否则粘贴 STOKEN", false)
        formBox.addView(bdussEdit!!.parent as View)
        formBox.addView(stokenEdit!!.parent as View)
        val btns = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(14) }
        }
        val save = a.pillButton("验证并保存", R.drawable.ic_ok, primary = true) { submit() }
        save.root.layoutParams = LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f)
        save.root.tag = "baiduSaveBtn"
        btns.addView(save.root)
        // 只有已登录时才显示「退出登录」；未登录时这个按钮没有意义。
        if (SecurePrefs.isLoggedIn(a)) {
            val clear = a.pillButton("退出登录", R.drawable.ic_err, primary = false) { logout() }
            clear.root.layoutParams = LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f).apply { marginStart = a.dp(10) }
            clear.root.tag = "baiduLogoutBtn"
            btns.addView(clear.root)
        }
        formBox.addView(btns)
        refresh()
    }

    private fun submit() {
        if (busy) return
        val b = bdussEdit?.text?.toString()?.trim().orEmpty()
        val s = stokenEdit?.text?.toString()?.trim().orEmpty()
        if (b.isEmpty()) { showMessage("先粘贴 BDUSS 或整段 Cookie", Palette.ERR); return }
        busy = true
        showMessage("正在验证登录态…", Palette.ACCENT_TEXT)
        a.verifyAndSaveBaidu(b, s) { ok, detail ->
            busy = false
            if (ok) {
                showMessage("已验证并保存：$detail", Palette.OK)
                bdussEdit?.setText("")
                stokenEdit?.setText("")
                formBox.removeAllViews()
                refresh()
                a.onBaiduChanged()
            } else {
                showMessage(detail, Palette.ERR)
            }
        }
    }

    private fun logout() {
        if (busy) return
        a.logoutBaidu()
        formBox.removeAllViews()
        refresh()
        showMessage("已退出百度登录，本机保存的凭据与进程内登录态已清除", Palette.INK2)
    }

    fun showMessage(text: String, color: Int) {
        msgView.text = text
        msgView.setTextColor(color)
        msgView.visibility = View.VISIBLE
    }

    fun hideMessage() { msgView.visibility = View.GONE }
}