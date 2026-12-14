package io.github.downloadhelper.mobile

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 一条“最近解析”记录（只存标题/网盘/文件数/时间，不存直链与凭证）。 */
data class RecentItem(
    val url: String,
    val netdisk: String,
    val label: String,
    val title: String,
    val fileCount: Int,
    val at: Long,
)

/**
 * 本地持久化：解析历史 + 推送记录。
 *
 * 单独成文件的原因：MainActivity 要守 20KB 上限，且这些是纯数据读写、
 * 不含任何界面逻辑。最多各留 50 条，避免 SharedPreferences 无限膨胀。
 */
object LocalStore {
    private const val NAME = "dlhelper_local"
    private const val RECENT = "recent"
    private const val QUEUE = "queue"
    private const val MAX = 50

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun recent(context: Context): List<RecentItem> {
        val raw = prefs(context).getString(RECENT, "[]") ?: "[]"
        val out = mutableListOf<RecentItem>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                out.add(
                    RecentItem(
                        url = o.optString("url"),
                        netdisk = o.optString("netdisk"),
                        label = o.optString("label"),
                        title = o.optString("title"),
                        fileCount = o.optInt("file_count"),
                        at = o.optLong("at"),
                    ),
                )
            }
        } catch (t: Throwable) {
            // 旧数据损坏时当作空历史，不让界面崩在启动路径上。
        }
        return out
    }

    /** 记一条最近解析；同一链接去重并提到最前。 */
    fun remember(context: Context, item: RecentItem) {
        val list = recent(context).filterNot { it.url == item.url }.toMutableList()
        list.add(0, item)
        while (list.size > MAX) list.removeAt(list.size - 1)
        val arr = JSONArray()
        list.forEach { r ->
            arr.put(
                JSONObject()
                    .put("url", r.url).put("netdisk", r.netdisk).put("label", r.label)
                    .put("title", r.title).put("file_count", r.fileCount).put("at", r.at),
            )
        }
        prefs(context).edit().putString(RECENT, arr.toString()).apply()
    }

    fun queue(context: Context): List<TaskRecord> {
        val raw = prefs(context).getString(QUEUE, "[]") ?: "[]"
        val out = mutableListOf<TaskRecord>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                out.add(
                    TaskRecord(
                        id = o.optLong("id"),
                        name = o.optString("name"),
                        state = o.optString("state"),
                        detail = o.optString("detail"),
                        at = o.optLong("at"),
                    ),
                )
            }
        } catch (t: Throwable) {
            // 同上：损坏的数据视作空队列。
        }
        return out
    }

    private fun writeQueue(context: Context, list: List<TaskRecord>) {
        val arr = JSONArray()
        list.forEach { r ->
            arr.put(
                JSONObject().put("id", r.id).put("name", r.name)
                    .put("state", r.state).put("detail", r.detail).put("at", r.at),
            )
        }
        prefs(context).edit().putString(QUEUE, arr.toString()).apply()
    }

    /** 追加若干任务记录，返回带自增 id 的完整列表。 */
    fun appendQueue(context: Context, records: List<TaskRecord>): List<TaskRecord> {
        val list = queue(context).toMutableList()
        var id = list.maxOfOrNull { it.id } ?: 0L
        val now = System.currentTimeMillis()
        records.forEach { r ->
            id += 1
            list.add(0, r.copy(id = id, at = now))
        }
        while (list.size > MAX) list.removeAt(list.size - 1)
        writeQueue(context, list)
        return list
    }

    fun updateTask(context: Context, id: Long, state: String, detail: String) {
        val list = queue(context).map {
            if (it.id == id) it.copy(state = state, detail = detail) else it
        }
        writeQueue(context, list)
    }
}

/** 队列里的一条任务：只记录我们真实知道的状态，不伪造 GD 的下载进度。 */
data class TaskRecord(
    val id: Long,
    val name: String,
    /** SUBMITTED / FAILED */
    val state: String,
    val detail: String,
    val at: Long,
)

/** 把时间戳变成列表里看到的“刚刚 / 12:05 / 昨天 / 12 月 11 日”。 */
fun friendlyTime(at: Long, now: Long = System.currentTimeMillis()): String {
    if (at <= 0) return ""
    val diff = now - at
    if (diff < 60_000) return "刚刚"
    val d = Date(at)
    val hm = SimpleDateFormat("HH:mm", Locale.CHINA).format(d)
    val today = SimpleDateFormat("yyyyMMdd", Locale.CHINA).format(Date(now))
    val that = SimpleDateFormat("yyyyMMdd", Locale.CHINA).format(d)
    if (today == that) return hm
    val yesterday = SimpleDateFormat("yyyyMMdd", Locale.CHINA).format(Date(now - 86_400_000))
    if (that == yesterday) return "昨天"
    return SimpleDateFormat("M 月 d 日", Locale.CHINA).format(d)
}

/** 网盘中文名（从 netdisk key 映射），未知时原样返回。 */
fun netdiskLabel(netdisk: String): String = when (netdisk) {
    "quark" -> "夸克网盘"
    "baidu" -> "百度网盘"
    "uc" -> "UC 网盘"
    "lanzou" -> "蓝奏云"
    "ilanzou" -> "蓝奏云优享"
    "feijipan" -> "小飞机盘"
    else -> netdisk.ifEmpty { "网盘" }
}
