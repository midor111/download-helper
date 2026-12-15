package io.github.downloadhelper.mobile

import org.json.JSONArray
import org.json.JSONObject

/**
 * 最近解析 / 队列记录的纯数据规则（不依赖 Android，可在 JVM 上真跑）。
 * 只负责 JSON 编解码与列表操作；落盘与清除由 LocalStore 负责。
 */
internal object LocalRecords {
    const val MAX = 50

    fun parseRecent(raw: String?): List<RecentItem> {
        val out = mutableListOf<RecentItem>()
        try {
            val arr = JSONArray(raw ?: "[]")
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
            return emptyList()
        }
        return out
    }

    fun encodeRecent(list: List<RecentItem>): String {
        val arr = JSONArray()
        list.forEach { r ->
            arr.put(
                JSONObject()
                    .put("url", r.url).put("netdisk", r.netdisk).put("label", r.label)
                    .put("title", r.title).put("file_count", r.fileCount).put("at", r.at),
            )
        }
        return arr.toString()
    }

    /** 记一条最近解析；同一链接去重并提到最前，最多保留 MAX 条。 */
    fun remember(list: List<RecentItem>, item: RecentItem): List<RecentItem> {
        val next = list.filterNot { it.url == item.url }.toMutableList()
        next.add(0, item)
        while (next.size > MAX) next.removeAt(next.size - 1)
        return next
    }

    /** 只删除指定 url 的那条，其它记录顺序不变。 */
    fun deleteRecent(list: List<RecentItem>, url: String): List<RecentItem> =
        list.filterNot { it.url == url }

    fun parseQueue(raw: String?): List<TaskRecord> {
        val out = mutableListOf<TaskRecord>()
        try {
            val arr = JSONArray(raw ?: "[]")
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
            return emptyList()
        }
        return out
    }

    fun encodeQueue(list: List<TaskRecord>): String {
        val arr = JSONArray()
        list.forEach { r ->
            arr.put(
                JSONObject().put("id", r.id).put("name", r.name)
                    .put("state", r.state).put("detail", r.detail).put("at", r.at),
            )
        }
        return arr.toString()
    }

    /** 追加若干任务记录，返回带自增 id 的完整列表；超出上限裁掉最旧记录。 */
    fun appendQueue(list: List<TaskRecord>, records: List<TaskRecord>, now: Long): List<TaskRecord> =
        appendQueue(list, records, now, lastId = nextQueueId(list, 0L))

    /** 由持久化的计数器决定下一个 id：删除记录后也不能复用 id，否则会误删/错改新记录。 */
    fun appendQueue(list: List<TaskRecord>, records: List<TaskRecord>, now: Long, lastId: Long): List<TaskRecord> {
        val next = list.toMutableList()
        var id = maxOf(lastId, next.maxOfOrNull { it.id } ?: 0L)
        records.forEach { r ->
            id += 1
            next.add(0, r.copy(id = id, at = now))
        }
        // 不依赖调用方给的顺序：超限时淘汰 id 最小（最旧）的记录，保留新追加的。
        while (next.size > MAX) {
            val oldest = next.minByOrNull { it.id } ?: break
            next.remove(oldest)
        }
        return next
    }

    /** 持久化 id 水位与当前最大 id 的较大值；旧数据没有计数器时兼容从最大 id 续上。 */
    fun nextQueueId(list: List<TaskRecord>, persistedLastId: Long): Long =
        maxOf(persistedLastId, list.maxOfOrNull { it.id } ?: 0L)

    fun updateTask(list: List<TaskRecord>, id: Long, state: String, detail: String): List<TaskRecord> =
        list.map { if (it.id == id) it.copy(state = state, detail = detail) else it }

    /** 按自增 id 只删一条；其余记录（包括失败原因）保持不变。 */
    fun deleteQueue(list: List<TaskRecord>, id: Long): List<TaskRecord> = list.filterNot { it.id == id }
}