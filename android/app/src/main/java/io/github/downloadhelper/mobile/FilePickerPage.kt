package io.github.downloadhelper.mobile

import android.graphics.Color
import android.text.Editable
import android.text.TextWatcher
import io.github.downloadhelper.mobile.ctaButton
import io.github.downloadhelper.mobile.textView
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject

/**
 * 解析后的文件选择页：手机形态的 Windows 选择窗口。
 *
 * 搜索 / 按类型筛 / 全选 / 全不选 / 反选 / 只选筛选结果 / 已选统计 / 开始下载。
 * 所有筛选与勾选都在内存里的 FileRowView 上做，不重建行、不丢勾选。
 */
class FilePickerPage(private val a: MainActivity) {

    val root = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        background = a.sheetBg()
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }

    private val titleView = TextView(a)
    private val metaView = TextView(a)
    private val netPill = TextView(a)
    private val search = EditText(a)
    private val extButton = TextView(a)
    private val countView = TextView(a)
    private val listBox = LinearLayout(a)
    private val cta = TextView(a)
    private val whereView = TextView(a)
    private val topBox = LinearLayout(a)

    private val rows = mutableListOf<FileRowView>()
    private var files: JSONArray = JSONArray()
    private var currentUrl = ""
    private var currentPwd = ""
    private var currentTitle = ""
    private var currentNetdisk = ""
    private val selected = mutableMapOf<String, JSONObject>()
    private val extensions = mutableListOf<String>()
    private var extFilter = ""

    init {
        root.addView(buildHead())
        root.addView(buildSearchRow())
        root.addView(buildQuickRow())
        root.addView(buildCountRow())

        val scroll = ScrollView(a).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            isFillViewport = true
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
        }
        listBox.orientation = LinearLayout.VERTICAL
        listBox.setPadding(a.dp(12), a.dp(6), a.dp(12), a.dp(12))
        scroll.addView(listBox)
        root.addView(scroll)
        root.addView(buildActionBar())
    }

    // ———————————————————— 顶部 ————————————————————

    private fun buildHead(): View {
        topBox.orientation = LinearLayout.VERTICAL
        val head = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.TOP
            setPadding(a.dp(24), a.dp(14), a.dp(24), 0)
        }
        val back = FrameLayout(a).apply {
            background = a.ripple(null, 20)
            layoutParams = LinearLayout.LayoutParams(a.dp(40), a.dp(40))
            isClickable = true
            setOnClickListener { a.showPage(MainActivity.PAGE_HOME) }
        }
        back.addView(a.icon(R.drawable.ic_back, 22, Palette.INK).apply {
            (layoutParams as LinearLayout.LayoutParams).gravity = Gravity.CENTER
        })
        head.addView(back)
        val col = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f).apply { marginStart = a.dp(6) }
        }
        titleView.text = ""
        titleView.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 23f)
        titleView.setTextColor(Palette.INK)
        titleView.typeface = a.typeface(700)
        titleView.letterSpacing = -0.018f
        titleView.maxLines = 1
        titleView.ellipsize = android.text.TextUtils.TruncateAt.END
        col.addView(titleView)
        val meta = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(8) }
        }
        netPill.apply {
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 12f)
            setTextColor(Palette.ACCENT_TEXT)
            typeface = a.typeface(700)
            letterSpacing = 0.01f
            setPadding(a.dp(10), a.dp(4), a.dp(10), a.dp(4))
            background = a.rounded(Palette.ACCENT_SOFT, 9)
        }
        meta.addView(netPill)
        metaView.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
        metaView.setTextColor(Palette.INK3)
        metaView.typeface = a.typeface(400)
        metaView.layoutParams = LinearLayout.LayoutParams(WRAP, WRAP).apply { marginStart = a.dp(8) }
        meta.addView(metaView)
        col.addView(meta)
        head.addView(col)
        topBox.addView(head)

        // 说明类提示（百度要请求头 / 大文件要登录）放这里；初始隐藏，解析到再显示。
        val noteBox = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(a.dp(22), a.dp(12), a.dp(22), 0)
            visibility = View.GONE
            tag = "noteBox"
        }
        topBox.addView(noteBox)
        return topBox
    }

    private fun buildSearchRow(): View {
        val row = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(22), a.dp(16), a.dp(22), 0)
        }
        val box = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = a.rounded(0xFFF3F5F9.toInt(), 15)
            setPadding(a.dp(13), 0, a.dp(10), 0)
            layoutParams = LinearLayout.LayoutParams(0, a.dp(46), 1f).apply { marginEnd = a.dp(9) }
        }
        box.addView(a.icon(R.drawable.ic_search, 18, Palette.INK3).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(9)
        })
        search.apply {
            hint = "搜索文件名"
            setHintTextColor(0xFF8E99AB.toInt())
            setTextColor(Palette.INK)
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 14.5f)
            typeface = a.typeface(400)
            background = null
            isSingleLine = true
            layoutParams = LinearLayout.LayoutParams(0, MATCH, 1f)
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
                override fun afterTextChanged(s: Editable?) { applyFilter() }
            })
        }
        box.addView(search)
        row.addView(box)

        extButton.apply {
            text = "全部类型  ▾"
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 14f)
            setTextColor(Palette.INK)
            typeface = a.typeface(600)
            gravity = Gravity.CENTER
            isSingleLine = true
            isClickable = true
            background = a.ripple(a.gradient(0xFFFFFFFF.toInt(), 0xFFFAFBFD.toInt(), 15, Palette.LINE), 15)
            setPadding(a.dp(13), 0, a.dp(13), 0)
            layoutParams = LinearLayout.LayoutParams(WRAP, a.dp(46))
            setOnClickListener { showExtMenu() }
        }
        row.addView(extButton)
        return row
    }

    private fun buildQuickRow(): View {
        val row = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply {
                topMargin = a.dp(12)
                marginStart = a.dp(18)
                marginEnd = a.dp(18)
            }
        }
        row.addView(a.chip("全选") { setAll(true) })
        row.addView(a.chip("全不选") { setAll(false) })
        row.addView(a.chip("反选") { invert() })
        row.addView(a.chip("只选筛选结果") { selectFiltered() })
        return row
    }

    private fun buildCountRow(): View {
        countView.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
        countView.setTextColor(Palette.INK2)
        countView.typeface = a.typeface(500)
        countView.setPadding(a.dp(24), a.dp(14), a.dp(24), a.dp(4))
        return countView
    }

    private fun buildActionBar(): View {
        val bar = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Palette.SURFACE)
            setPadding(a.dp(22), a.dp(10), a.dp(22), a.dp(22))
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
        }
        val info = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = a.dp(10) }
        }
        info.addView(a.textView("送到 ", 13f, Palette.INK3, 400), LinearLayout.LayoutParams(WRAP, WRAP))
        info.addView(a.textView("Ghost Downloader", 13f, Palette.INK, 700), LinearLayout.LayoutParams(0, WRAP, 1f))
        whereView.apply {
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 12.5f)
            setTextColor(Palette.INK3)
            typeface = a.typeface(500)
            setCompoundDrawablesRelativeWithIntrinsicBounds(R.drawable.ic_wifi, 0, 0, 0)
            compoundDrawablePadding = a.dp(5)
            compoundDrawableTintList = android.content.res.ColorStateList.valueOf(Palette.OK)
        }
        info.addView(whereView)
        bar.addView(info)
        bar.addView(a.ctaButton("开始下载", R.drawable.ic_send) { a.pushSelected(currentUrl, currentPwd, selected.values.toList()) })
        return bar
    }

    // ———————————————————— 数据绑定 ————————————————————

    /** 解析成功后调用。out 是 mobile.parse() 的完整 JSON。 */
    fun bind(out: JSONObject, url: String, pwd: String) {
        currentUrl = url
        currentPwd = pwd
        currentTitle = out.optString("title").ifEmpty { "（无标题分享）" }
        currentNetdisk = out.optString("netdisk")
        files = out.optJSONArray("files") ?: JSONArray()
        titleView.text = currentTitle
        val label = out.optString("label").ifEmpty { netdiskLabel(currentNetdisk) }
        netPill.text = label
        metaView.text = "${files.length()} 个文件  ·  共 ${humanSize(totalSize())}"
        selected.clear()
        rows.clear()
        extensions.clear()
        extFilter = ""
        search.setText("")
        extButton.text = "全部类型  ▾"
        listBox.removeAllViews()

        for (i in 0 until files.length()) {
            val f = files.getJSONObject(i)
            val row = a.fileRow(f) { checked ->
                if (checked) selected[f.optString("fid")] = f else selected.remove(f.optString("fid"))
                syncCount()
            }
            rows.add(row)
            listBox.addView(row.row)
            val ext = f.optString("name").substringAfterLast('.', "").lowercase()
            if (ext.isNotEmpty() && ext.length <= 6 && ext !in extensions) extensions.add(ext)
        }

        // 提醒：大文件要登录等限制来自 mobile.parse 的 limit 字段。
        val noteBox = topBox.findViewWithTag<LinearLayout>("noteBox")
        if (noteBox != null) {
            noteBox.removeAllViews()
            val limit = out.optString("limit")
            if (limit.isNotEmpty()) {
                noteBox.addView(a.warningRow(limit))
                noteBox.visibility = View.VISIBLE
            } else {
                noteBox.visibility = View.GONE
            }
        }
        syncCount()
        syncWhere()
        applyFilter()
    }

    private fun totalSize(): Long {
        var sum = 0L
        for (i in 0 until files.length()) {
            val f = files.optJSONObject(i) ?: continue
            sum += f.optLong("size")
        }
        return sum
    }

    /** 解析结果为空或纯目录时给一句可读的提示，不留白。 */
    fun bindEmpty() {
        titleView.text = "没有可下载的文件"
        netPill.text = netdiskLabel(currentNetdisk)
        metaView.text = "这个分享里没有文件"
        listBox.removeAllViews()
        rows.clear()
        selected.clear()
        cta.visibility = View.VISIBLE
        setCtaEnabled(false)
        syncCount()
    }

    private fun syncCount() {
        val picked = rows.filter { it.checked }
        var size = 0L
        picked.forEach { size += it.file?.optLong("size") ?: 0L }
        val visible = rows.count { it.row.visibility == View.VISIBLE }
        val total = rows.size
        val sb = StringBuilder()
        sb.append("已选 ${picked.size} 项")
        if (picked.isNotEmpty()) sb.append("  ·  共 ${humanSize(size)}")
        if (visible != total) sb.append("  ·  当前显示 $visible 个")
        countView.text = sb.toString()
        setCtaEnabled(picked.isNotEmpty())
    }

    private fun setCtaEnabled(on: Boolean) {
        cta.isEnabled = on
        cta.isClickable = on
        cta.background = if (on) {
            a.ripple(a.gradient(Palette.ACCENT_HI, Palette.ACCENT_LO, 18), 18, 0x33FFFFFF)
        } else {
            a.rounded(0xFFE7EBF2.toInt(), 18)
        }
        cta.setTextColor(if (on) Color.WHITE else 0xFF8A94A5.toInt())
        cta.elevation = if (on) a.dp(5).toFloat() else 0f
    }

    // ———————————————————— 筛选 / 选择 ————————————————————

    private fun showExtMenu() {
        // 非模态：用锚定在按钮上的 PopupMenu，不打断流程、不阻塞事件循环。
        val popup = android.widget.PopupMenu(a, extButton)
        popup.menu.add(0, 0, 0, "全部类型")
        extensions.forEachIndexed { i, ext -> popup.menu.add(0, i + 1, i + 1, ".$ext") }
        popup.setOnMenuItemClickListener { item ->
            extFilter = if (item.itemId == 0) "" else extensions[item.itemId - 1]
            extButton.text = (if (item.itemId == 0) "全部类型" else ".${extensions[item.itemId - 1]}") + "  ▾"
            applyFilter()
            true
        }
        popup.show()
    }

    private fun applyFilter() {
        val keyword = search.text.toString().trim().lowercase()
        for (row in rows) {
            val f = row.file ?: continue
            val name = f.optString("name")
            val ext = name.substringAfterLast('.', "").lowercase()
            val matchText = keyword.isEmpty() || name.lowercase().contains(keyword)
            val matchExt = extFilter.isEmpty() || ext == extFilter
            row.row.visibility = if (matchText && matchExt) View.VISIBLE else View.GONE
        }
        syncCount()
    }

    private fun setAll(checked: Boolean) {
        rows.forEach { row ->
            row.setChecked(checked)
            val f = row.file ?: return@forEach
            if (checked) selected[f.optString("fid")] = f else selected.remove(f.optString("fid"))
        }
        syncCount()
    }

    private fun invert() {
        rows.forEach { row ->
            val f = row.file ?: return@forEach
            val next = !row.checked
            row.setChecked(next)
            if (next) selected[f.optString("fid")] = f else selected.remove(f.optString("fid"))
        }
        syncCount()
    }

    private fun selectFiltered() {
        rows.forEach { row ->
            val f = row.file ?: return@forEach
            val visible = row.row.visibility == View.VISIBLE
            row.setChecked(visible)
            if (visible) selected[f.optString("fid")] = f else selected.remove(f.optString("fid"))
        }
        syncCount()
    }

    /** 推送前检查：选中的文件为空时返回 false（调用方负责提示）。 */
    fun hasSelection(): Boolean = rows.any { it.checked }

    /** 只保留勾选；返回勾选数量。 */
    fun selectedCount(): Int = rows.count { it.checked }

    private fun syncWhere() {
        val token = BridgePrefs.token(a)
        whereView.text = when {
            token.isNotBlank() -> "本机 · 已配置"
            else -> "改用系统分享"
        }
        whereView.compoundDrawableTintList = android.content.res.ColorStateList.valueOf(
            if (token.isNotBlank()) Palette.OK else Palette.INK3,
        )
    }

    fun refreshWhere() = syncWhere()
}
