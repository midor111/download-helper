package io.github.downloadhelper.mobile

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.TimeUnit

/** 负责 GitHub 正式发布的读取、清单获取与安装包下载（不接触界面与安装权限）。 */
internal class UpdateHttp(private val client: OkHttpClient = defaultClient()) {
    @Volatile private var activeCall: okhttp3.Call? = null

    fun cancel() { activeCall?.cancel() }

    private fun open(request: Request, allowRedirects: Boolean): Response {
        var url = request.url
        val maxHops = if (allowRedirects) 6 else 0
        for (hop in 0..maxHops) {
            if (hop > 0 && !UpdateCore.isTrustedAssetRedirect(url.toString())) {
                throw UpdateException("更新服务重定向到了不受信任的地址，已取消更新")
            }
            val call = client.newCall(request.newBuilder().url(url).build())
            activeCall = call
            val response = call.execute()
            if (response.code in REDIRECT_CODES) {
                val location = response.header("Location")
                response.close()
                if (!allowRedirects || location.isNullOrBlank() || hop == maxHops) {
                    throw UpdateException("更新服务返回了异常重定向，已取消更新")
                }
                url = url.resolve(location) ?: throw UpdateException("更新服务重定向地址无效，已取消更新")
                continue
            }
            return response
        }
        throw UpdateException("更新服务重定向次数过多，已取消更新")
    }

    private fun statusError(code: Int, what: String): String = when (code) {
        403, 429 -> "检查更新失败：GitHub 暂时限制了请求（HTTP $code），请稍后再试"
        404 -> "暂未找到可用的安卓正式版本（HTTP 404）"
        in 500..599 -> "更新服务暂时不可用（HTTP $code），请稍后再试"
        else -> "${what}失败（HTTP $code）"
    }

    private fun readTextLimited(response: Response, maxBytes: Int, what: String): String {
        val body = response.body ?: throw UpdateException("${what}响应为空")
        if (body.contentLength() > maxBytes) throw UpdateException("${what}内容异常偏大，已取消更新")
        val input = body.byteStream()
        val out = ByteArrayOutputStream()
        val buf = ByteArray(8 * 1024)
        var total = 0
        input.use {
            while (true) {
                val n = it.read(buf)
                if (n < 0) break
                total += n
                if (total > maxBytes) throw UpdateException("${what}内容异常偏大，已取消更新")
                out.write(buf, 0, n)
            }
        }
        return out.toString("UTF-8")
    }

    private fun fetchManifest(asset: GithubAsset): String {
        val url = UpdateCore.trustedGithubUrl(asset.url, "更新清单")
        val request = Request.Builder().url(url).header("User-Agent", USER_AGENT).build()
        val response = open(request, allowRedirects = true)
        response.use { r ->
            if (r.code != 200) throw UpdateException(statusError(r.code, "下载更新清单"))
            return readTextLimited(r, UpdateSpec.MAX_METADATA_BYTES.toInt(), "更新清单")
        }
    }

    private fun fetchAllReleaseAssets(firstAssets: List<GithubAsset>, firstLink: String?): List<GithubAsset> {
        val all = firstAssets.toMutableList()
        var next = UpdateCore.nextAssetsPage(firstLink)
        var visited = 0
        while (next != null && visited < 8) {
            visited += 1
            val req = Request.Builder().url(next).header("User-Agent", USER_AGENT)
                .header("Accept", "application/vnd.github+json").header("X-GitHub-Api-Version", "2022-11-28").build()
            open(req, allowRedirects = false).use { r ->
                if (r.code != 200) return all
                val text = readTextLimited(r, 512 * 1024, "版本信息")
                all.addAll(UpdateCore.parseAssetPage(text))
                next = UpdateCore.nextAssetsPage(r.header("Link"))
            }
        }
        return all
    }

    /** 查询最新正式版本；没有 manifest 的旧 Release 只在带有服务端 SHA-256 摘要时才可回退。 */
    fun fetchLatest(currentVersionCode: Long): UpdateCheckResult {
        try {
            val request = Request.Builder()
                .url(UpdateSpec.API_URL)
                .header("Accept", "application/vnd.github+json")
                .header("X-GitHub-Api-Version", "2022-11-28")
                .header("User-Agent", USER_AGENT)
                .build()
            val response = open(request, allowRedirects = false)
            response.use { r ->
                if (r.code != 200) return UpdateCheckResult.Failure(statusError(r.code, "检查更新"))
                val text = readTextLimited(r, 512 * 1024, "版本信息")
                val raw = UpdateCore.parseGithubRelease(text)
                // releases/latest 默认只带前 30 个资源；资源更多时沿 Link 的 next 页合并，不能丢掉后续页的 APK。
                val pages = if (raw.assets.size >= 30) fetchAllReleaseAssets(raw.assets, r.header("Link")) else raw.assets
                val complete = raw.copy(assets = pages)
                val manifestAsset = pages.firstOrNull { it.name == UpdateSpec.MANIFEST_NAME }
                val manifest = if (manifestAsset == null) null else fetchManifest(manifestAsset)
                return UpdateCore.resolve(complete, manifest, currentVersionCode)
            }
        } catch (e: UpdateException) {
            return UpdateCheckResult.Failure(e.message ?: "更新信息校验失败")
        } catch (e: IOException) {
            return UpdateCheckResult.Failure("检查更新失败：无法连接 GitHub，请检查网络后重试")
        }
    }

    /** 下载到私有缓存；先写 .part，完整且摘要一致后才改名为可安装文件。 */
    fun downloadApk(release: AndroidRelease, directory: File, onProgress: (Long, Long) -> Unit): File {
        val url = UpdateCore.trustedGithubUrl(release.apkUrl, "安装包")
        if (!Regex("^[0-9a-f]{64}$").matches(release.sha256)) throw UpdateException("安装包缺少有效的 SHA-256 摘要，已取消更新")
        if (release.sizeBytes <= 0L || release.sizeBytes > UpdateSpec.MAX_APK_BYTES) throw UpdateException("安装包大小异常，已取消更新")
        if (!directory.isDirectory && !directory.mkdirs()) throw UpdateException("无法创建更新缓存目录")
        val finalFile = File(directory, "update-${release.versionCode}.apk")
        val part = File(directory, "update-${release.versionCode}.apk.part")
        if (finalFile.isFile && finalFile.length() == release.sizeBytes && sha256File(finalFile) == release.sha256) {
            onProgress(release.sizeBytes, release.sizeBytes)
            return finalFile
        }
        // 旧缓存校验不过就不能继续留下：否则下载/校验失败时安装器可能误用旧包。
        if (finalFile.exists()) finalFile.delete()
        val request = Request.Builder().url(url).header("User-Agent", USER_AGENT)
            .header("Accept", "application/vnd.android.package-archive").build()
        try {
            val response = open(request, allowRedirects = true)
            response.use { r ->
                if (r.code != 200) throw UpdateException(statusError(r.code, "下载安装包"))
                val body = r.body ?: throw UpdateException("下载安装包失败：服务器没有返回内容")
                val declared = body.contentLength()
                if (declared >= 0 && declared != release.sizeBytes) {
                    throw UpdateException("安装包大小与发布信息不一致，已取消下载")
                }
                val digest = MessageDigest.getInstance("SHA-256")
                var written = 0L
                var lastPct = -1
                part.delete()
                try {
                    FileOutputStream(part).use { out ->
                        body.byteStream().use { input ->
                            val buf = ByteArray(24 * 1024)
                            while (true) {
                                val n = input.read(buf)
                                if (n < 0) break
                                written += n
                                if (written > release.sizeBytes) throw UpdateException("安装包大小与发布信息不一致，已取消下载")
                                digest.update(buf, 0, n)
                                out.write(buf, 0, n)
                                val pct = ((written * 100L) / release.sizeBytes).toInt().coerceIn(0, 100)
                                if (pct != lastPct) { lastPct = pct; onProgress(written, release.sizeBytes) }
                            }
                        }
                    }
                    if (written != release.sizeBytes) throw UpdateException("安装包下载不完整，请重试")
                    val actual = digest.digest().joinToString("") { String.format(Locale.ROOT, "%02x", it.toInt() and 0xff) }
                    if (actual != release.sha256) throw UpdateException("安装包校验失败（SHA-256 不一致），已丢弃下载文件")
                    if (finalFile.exists() && !finalFile.delete()) throw UpdateException("无法替换旧安装包，请重试")
                    if (!part.renameTo(finalFile)) {
                        part.copyTo(finalFile, overwrite = true)
                        part.delete()
                    }
                    return finalFile
                } catch (t: Throwable) {
                    part.delete()
                    throw t
                }
            }
        } finally {
            activeCall = null
        }
    }

    companion object {
        private const val USER_AGENT = "DLHelper-Android"
        private val REDIRECT_CODES = setOf(301, 302, 303, 307, 308)

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .followRedirects(false)
            .followSslRedirects(false)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .build()

        fun sha256File(file: File): String {
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buf = ByteArray(24 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    digest.update(buf, 0, n)
                }
            }
            return digest.digest().joinToString("") { String.format(Locale.ROOT, "%02x", it.toInt() and 0xff) }
        }
    }
}