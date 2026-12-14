package io.github.downloadhelper.mobile

import android.graphics.Color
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
 */
class QueuePage(private val a: MainActivity) {

    val root = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(Palette.BG)
        layoutParams = LinearLayout.LayoutParams(MATCH, MATCH)
    }
    private val body = LinearLayout(a).apply { orientation = LinearLayout.VERTICAL }

    init {
        val head = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(a.dp(24), a.dp(10), a.dp(24), a.dp(4))
        }
        head.addView(a.textView("下载队列", 31f, Palette.INK, 700, -0.02f), LinearLayout.LayoutParams(0, WRAP, 1f))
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

    fun render(records: List<TaskRecord>) {
        body.removeAllViews()
        if (records.isEmpty()) {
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

        // 按状态分组：失败的单列一组，方便处理；其余按时间倒序。
        val failed = records.filter { it.state == "FAILED" }
        val submitted = records.filter { it.state != "FAILED" }

        if (submitted.isNotEmpty()) {
            body.addView(a.textView("已交给 Ghost Downloader", 13.5f, Palette.INK, 600, 0.01f).apply {
                setPadding(a.dp(4), a.dp(2), a.dp(4), a.dp(8))
            })
            body.addView(recordCard(submitted))
        }
        if (failed.isNotEmpty()) {
            body.addView(a.textView("没推成的文件", 13.5f, Palette.INK, 600, 0.01f).apply {
                setPadding(a.dp(4), a.dp(16), a.dp(4), a.dp(8))
            })
            body.addView(recordCard(failed))
        }
        body.addView(a.textView("这里只记录“有没有交给 GD、失败原因是什么”。下载进度、速度和完成状态请到 GD 里看。", 12.5f, Palette.INK3, 400).apply {
            setLineSpacing(1.3f, 1f)
            setPadding(a.dp(4), a.dp(8), a.dp(4), 0)
        })
    }

    private fun recordCard(list: List<TaskRecord>): View {
        val card = a.card(false) {
            list.forEachIndexed { index, r ->
                val row = LinearLayout(a).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(a.dp(2), a.dp(13), a.dp(2), a.dp(13))
                    isClickable = true
                    background = a.ripple(null, 12)
                    setOnClickListener { a.openRecord(r) }
                }
                row.addView(a.fileIcon(r.name, 42).apply {
                    (layoutParams as LinearLayout.LayoutParams).marginEnd = a.dp(13)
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
                if (r.state == "FAILED") {
                    row.addView(a.icon(R.drawable.ic_err, 18, Palette.ERR).apply {
                        (layoutParams as LinearLayout.LayoutParams).marginStart = a.dp(8)
                    })
                } else {
                    row.addView(a.icon(R.drawable.ic_ok, 18, Palette.OK).apply {
                        (layoutParams as LinearLayout.LayoutParams).marginStart = a.dp(8)
                    })
                }
                addView(row)
                if (index != list.size - 1) addView(a.hairline(Palette.LINE_SOFT).apply {
                    layoutParams = LinearLayout.LayoutParams(MATCH, a.dp(1).coerceAtLeast(1)).apply {
                        marginStart = a.dp(55)
                    }
                })
            }
        }
        return card
    }
}
