package io.github.downloadhelper.mobile

/** 一条“最近解析”记录（只存标题/网盘/文件数/时间，不存直链与凭证）。 */
data class RecentItem(
    val url: String,
    val netdisk: String,
    val label: String,
    val title: String,
    val fileCount: Int,
    val at: Long,
)

/** 队列里的一条任务：只记录我们真实知道的状态，不伪造 GD 的下载进度。 */
data class TaskRecord(
    val id: Long,
    val name: String,
    /** SUBMITTED / FAILED */
    val state: String,
    val detail: String,
    val at: Long,
)
