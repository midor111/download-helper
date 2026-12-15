package io.github.downloadhelper.mobile

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.MessageDigest
import java.util.Base64

class UpdateCoreTest {
    private val sha = "ab".repeat(32)
    private fun releaseJson(tag: String = "v0.8.0-android.4", extra: String = ""): String = """
        {"tag_name":"$tag","draft":false,"prerelease":false,"body":"修复与改进","assets":[
          {"name":"android-update.json","size":120,"browser_download_url":"https://github.com/midor111/download-helper/releases/download/$tag/android-update.json"},
          {"name":"DLHelper-android-arm64-debug.apk","size":12345,"digest":"sha256:$sha","browser_download_url":"https://github.com/midor111/download-helper/releases/download/$tag/DLHelper-android-arm64-debug.apk"},
          {"name":"DownloadHelper-0.8.0-win64.zip","size":555,"browser_download_url":"https://github.com/midor111/download-helper/releases/download/$tag/DownloadHelper-win64.zip"}
          $extra
        ]}
    """.trimIndent()

    private fun manifest(code: Long = 4, size: Long = 12345, shaValue: String = sha): String = """
        {"schema":1,"package":"io.github.downloadhelper.mobile","versionCode":$code,"versionName":"0.8.0","apk":"DLHelper-android-arm64-debug.apk","sha256":"$shaValue","size":$size}
    """.trimIndent()

    @Test fun prefersManifestAndReturnsAvailableNewerRelease() {
        val parsed = UpdateCore.parseGithubRelease(releaseJson())
        val result = UpdateCore.resolve(parsed, manifest(), 2)
        assertTrue(result is UpdateCheckResult.Available)
        val r = (result as UpdateCheckResult.Available).release
        assertEquals(4L, r.versionCode)
        assertEquals("0.8.0", r.versionName)
        assertEquals(sha, r.sha256)
        assertTrue(r.apkUrl.endsWith(".apk"))
        assertEquals("修复与改进", r.notes)
    }

    @Test fun sameVersionIsUpToDateEvenIfManifestDeclaresEqualCode() {
        val parsed = UpdateCore.parseGithubRelease(releaseJson())
        assertTrue(UpdateCore.resolve(parsed, manifest(code = 2), 2) is UpdateCheckResult.UpToDate)
    }

    @Test fun nonAndroidReleaseWithOnlyWindowsZipIsNotOfferedAsAndroid() {
        // 新版本（无 manifest 回退资格）只有 Windows zip 时必须报错，不能把 zip 当安卓包。
        val raw = UpdateCore.parseGithubRelease("{\"tag_name\":\"v0.8.0-android.4\",\"assets\":[{\"name\":\"x-win64.zip\",\"size\":10,\"digest\":\"sha256:$sha\",\"browser_download_url\":\"https://github.com/midor111/download-helper/releases/download/v0.8.0-android.4/x-win64.zip\"}]}")
        val out = UpdateCore.resolve(raw, null, 2)
        assertTrue(out is UpdateCheckResult.Failure)
        assertTrue((out as UpdateCheckResult.Failure).message.contains("清单"))
        val oldKnown = UpdateCore.parseGithubRelease("{\"tag_name\":\"v0.7.0-android.3\",\"assets\":[{\"name\":\"x-win64.zip\",\"size\":10,\"digest\":\"sha256:$sha\",\"browser_download_url\":\"https://github.com/midor111/download-helper/releases/download/v0.7.0-android.3/x-win64.zip\"}]}")
        val oldOut = UpdateCore.resolve(oldKnown, null, 0)
        assertTrue(oldOut is UpdateCheckResult.Failure && oldOut.message.contains("安装包"))
        assertTrue("旧版本已最新也应拒绝缺 APK 的异常发布", UpdateCore.resolve(oldKnown, null, 1) is UpdateCheckResult.Failure)
    }

    @Test fun draftAndPrereleaseAreRejected() {
        val draft = UpdateCore.parseGithubRelease(releaseJson().replace("\"draft\":false", "\"draft\":true"))
        assertTrue(UpdateCore.resolve(draft, manifest(), 2) is UpdateCheckResult.Failure)
        val pre = UpdateCore.parseGithubRelease(releaseJson().replace("\"prerelease\":false", "\"prerelease\":true"))
        val out = UpdateCore.resolve(pre, manifest(), 2)
        assertTrue(out is UpdateCheckResult.Failure && out.message.contains("预发布"))
    }

    @Test fun missingOrWrongDigestIsRejected() {
        val noDigest = UpdateCore.parseGithubRelease(releaseJson().replace("\"digest\":\"sha256:$sha\",", ""))
        // 有名单时仍需要下载字节的摘要；assets 自身 digest 缺失不阻止读取清单，但最终明确用清单摘要。
        val withManifest = UpdateCore.resolve(noDigest, manifest(), 2)
        assertTrue(withManifest is UpdateCheckResult.Available)
        // 旧版真实 tag 缺 digest 必须拒绝（没有清单也没有可信摘要）。
        val oldNoDigest = UpdateCore.parseGithubRelease(releaseJson(tag = "v0.7.0-android.3").replace("\"digest\":\"sha256:$sha\",", ""))
        val legacy = UpdateCore.resolve(oldNoDigest, null, 1)
        assertTrue(legacy is UpdateCheckResult.Failure && legacy.message.contains("摘要"))
        val badDigest = UpdateCore.parseGithubRelease(releaseJson().replace("sha256:$sha", "sha256:${sha.dropLast(1)}0"))
        assertTrue(UpdateCore.resolve(badDigest, manifest(), 2) is UpdateCheckResult.Failure)
        val manifestNoDigest = UpdateCore.parseGithubRelease(releaseJson().replace("\"digest\":\"sha256:$sha\",", ""))
        assertTrue("manifest 自带可信摘要时可不依赖 asset digest", UpdateCore.resolve(manifestNoDigest, manifest(code = 4), 2) is UpdateCheckResult.Available)
    }

    @Test fun manifestPackageVersionApkSizeMustAgree() {
        val raw = UpdateCore.parseGithubRelease(releaseJson())
        assertTrue(UpdateCore.resolve(raw, manifest().replace("io.github.downloadhelper.mobile", "evil.pkg"), 2) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(raw, manifest().replace("DLHelper-android-arm64-debug.apk", "other.apk"), 2) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(raw, manifest(size = 12), 2) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(raw, manifest(shaValue = "nothex"), 2) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(raw, manifest().replace("\"schema\":1", "\"schema\":99"), 2) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(raw, manifest(code = 0), 2) is UpdateCheckResult.Failure)
    }

    @Test fun untrustedDownloadAndRedirectTargetsAreRejected() {
        for (url in listOf(
            "http://github.com/midor111/download-helper/releases/download/v1/a.apk",
            "https://github.com.evil.test/midor111/download-helper/releases/download/v1/a.apk",
            "https://github.com:8443/midor111/download-helper/releases/download/v1/a.apk",
            "https://evil@github.com/midor111/download-helper/releases/download/v1/a.apk",
            "https://github.com/other/repo/releases/download/v1/a.apk",
            "https://github.com/midor111/download-helper/releases/download/../../evil/a.apk",
        )) {
            assertThrows(UpdateException::class.java) { UpdateCore.trustedGithubUrl(url, "安装包") }
        }
        assertFalse(UpdateCore.isTrustedAssetRedirect("http://release-assets.githubusercontent.com/x.apk"))
        assertFalse(UpdateCore.isTrustedAssetRedirect("https://evil-release-assets.githubusercontent.com.attacker.test/x.apk"))
        assertFalse(UpdateCore.isTrustedAssetRedirect("https://github.com:444/x.apk"))
        assertTrue(UpdateCore.isTrustedAssetRedirect("https://release-assets.githubusercontent.com/github-production/token=abc"))
        assertTrue(UpdateCore.isTrustedAssetRedirect("https://objects.githubusercontent.com/x"))
    }

    @Test fun githubErrorMessageIsReadable() {
        val out = assertThrows(UpdateException::class.java) { UpdateCore.parseGithubRelease("{\"message\":\"API rate limit exceeded\"}") }
        assertTrue(out.message!!.contains("API rate limit exceeded"))
    }

    @Test fun legacyFallbackOnlyAllowsKnownHistoricalTagsAndNeverInventsRevisionVersionCodes() {
        val oldAndroidTag = UpdateCore.parseGithubRelease(releaseJson(tag = "v0.7.0-android.3"))
        // v0.7.0-android.3 里真实 APK 的 versionCode 是 1（不是 tag 里的 3）；旧安装包应判为已是最新。
        assertTrue(UpdateCore.resolve(oldAndroidTag, null, 1) is UpdateCheckResult.UpToDate)
        assertTrue(UpdateCore.resolve(UpdateCore.parseGithubRelease(releaseJson(tag = "v0.7.0")), null, 1) is UpdateCheckResult.UpToDate)
        // 旧版用户（versionCode 1）能看到第一个带清单的新版本 800004。
        val newRelease = UpdateCore.parseGithubRelease(releaseJson(tag = "v0.8.0-android.4"))
        val available = UpdateCore.resolve(newRelease, manifest(code = 800004), 1)
        assertTrue(available is UpdateCheckResult.Available)
        assertEquals(800004L, (available as UpdateCheckResult.Available).release.versionCode)
        // 新版本缺清单时拒绝，不能反推成 revision=4 或误给旧版；新的未知 tag 同样拒绝。
        assertTrue(UpdateCore.resolve(newRelease, null, 1) is UpdateCheckResult.Failure)
        assertTrue(UpdateCore.resolve(newRelease, null, 800004) is UpdateCheckResult.Failure)
        val unknownOldStyle = UpdateCore.parseGithubRelease(releaseJson(tag = "v0.9.0-android.1"))
        assertTrue(UpdateCore.resolve(unknownOldStyle, null, 1) is UpdateCheckResult.Failure)
    }
    @Test fun assetPaginationLinkIsStrictlyGithubOnly() {
        assertEquals("https://api.github.com/repositories/1/releases/2/assets?page=2", UpdateCore.nextAssetsPage("<https://api.github.com/repositories/1/releases/2/assets?page=2>; rel=\"next\", <https://api.github.com/x>; rel=\"last\""))
        assertNull(UpdateCore.nextAssetsPage("<http://api.github.com/x>; rel=\"next\""))
        assertNull(UpdateCore.nextAssetsPage("<https://evil.test/x>; rel=\"next\""))
    }

    @Test fun downloaderAcceptsVerifiedBytesThroughTrustedRedirectAndCachesThem() {
        val body = "fake apk bytes for verified download test".toByteArray()
        val digest = MessageDigest.getInstance("SHA-256").digest(body).joinToString("") { "%02x".format(it) }
        val server = MockWebServer()
        val client = UpdateHttp.defaultClient()
        val rewritten = client.newBuilder().addInterceptor { chain ->
            val req = chain.request()
            val actual = server.url("/").newBuilder().encodedPath(req.url.encodedPath).build()
            chain.proceed(req.newBuilder().url(actual).build())
        }.build()
        val http = UpdateHttp(rewritten)
        val release = AndroidRelease(4, "0.8.0", "v0.8.0-android.4", "https://github.com/midor111/download-helper/releases/download/v0.8.0-android.4/DLHelper-android-arm64-debug.apk", digest, body.size.toLong(), "")
        server.enqueue(MockResponse().setResponseCode(302).addHeader("Location", "https://release-assets.githubusercontent.com/redirected.apk"))
        server.enqueue(MockResponse().setResponseCode(200).setBody(okio.Buffer().write(body)))
        val dir = File(temp.root, "updates")
        val seen = mutableListOf<Long>()
        try {
            val file = http.downloadApk(release, dir) { done, _ -> seen.add(done) }
            assertEquals(body.size.toLong(), file.length())
            assertArrayEquals(body, file.readBytes())
            assertEquals(body.size.toLong(), seen.last())
            assertEquals(2, server.requestCount)
            val cached = http.downloadApk(release, dir) { _, _ -> }
            assertEquals(file.absolutePath, cached.absolutePath)
            assertEquals(2, server.requestCount)
        } finally { server.shutdown() }
    }

    @Test fun downloaderDropsTamperedOrTruncatedBody() {
        val body = "good bytes".toByteArray()
        val wrong = "00".repeat(32)
        val server = MockWebServer()
        val base = server.url("/")
        val client = UpdateHttp.defaultClient().newBuilder().addInterceptor { chain ->
            val req = chain.request()
            val actual = req.url.newBuilder().scheme(base.scheme).host(base.host).port(base.port).build()
            chain.proceed(req.newBuilder().url(actual).build())
        }.build()
        val http = UpdateHttp(client)
        val release = AndroidRelease(4, "0.8.0", "v", "https://github.com/midor111/download-helper/releases/download/v/a.apk", wrong, body.size.toLong(), "")
        val dir = File(temp.root, "updates")
        server.enqueue(MockResponse().setBody(okio.Buffer().write(body)))
        try {
            val tampered = assertThrows(UpdateException::class.java) { http.downloadApk(release, dir) { _, _ -> } }
            assertTrue(tampered.message!!.contains("SHA-256"))
            assertFalse(File(dir, "update-4.apk").exists())
            assertFalse(File(dir, "update-4.apk.part").exists())
            server.enqueue(MockResponse().setBody("short"))
            val truncated = assertThrows(UpdateException::class.java) { http.downloadApk(release.copy(sha256 = sha256("short")), dir) { _, _ -> } }
            assertTrue(truncated.message!!.contains("大小"))
            assertFalse(File(dir, "update-4.apk").exists())
            assertFalse(File(dir, "update-4.apk.part").exists())
        } finally { server.shutdown() }
    }

    private fun sha256(s: String): String = MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }

    @Rule @JvmField val temp = TemporaryFolder()
}