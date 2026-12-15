package io.github.downloadhelper.mobile

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.MessageDigest

class UpdateHttpTest {
    @Rule @JvmField val temp = TemporaryFolder()

    private fun sha256(s: String): String =
        MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }

    private fun routed(server: MockWebServer): UpdateHttp {
        val base = server.url("/")
        val client = UpdateHttp.defaultClient().newBuilder().addInterceptor { chain ->
            val req = chain.request()
            val actual = base.newBuilder().encodedPath(req.url.encodedPath).encodedQuery(req.url.encodedQuery).build()
            chain.proceed(req.newBuilder().url(actual).build())
        }.build()
        return UpdateHttp(client)
    }

    private fun asset(name: String, size: Int, digest: String): String =
        "{\"name\":\"$name\",\"size\":$size,\"digest\":\"sha256:$digest\",\"browser_download_url\":\"https://github.com/midor111/download-helper/releases/download/v0.8.0-android.4/$name\"}"

    private fun releaseJson(assets: String): String =
        "{\"tag_name\":\"v0.8.0-android.4\",\"draft\":false,\"prerelease\":false,\"body\":\"更新说明\",\"assets\":[$assets]}"

    private fun manifest(count: Int = 80, size: Int = 5, digest: String = sha256("hello")): String =
        "{\"schema\":1,\"package\":\"io.github.downloadhelper.mobile\",\"versionCode\":4,\"versionName\":\"0.8.0\",\"apk\":\"DLHelper-android-arm64-debug.apk\",\"sha256\":\"$digest\",\"size\":$size}"

    @Test fun fetchLatestReadsAllAssetPagesAndReturnsAvailable() {
        val server = MockWebServer()
        // 真实 releases/latest 首响应 30 个资源；构造 29 个填充 + 1 个 APK。
        val filler = (1..29).joinToString(",") { asset("extra-$it.zip", 1, "00".repeat(32)) }
        val firstAssetsJson = "[$filler," + asset("DLHelper-android-arm64-debug.apk", 5, sha256("hello")) + "]"
        val first = firstAssetsJson.removePrefix("[").removeSuffix("]")
        val second = "[" + asset("android-update.json", 80, "11".repeat(32)) + "]"
        // releases/latest 首响应只带前 30 个资源（含 APK，无 manifest），下一页才带 manifest。
        server.enqueue(MockResponse().setResponseCode(200)
            .addHeader("Link", "<https://api.github.com/repositories/1/releases/2/assets?page=2>; rel=\"next\"")
            .setBody(releaseJson(first)))
        server.enqueue(MockResponse().setResponseCode(200).setBody(second))
        server.enqueue(MockResponse().setResponseCode(200).setBody(manifest(count = 80, size = 5, digest = sha256("hello"))))
        try {
            val result = routed(server).fetchLatest(3)
            assertTrue("expected Available but was $result", result is UpdateCheckResult.Available)
            val r = (result as UpdateCheckResult.Available).release
            assertEquals(4L, r.versionCode)
            assertEquals(sha256("hello"), r.sha256)
            assertEquals("latest + 第2页 assets + manifest", 3, server.requestCount)
        } finally { server.shutdown() }
    }

    @Test fun fetchLatestReportsRateLimitAndHttpFailure() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(403).setBody("rate limited"))
        server.enqueue(MockResponse().setResponseCode(503).setBody("down"))
        try {
            val http = routed(server)
            val limited = http.fetchLatest(3) as UpdateCheckResult.Failure
            assertTrue(limited.message.contains("限制了请求"))
            val down = http.fetchLatest(3) as UpdateCheckResult.Failure
            assertTrue(down.message.contains("暂时不可用"))
        } finally { server.shutdown() }
    }

    @Test fun downloadRejectsUntrustedRedirectAndOversizeAndMismatch() {
        val server = MockWebServer()
        val http = routed(server)
        val dir = File(temp.root, "updates")
        val release = AndroidRelease(4, "0.8.0", "v", "https://github.com/midor111/download-helper/releases/download/v/a.apk", sha256("hello"), 5, "")
        server.enqueue(MockResponse().setResponseCode(302).addHeader("Location", "https://evil.test/a.apk"))
        try {
            val e = assertThrows(UpdateException::class.java) { http.downloadApk(release, dir) { _, _ -> } }
            assertTrue(e.message!!.contains("不受信任"))
            assertFalse(File(dir, "update-4.apk").exists())
            assertFalse(File(dir, "update-4.apk.part").exists())
            server.enqueue(MockResponse().setBody("hello!"))
            val big = assertThrows(UpdateException::class.java) { http.downloadApk(release, dir) { _, _ -> } }
            assertTrue(big.message!!.contains("大小"))
            assertFalse(File(dir, "update-4.apk").exists())
            assertFalse(File(dir, "update-4.apk.part").exists())
            // 已有一个错误内容的旧文件时必须重新下载，不得走缓存捷径。
            dir.mkdirs()
            File(dir, "update-4.apk").writeText("xxxxx") // 长度相同但摘要错误，不能被缓存命中
            server.enqueue(MockResponse().setResponseCode(302).addHeader("Location", "https://release-assets.githubusercontent.com/a.apk"))
            server.enqueue(MockResponse().setResponseCode(200).setBody("world"))
            val bad = assertThrows(UpdateException::class.java) { http.downloadApk(release, dir) { _, _ -> } }
            assertTrue(bad.message!!.contains("SHA-256"))
            assertFalse("旧 APK 被删除，不能把未经本次校验的包交给安装器", File(dir, "update-4.apk").exists())
            assertFalse(File(dir, "update-4.apk.part").exists())
        } finally { server.shutdown() }
    }

    @Test fun downloadRejectsMissingDigestBeforeNetwork() {
        val release = AndroidRelease(4, "0.8.0", "v", "https://github.com/midor111/download-helper/releases/download/v/a.apk", "", 5, "")
        val server = MockWebServer()
        try {
            val e = assertThrows(UpdateException::class.java) { routed(server).downloadApk(release, File(temp.root, "updates")) { _, _ -> } }
            assertTrue(e.message!!.contains("摘要"))
            assertEquals(0, server.requestCount)
        } finally { server.shutdown() }
    }
}