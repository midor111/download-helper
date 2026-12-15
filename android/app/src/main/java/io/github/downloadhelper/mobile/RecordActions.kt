package io.github.downloadhelper.mobile

/** Activity 侧的本地历史操作：只改本机持久化记录，不取消解析/下载，也不触碰 GD。 */
internal val MainActivity.queueRecords: List<TaskRecord>
    get() = LocalStore.queue(this)

internal fun MainActivity.deleteRecentRecord(item: RecentItem) {
    val left = LocalStore.deleteRecent(this, item.url)
    if (page == MainActivity.PAGE_HOME) {
        home.renderRecent(left)
        home.snack(if (left.isEmpty()) "已删除这条记录，最近解析已清空" else "已删除这条最近解析记录", Tone.OK)
    }
}

internal fun MainActivity.clearRecentHistory() {
    LocalStore.clearRecent(this)
    if (page == MainActivity.PAGE_HOME) {
        home.renderRecent(LocalStore.recent(this))
        home.snack("已清空最近解析记录", Tone.OK)
    }
}

internal fun MainActivity.deleteQueueRecord(id: Long) {
    LocalStore.deleteQueue(this, id)
    refreshQueue()
    toast("已删除这条队列记录（不影响 GD 中的任务）")
}

internal fun MainActivity.clearQueueHistory() {
    LocalStore.clearQueue(this)
    refreshQueue()
    toast("已清空本机队列记录（不影响 GD 中的任务）")
}
