package io.github.downloadhelper.mobile

import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/**
 * 队列 / 历史页。
 *
 * 只展示本机记录的真实推送结果：URL 任务到底有没有被 GD 接收（create_task_result）、
 * 失败原因是什么。**不伪造 GD 的下载进度**——那由 GD 自己显示。
 * 删除只清本机历史记录，不取消 GD 中已提交的下载。
 */
class QueuePage(private val a: MainActivity) {

    val root = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(Palette.BG)
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }
    private val body = LinearLayout(a).apply { orientation = LinearLayout.VERTICAL }
    private val headActions = LinearLayout(a).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
    }
    private var pendingDeleteId: Long? = null
    private var confirmClear = false

    init {
        val head = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(24), a.dp(10), a.dp(24), a.dp(4))
        }
        head.addView(a.textView("下载队列", 31f, Palette.INK, 700, -0.02f), LinearLayout.LayoutParams(0, WRAP, 1f))
        head.addView(headActions)
        val refresh = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            isClickable = true
            setPadding(a.dp(8), a.dp(8), 0, a.dp(8))
            background = a.ripple(null, 12)
            setOnClickListener { a.refreshQueue() }
        }
        refresh.addView(a.icon(R.drawable.ic_refresh, 16, Palette.ACCENT).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(5)
        })
        refresh.addView(a.textView("刷新", 13.5f, Palette.ACCENT, 600, 0.01f))
        head.addView(refresh)
        root.addView(head)

        val scroll = ScrollView(a).apply {
            layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            isFillViewport = true
            overScrollMode = View.OVER_SCROLL_NEVER
        }
        body.setPadding(a.dp(22), a.dp(10), a.dp(22), a.dp(16))
        scroll.addView(body)
        root.addView(scroll)
        root.addView(a.tabBar(MainActivity.PAGE_QUEUE))
    }

    private fun actionLabel(label: String, color: Int, tagName: String? = null, onClick: () -> Unit): TextView =
        a.textView(label, 13f, color, 600, 0.01f).apply {
            setPadding(a.dp(9), a.dp(8), a.dp(5), a.dp(8))
            isClickable = true
            background = a.ripple(null, 12)
            contentDescription = label
            if (tagName != null) tag = tagName
            setOnClickListener { onClick() }
        }

    fun render(records: List<TaskRecord>) {
        body.removeAllViews()
        headActions.removeAllViews()
        if (records.none { it.id == pendingDeleteId }) pendingDeleteId = null
        if (records.isEmpty()) {
            pendingDeleteId = null
            confirmClear = false
            val empty = a.card {
                setPadding(a.dp(22), a.dp(24), a.dp(22), a.dp(24))
                addView(a.textView("还没有推送记录", 16f, Palette.INK, 600))
                addView(a.textView("解析一个分享并勾选文件推送给 GD 后，每个文件的结果会记录在这里。", 13f, Palette.INK2, 400).apply {
                    setLineSpacing(1.3f, 1f)
                    layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(8) }
                })
            }
            body.addView(empty)
            body.addView(a.textView("失败原因会具体写出来，比如需要登录后转存或直链已过期。", 12.5f, Palette.INK3, 400).apply {
                setLineSpacing(1.3f, 1f)
                setPadding(a.dp(4), a.dp(6), a.dp(4), 0)
            })
            return
        }

        if (confirmClear) {
            headActions.addView(actionLabel("取消", Palette.INK2) { confirmClear = false; render(records) })
            headActions.addView(actionLabel("确认清空", Palette.ERR, "confirmClearQueue") {
                confirmClear = false
                a.clearQueueHistory()
            }.apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(4) })
            body.addView(a.textView("只清除本机记录，不会取消 GD 里已提交的下载，也不影响最近解析。", 13f, Palette.INK2, 400).apply {
                setLineSpacing(1.25f, 1f)
                setPadding(a.dp(4), a.dp(2), a.dp(4), a.dp(8))
            })
        } else if (pendingDeleteId == null) {
            headActions.addView(actionLabel("清空", Palette.ACCENT, "clearQueue") {
                pendingDeleteId = null
                confirmClear = true
                render(records)
            })
        }

        // 按状态分组：失败的单列一组，方便处理；其余按时间倒序。
        val failed = records.filter { it.state == "FAILED" }
        val submitted = records.filter { it.state != "FAILED" }

        if (submitted.isNotEmpty()) {
            body.addView(sectionTitle("已交给 Ghost Downloader", a.dp(2), a.dp(8)))
            body.addView(recordCard(submitted))
        }
        if (failed.isNotEmpty()) {
            body.addView(sectionTitle("没推成的文件", if (submitted.isEmpty()) a.dp(2) else a.dp(16), a.dp(8)))
            body.addView(recordCard(failed))
        }
        body.addView(a.textView("这里只记录“有没有交给 GD、失败原因是什么”。下载进度、速度和完成状态请到 GD 里看。", 12.5f, Palette.INK3, 400).apply {
            setLineSpacing(1.3f, 1f)
            setPadding(a.dp(4), a.dp(8), a.dp(4), 0)
        })
    }

    private fun sectionTitle(label: String, top: Int, bottom: Int): TextView =
        a.textView(label, 13.5f, Palette.INK, 600, 0.01f).apply {
            setPadding(a.dp(4), top, a.dp(4), bottom)
        }

    private fun recordCard(list: List<TaskRecord>): View {
        val card = a.card(false) {
            list.forEachIndexed { index, r ->
                val confirming = pendingDeleteId == r.id
                val row = LinearLayout(a).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(a.dp(2), a.dp(10), a.dp(2), a.dp(10))
                    setOnClickListener { if (!confirmClear && pendingDeleteId == null) a.openRecord(r) }
                }
                row.addView(a.fileIcon(r.name, 42).apply {
                    (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(12)
                })
                val col = LinearLayout(a).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
                }
                col.addView(a.textView(r.name, 15f, Palette.INK, 600, 0.005f).apply {
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.MIDDLE
                })
                val meta = listOfNotNull(r.detail.takeIf { it.isNotEmpty() }, friendlyTime(r.at).takeIf { it.isNotEmpty() })
                    .joinToString("  ·  ")
                col.addView(a.textView(meta.ifEmpty { friendlyTime(r.at) }, 12.5f, Palette.INK3, 400).apply {
                    layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(4) }
                    maxLines = 2
                    ellipsize = android.text.TextUtils.TruncateAt.END
                })
                row.addView(col)
                if (!confirmClear) {
                    if (confirming) {
                        row.addView(actionLabel("取消", Palette.INK2) {
                            pendingDeleteId = null
                            render(a.queueRecords)
                        })
                        row.addView(actionLabel("确认删除", Palette.ERR, "confirmDeleteQueue") {
                            pendingDeleteId = null
                            a.deleteQueueRecord(r.id)
                        })
                    } else {
                        row.addView(actionLabel("删除", Palette.INK3, "deleteQueue") {
                            pendingDeleteId = r.id
                            confirmClear = false
                            render(a.queueRecords)
                        })
                        row.addView(a.icon(if (r.state == "FAILED") R.drawable.ic_err else R.drawable.ic_ok, 18, if (r.state == "FAILED") Palette.ERR else Palette.OK).apply {
                            (layoutParams as LinearLayout.LayoutParams).marginStart = a.dp(4)
                        })
                    }
                }
                addView(row)
                if (index != list.size - 1) addView(a.hairline(Palette.LINE_SOFT).apply {
                    layoutParams = LinearLayout.LayoutParams(MATCH, a.dp(1).coerceAtLeast(1)).apply {
                        marginStart = a.dp(54)
                    }
                })
            }
        }
        return card
    }
}
