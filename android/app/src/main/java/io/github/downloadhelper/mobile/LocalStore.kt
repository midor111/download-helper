package io.github.downloadhelper.mobile

import android.content.Context
import android.content.SharedPreferences
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 本地持久化：解析历史 + 推送记录；数据规则在 LocalRecords（纯 Kotlin，可离线单测）。 */
object LocalStore {
    private const val NAME = "dlhelper_local"
    private const val RECENT = "recent"
    private const val QUEUE = "queue"
    private const val QUEUE_LAST_ID = "queue_last_id"

    private fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun recent(context: Context): List<RecentItem> =
        LocalRecords.parseRecent(prefs(context).getString(RECENT, "[]"))

    private fun writeRecent(context: Context, list: List<RecentItem>) {
        prefs(context).edit().putString(RECENT, LocalRecords.encodeRecent(list)).apply()
    }

    /** 记一条最近解析；同一链接去重并提到最前。 */
    fun remember(context: Context, item: RecentItem) {
        writeRecent(context, LocalRecords.remember(recent(context), item))
    }

    /** 删除一条最近解析（按分享链接定位）；返回剩余记录。 */
    fun deleteRecent(context: Context, url: String): List<RecentItem> {
        val left = LocalRecords.deleteRecent(recent(context), url)
        writeRecent(context, left)
        return left
    }

    /** 清空最近解析；其它本地数据（队列、登录态、设置）不受影响。 */
    fun clearRecent(context: Context) {
        prefs(context).edit().remove(RECENT).apply()
    }

    fun queue(context: Context): List<TaskRecord> =
        LocalRecords.parseQueue(prefs(context).getString(QUEUE, "[]"))

    private fun writeQueue(context: Context, list: List<TaskRecord>) {
        prefs(context).edit().putString(QUEUE, LocalRecords.encodeQueue(list)).apply()
    }

    /** 追加若干任务记录，返回带自增 id 的完整列表；id 水位独立持久化，删除后也不复用。 */
    fun appendQueue(context: Context, records: List<TaskRecord>): List<TaskRecord> {
        val p = prefs(context)
        val current = queue(context)
        val highWater = LocalRecords.nextQueueId(current, p.getLong(QUEUE_LAST_ID, 0L))
        val list = LocalRecords.appendQueue(current, records, System.currentTimeMillis(), highWater)
        val nextHighWater = LocalRecords.nextQueueId(list, highWater)
        p.edit().putString(QUEUE, LocalRecords.encodeQueue(list)).putLong(QUEUE_LAST_ID, nextHighWater).apply()
        return list
    }

    fun updateTask(context: Context, id: Long, state: String, detail: String) {
        writeQueue(context, LocalRecords.updateTask(queue(context), id, state, detail))
    }

    /** 删除一条队列记录（按自增 id 定位）；返回剩余记录。 */
    fun deleteQueue(context: Context, id: Long): List<TaskRecord> {
        val left = LocalRecords.deleteQueue(queue(context), id)
        writeQueue(context, left)
        return left
    }

    /** 清空本机的队列记录；不取消 GD 中已提交的下载，也不动最近解析。id 水位保留，避免复用。 */
    fun clearQueue(context: Context) {
        prefs(context).edit().remove(QUEUE).apply()
    }
}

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