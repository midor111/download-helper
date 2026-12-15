package io.github.downloadhelper.mobile

import android.content.ClipboardManager
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/**
 * 首页「收件台」：一个主角（输入区）+ 两个同级识别入口 + 最近解析。
 *
 * 这一屏只负责“接住分享、发起解析、给出即时反馈”；真正的解析与推送
 * 在 MainActivity 里，视觉与行为解耦。
 */
class HomePage(private val a: MainActivity) {

    val root: LinearLayout = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        background = a.sheetBg()
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }

    // —— 顶栏连接胶囊（随 gdState 变化重建） ——
    private val connSlot = LinearLayout(a)

    // —— 输入区 ——
    private val composer = LinearLayout(a)
    val urlInput = EditText(a)
    val pwdInput = EditText(a)
    private val parseBtn = TextView(a)

    // —— 状态反馈 ——
    private val snackbar = LinearLayout(a)
    private val snackIcon = android.widget.ImageView(a)
    private val snackText = TextView(a)
    private val snackAction = TextView(a)
    private var snackTone: Tone? = null

    // —— 最近解析 ——
    private val recentBox = LinearLayout(a)
    private val recentHead = LinearLayout(a)
    private var pendingDeleteUrl: String? = null

    init {
        buildTop()
        buildComposer()
        buildRecognizeRow()
        buildRecent()
        root.addView(View(a), LinearLayout.LayoutParams(MATCH, 0, 1f))
        root.addView(buildSnackbar())
        root.addView(View(a), LinearLayout.LayoutParams(MATCH, a.dp(4)))
        root.addView(a.tabBar(MainActivity.PAGE_HOME))
        syncParseButton()
    }

    /** GD 状态变化后刷新标题旁的胶囊。 */
    fun refreshConn() {
        connSlot.removeAllViews()
        connSlot.addView(a.connChip())
    }

    private fun buildTop() {
        val hi = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(24), a.dp(22), a.dp(24), 0)
        }
        val titleCol = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        }
        titleCol.addView(a.textView("要下点什么？", 32f, Palette.INK, 700, -0.02f))
        titleCol.addView(a.textView("粘贴分享链接，或从二维码、相册识别", 13.5f, Palette.INK3, 400, 0.005f).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(6) }
        })
        hi.addView(titleCol)
        connSlot.addView(a.connChip())
        hi.addView(connSlot)
        root.addView(hi)
    }

    private fun buildComposer() {
        composer.orientation = LinearLayout.VERTICAL
        composer.apply {
            background = a.ripple(
                a.gradient(0xFFFFFFFF.toInt(), 0xFFF8FAFF.toInt(), 24, 0xFFBFD4FF.toInt()), 24,
            )
            setPadding(a.dp(18), a.dp(18), a.dp(18), a.dp(14))
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply {
                topMargin = a.dp(18)
                marginStart = a.dp(22)
                marginEnd = a.dp(22)
            }
            elevation = a.dp(3).toFloat()
        }

        composer.addView(a.textView("分享链接", 12.5f, Palette.INK3, 600, 0.03f).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = a.dp(4) }
        })

        urlInput.apply {
            hint = "粘贴链接，或整段分享文案"
            setHintTextColor(0xFF949FB1.toInt())
            setTextColor(Palette.INK)
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 22f)
            typeface = a.typeface(400)
            background = null
            setPadding(0, a.dp(6), 0, a.dp(6))
            isSingleLine = false
            maxLines = 4
            gravity = Gravity.TOP or Gravity.START
            minHeight = a.dp(96)
            setLineSpacing(0f, 1.25f)
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
        }
        urlInput.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) { syncParseButton() }
        })
        composer.addView(urlInput)

        composer.addView(a.hairline(0xFFE9EDF4.toInt()).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, a.dp(1).coerceAtLeast(1)).apply { topMargin = a.dp(6) }
        })

        val after = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(12) }
        }
        val pwdWrap = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        }
        pwdWrap.addView(a.textView("提取码", 14f, Palette.INK2, 500))
        pwdInput.apply {
            hint = "没填"
            setHintTextColor(0xFF6A7689.toInt())
            setTextColor(Palette.INK)
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 15f)
            typeface = a.typeface(600)
            letterSpacing = 0.06f
            isSingleLine = true
            background = a.gradient(Palette.SURFACE, Palette.SURFACE, 10, 0xFFE2E7F0.toInt())
            setPadding(a.dp(11), a.dp(6), a.dp(11), a.dp(6))
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(a.dp(84), a.dp(34)).apply { marginStart = a.dp(9) }
        }
        pwdWrap.addView(pwdInput)
        after.addView(pwdWrap)

        parseBtn.apply {
            text = "解析"
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 16.5f)
            typeface = a.typeface(700)
            letterSpacing = 0.03f
            gravity = Gravity.CENTER
            isClickable = true
            minHeight = a.dp(50)
            minWidth = a.dp(92)
            setPadding(a.dp(24), 0, a.dp(24), 0)
            setOnClickListener { a.startParse() }
            layoutParams = LinearLayout.LayoutParams(WRAP, a.dp(50))
        }
        after.addView(parseBtn)
        composer.addView(after)
        root.addView(composer)
    }

    private fun buildRecognizeRow() {
        val row = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply {
                topMargin = a.dp(14)
                marginStart = a.dp(22)
                marginEnd = a.dp(22)
            }
        }
        row.addView(recognizeButton(R.drawable.ic_qr, "扫二维码") { a.openScanner() }.apply {
            layoutParams = LinearLayout.LayoutParams(0, a.dp(54), 1f).apply { marginEnd = a.dp(6) }
        })
        row.addView(recognizeButton(R.drawable.ic_gallery, "从相册识别") { a.pickImageForQr() }.apply {
            layoutParams = LinearLayout.LayoutParams(0, a.dp(54), 1f).apply { marginStart = a.dp(6) }
        })
        root.addView(row)
    }

    private fun recognizeButton(iconRes: Int, label: String, onClick: () -> Unit): LinearLayout =
        LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = a.ripple(a.gradient(0xFFFFFFFF.toInt(), 0xFFFAFBFD.toInt(), 17, 0xFFE3E8F0.toInt()), 17)
            elevation = a.dp(1).toFloat()
            isClickable = true
            setOnClickListener { onClick() }
            addView(a.icon(iconRes, 21, Palette.ACCENT).apply {
                (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(9)
            })
            addView(a.textView(label, 15.5f, Palette.INK, 600, 0.01f))
        }

    private fun buildRecent() {
        val head = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(26), a.dp(26), a.dp(26), 0)
        }
        head.addView(a.textView("最近解析", 14.5f, Palette.INK, 700, 0.01f), LinearLayout.LayoutParams(0, WRAP, 1f))
        recentHead.orientation = LinearLayout.HORIZONTAL
        recentHead.gravity = Gravity.CENTER_VERTICAL
        head.addView(recentHead)
        root.addView(head)

        recentBox.orientation = LinearLayout.VERTICAL
        recentBox.setPadding(a.dp(10), a.dp(4), a.dp(10), 0)
        root.addView(recentBox)
    }

    private var confirmClearRecent = false

    private fun recentAction(label: String, color: Int, tagName: String?, size: Float = 13f, onClick: () -> Unit): TextView =
        a.textView(label, size, color, 600, 0.01f).apply {
            setPadding(a.dp(10), a.dp(8), a.dp(4), a.dp(8))
            isClickable = true
            background = a.ripple(null, 10)
            contentDescription = label
            if (tagName != null) tag = tagName
            setOnClickListener { onClick() }
        }

    /** 重建最近解析列表；空列表时给一句引导而不是留白。 */
    fun renderRecent(items: List<RecentItem>) {
        recentBox.removeAllViews()
        recentHead.removeAllViews()
        if (items.none { it.url == pendingDeleteUrl }) pendingDeleteUrl = null
        if (items.isEmpty()) {
            confirmClearRecent = false
            recentBox.addView(a.textView("解析过的分享会留在这里，方便回头再下。", 13.5f, Palette.INK3, 400).apply {
                setPadding(a.dp(16), a.dp(14), a.dp(16), a.dp(14))
            })
            return
        }
        if (confirmClearRecent) {
            recentHead.addView(recentAction("取消", Palette.INK2, null) { confirmClearRecent = false; renderRecent(items) })
            recentHead.addView(recentAction("确认清空", Palette.ERR, "confirmClearRecent") {
                confirmClearRecent = false
                a.clearRecentHistory()
            }.apply { (layoutParams as LinearLayout.LayoutParams).marginStart = a.dp(8) })
            recentBox.addView(a.textView("清空后本机不再保留最近解析，不影响网盘里的文件。", 13f, Palette.INK2, 400).apply {
                setPadding(a.dp(14), a.dp(8), a.dp(14), a.dp(8))
            })
        } else if (pendingDeleteUrl == null) {
            recentHead.addView(recentAction("清空", Palette.ACCENT, "clearRecent") {
                pendingDeleteUrl = null; confirmClearRecent = true; renderRecent(items)
            })
        }
        items.forEach { item ->
            val confirming = pendingDeleteUrl == item.url
            val row = LinearLayout(a).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(a.dp(14), a.dp(13), a.dp(8), a.dp(13))
                isClickable = true
                background = a.ripple(null, 16)
                setOnClickListener { if (pendingDeleteUrl == null && !confirmClearRecent) a.openRecent(item) }
            }
            val (ch, top, bottom) = netdiskMark(item.netdisk)
            val mark = TextView(a).apply {
                text = ch
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 15.5f)
                setTextColor(Color.WHITE)
                typeface = a.typeface(700)
                gravity = Gravity.CENTER
                background = a.gradient(top, bottom, 13)
                layoutParams = LinearLayout.LayoutParams(a.dp(42), a.dp(42)).apply { marginEnd = a.dp(14) }
            }
            row.addView(mark)
            val col = LinearLayout(a).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
            }
            col.addView(a.textView(item.title.ifEmpty { "（无标题分享）" }, 15.5f, Palette.INK, 600, 0.005f).apply {
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
            })
            val meta = listOfNotNull(
                netdiskLabel(item.netdisk).takeIf { it.isNotEmpty() },
                "${item.fileCount} 个文件".takeIf { item.fileCount > 0 },
                friendlyTime(item.at).takeIf { it.isNotEmpty() },
            ).joinToString("  ·  ")
            col.addView(a.textView(meta, 12.5f, Palette.INK3, 400, 0.005f).apply {
                layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(4) }
            })
            row.addView(col)
            if (confirmClearRecent) {
                // 清空确认期间隐藏单条删除，避免两种确认同时出现。
            } else if (confirming) {
                row.addView(recentAction("取消", Palette.INK2, null, 12.5f) {
                    pendingDeleteUrl = null; renderRecent(items)
                })
                row.addView(recentAction("确认删除", Palette.ERR, "confirmDeleteRecent", 12.5f) {
                    pendingDeleteUrl = null; a.deleteRecentRecord(item)
                })
            } else {
                row.addView(recentAction("删除", Palette.INK3, "deleteRecent", 12.5f) {
                    pendingDeleteUrl = item.url; confirmClearRecent = false; renderRecent(items)
                })
            }
            recentBox.addView(row)
        }
    }


    // —— 状态条（Snackbar）——

    private fun buildSnackbar(): View {
        snackbar.apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(14), a.dp(13), a.dp(14), a.dp(13))
            background = a.rounded(Palette.SNACK_BG, 16)
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply {
                marginStart = a.dp(22)
                marginEnd = a.dp(22)
                bottomMargin = a.dp(10)
            }
        }
        snackIcon.apply {
            layoutParams = LinearLayout.LayoutParams(a.dp(18), a.dp(18)).apply { marginEnd = a.dp(9) }
            scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
        }
        snackText.apply {
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
            setTextColor(Color.WHITE)
            typeface = a.typeface(500)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        }
        snackAction.apply {
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
            setTextColor(Palette.SNACK_ACTION)
            typeface = a.typeface(600)
            setPadding(a.dp(10), a.dp(2), 0, a.dp(2))
            isClickable = true
            setOnClickListener { a.showPage(MainActivity.PAGE_QUEUE) }
        }
        snackbar.addView(snackIcon)
        snackbar.addView(snackText)
        snackbar.addView(snackAction)
        snackbar.visibility = View.GONE
        return snackbar
    }

    /**
     * 顶部输入区下方的确认条：报告结果，不撒谎。
     * action 非空时才显示右侧动作（例如「查看」跳队列）。
     */
    fun snack(text: String, tone: Tone, action: String? = null) {
        snackTone = tone
        snackText.text = text
        snackAction.text = action ?: ""
        snackAction.visibility = if (action != null) View.VISIBLE else View.GONE
        val (iconRes, tint) = when (tone) {
            Tone.OK -> R.drawable.ic_ok to Palette.SNACK_OK
            Tone.INFO -> R.drawable.ic_ok to Palette.SNACK_ACTION
            Tone.WARN -> R.drawable.ic_warn to Palette.SNACK_WARN
            Tone.ERROR -> R.drawable.ic_err to Palette.SNACK_ERR
        }
        snackIcon.setImageResource(iconRes)
        snackIcon.imageTintList = android.content.res.ColorStateList.valueOf(tint)
        snackIcon.visibility = View.VISIBLE
        snackbar.visibility = View.VISIBLE
    }

    fun hideSnack() {
        snackbar.visibility = View.GONE
        snackTone = null
    }

    /** 解析按钮：有内容时可用（蓝色主按钮），空时是浅灰禁用态。 */
    fun syncParseButton() {
        val ready = urlInput.text.toString().trim().isNotEmpty()
        parseBtn.background = if (ready) {
            a.ripple(a.gradient(Palette.ACCENT_HI, Palette.ACCENT_LO, 15), 15, 0x33FFFFFF)
        } else {
            a.rounded(Palette.BTN_OFF, 15)
        }
        parseBtn.setTextColor(if (ready) Color.WHITE else Palette.BTN_OFF_TEXT)
        parseBtn.elevation = if (ready) a.dp(4).toFloat() else 0f
    }

    fun setParsing(busy: Boolean) {
        parseBtn.isEnabled = !busy
        parseBtn.alpha = if (busy) 0.6f else 1f
        if (!busy) syncParseButton()
    }
}