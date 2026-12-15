package io.github.downloadhelper.mobile

import org.junit.Assert.*
import org.junit.Test

class LocalRecordsTest {
    private fun rd(url: String, title: String = url, at: Long = 1L) = RecentItem(url, "quark", "夸克网盘", title, 2, at)
    private fun task(id: Long, name: String = "file-$id", state: String = "SUBMITTED") = TaskRecord(id, name, state, "reason-$id", id)

    @Test fun deleteOneRecentKeepsOtherItemsAndOrder() {
        val all = listOf(rd("https://a", "A"), rd("https://b", "B"), rd("https://c", "C"))
        val left = LocalRecords.deleteRecent(all, "https://b")
        assertEquals(listOf("https://a", "https://c"), left.map { it.url })
        assertEquals("删除不应修改调用方持有的旧列表", "B", all[1].title)
    }

    @Test fun deletingLastRecentYieldsEmptyList() {
        val empty = LocalRecords.deleteRecent(listOf(rd("https://only")), "https://only")
        assertTrue(empty.isEmpty())
    }

    @Test fun deleteUnknownRecentLeavesHistoryUnchanged() {
        val all = listOf(rd("https://a"), rd("https://b"))
        assertEquals(all, LocalRecords.deleteRecent(all, "https://missing"))
    }

    @Test fun rememberDeduplicatesSameUrlMovesToFrontAndCapsAtFifty() {
        val first = (1..55).map { rd("https://old-$it", "old-$it", it.toLong()) }
        val withDuplicate = LocalRecords.remember(first, rd("https://old-40", "fresh", 999L))
        assertEquals(LocalRecords.MAX, withDuplicate.size)
        assertEquals("https://old-40", withDuplicate.first().url)
        assertEquals("fresh", withDuplicate.first().title)
        assertEquals(1, withDuplicate.count { it.url == "https://old-40" })
        assertFalse(withDuplicate.any { it.url == "https://old-55" })
    }

    @Test fun recentRoundTripKeepsAllVisibleFields() {
        val one = RecentItem("https://pan.quark.cn/s/abc", "quark", "夸克网盘", "资料 \"合集\"", 12, 1760000000000L)
        val decoded = LocalRecords.parseRecent(LocalRecords.encodeRecent(listOf(one)))
        assertEquals(listOf(one), decoded)
    }

    @Test fun corruptedOrMissingRecentDataIsShownAsEmptyNotCrash() {
        assertTrue(LocalRecords.parseRecent(null).isEmpty())
        assertTrue(LocalRecords.parseRecent("{broken").isEmpty())
        assertTrue(LocalRecords.parseRecent("[1,2]").isEmpty())
    }

    @Test fun deleteQueueOneKeepsOtherStatesDetailsAndSurvivors() {
        val all = listOf(task(7, "new"), task(4, "failed", "FAILED"), task(1, "old"))
        val left = LocalRecords.deleteQueue(all, 4)
        assertEquals(listOf(7L, 1L), left.map { it.id })
        assertEquals("reason-7", left[0].detail)
        assertEquals("old", left[1].name)
        assertEquals(3, all.size)
    }

    @Test fun queueRoundTripPreservesFailureReason() {
        val all = listOf(task(12, "大文件.zip", "FAILED"), task(11, "ok.pdf"))
        val decoded = LocalRecords.parseQueue(LocalRecords.encodeQueue(all))
        assertEquals(all, decoded)
    }

    @Test fun queueIdsKeepIncreasingAfterDeleteAndAppendCapsAtFifty() {
        val existing = listOf(task(10), task(3))
        val appended = LocalRecords.appendQueue(existing, listOf(task(0, "b"), task(0, "a")), now = 1234L)
        assertEquals(listOf("a", "b", "file-10", "file-3"), appended.map { it.name })
        assertEquals(listOf(12L, 11L, 10L, 3L), appended.map { it.id })
        assertEquals(listOf(1234L, 1234L), appended.take(2).map { it.at })
        val afterDelete = LocalRecords.deleteQueue(appended, 12)
        // LocalStore 持久化水位（highWater=12），删除最高 id 后仍从 13 起。
        val highWater = LocalRecords.nextQueueId(appended, 0L)
        val again = LocalRecords.appendQueue(afterDelete, listOf(task(0, "new")), now = 5678L, lastId = highWater)
        assertEquals("删除后新任务 id 不能复用被删的 12", 13L, again.first().id)
        // 即使整表被清空，持久化水位仍阻止 id 回绕。
        val afterClear = LocalRecords.appendQueue(emptyList(), listOf(task(0, "after-clear")), now = 1L, lastId = highWater)
        assertEquals(13L, afterClear.first().id)
        // 真实队列是新到旧（id 降序）；这里再额外验证乱序输入也能正确淘汰最旧。
        val fifty = LocalRecords.appendQueue((1..55).reversed().map { task(it.toLong()) }, listOf(task(0, "latest")), now = 9L)
        assertEquals(LocalRecords.MAX, fifty.size)
        assertEquals("latest", fifty.first().name)
        assertEquals(56L, fifty.first().id)
        assertFalse("最旧记录应被裁掉", fifty.any { it.id == 1L })
        assertTrue("裁剪后应保留刚追加的 id=56", fifty.any { it.id == 56L })
        val shuffled = LocalRecords.appendQueue((1..55).map { task(it.toLong()) }, listOf(task(0, "latest")), now = 9L)
        assertFalse("乱序输入也删最旧的 id=1", shuffled.any { it.id == 1L })
        assertTrue("乱序输入也保留新记录 id=56", shuffled.any { it.id == 56L })
    }

    @Test fun updateOnlyChangesMatchingTask() {
        val all = listOf(task(1), task(2))
        val updated = LocalRecords.updateTask(all, 2, "FAILED", "timeout")
        assertEquals("SUBMITTED", updated[0].state)
        assertEquals("FAILED", updated[1].state)
        assertEquals("timeout", updated[1].detail)
    }

    @Test fun corruptedQueueIsShownAsEmptyNotCrash() {
        assertTrue(LocalRecords.parseQueue(null).isEmpty())
        assertTrue(LocalRecords.parseQueue("oops").isEmpty())
        assertTrue(LocalRecords.parseQueue("{\"id\":1}").isEmpty())
    }
}