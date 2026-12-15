package io.github.downloadhelper.mobile

import org.json.JSONObject
import java.net.URI
import java.util.Locale

/** 安卓应用内更新：只认本仓库 GitHub 正式 Release 中的安装包及校验值。 */
internal object UpdateSpec {
    const val REPOSITORY = "midor111/download-helper"
    const val API_URL = "https://api.github.com/repos/$REPOSITORY/releases/latest"
    const val MANIFEST_NAME = "android-update.json"
    const val EXPECTED_PACKAGE = "io.github.downloadhelper.mobile"
    const val SCHEMA = 1
    const val MAX_APK_BYTES = 200L * 1024 * 1024
    const val MAX_METADATA_BYTES = 64L * 1024
    const val MAX_NOTES_CHARS = 1500
    const val SIGNATURE_MISMATCH = "安装包签名与当前应用不一致，系统不允许覆盖安装。请从同一发布渠道获取安装包；首次切换签名可能需要卸载旧版后重新安装（本机记录会清除）。"
}

internal class UpdateException(message: String) : Exception(message)
internal class UpdateCancelled : Exception()

internal data class GithubAsset(
    val name: String,
    val url: String,
    val size: Long,
    val sha256: String?,
)

internal data class GithubRelease(
    val tag: String,
    val draft: Boolean,
    val prerelease: Boolean,
    val notes: String,
    val assets: List<GithubAsset>,
)

internal data class AndroidRelease(
    val versionCode: Long,
    val versionName: String,
    val tag: String,
    val apkUrl: String,
    val sha256: String,
    val sizeBytes: Long,
    val notes: String,
)

internal sealed class UpdateCheckResult {
    data class Available(val release: AndroidRelease) : UpdateCheckResult()
    data class UpToDate(val latestVersionName: String?) : UpdateCheckResult()
    data class Failure(val message: String) : UpdateCheckResult()
}

internal data class UpdateManifest(
    val packageName: String,
    val versionCode: Long,
    val versionName: String,
    val apk: String,
    val sha256: String,
    val size: Long,
)

internal object UpdateCore {
    private val HEX64 = Regex("^[0-9a-f]{64}$")

    private fun invalid(message: String): Nothing = throw UpdateException(message)

    private fun requireText(raw: String, maxBytes: Int, what: String): String {
        if (raw.isEmpty() || raw.length > maxBytes) invalid("更新服务返回的${what}异常，已取消更新")
        return raw
    }

    private fun shaFromDigest(digest: String): String? {
        val parts = digest.trim().split(":", limit = 2)
        if (parts.size == 2 && parts[0].equals("sha256", ignoreCase = true)) {
            val hex = parts[1].lowercase(Locale.ROOT)
            if (!HEX64.matches(hex)) invalid("更新服务返回的安装包摘要格式不正确")
            return hex
        }
        return null
    }

    internal fun trustedGithubUrl(text: String, what: String): String {
        val uri = try { URI(text.trim()) } catch (t: Throwable) { invalid("$what 地址格式不正确，已取消更新") }
        if (!uri.scheme.equals("https", ignoreCase = true) || !uri.host.equals("github.com", ignoreCase = true)) {
            invalid("$what 不是受信任的 GitHub HTTPS 地址，已取消更新")
        }
        if (uri.port != -1 && uri.port != 443) invalid("$what 使用了非标准端口，已取消更新")
        if (uri.userInfo != null) invalid("$what 含有不允许的地址信息，已取消更新")
        val prefix = "/${UpdateSpec.REPOSITORY}/releases/download/"
        val path = uri.path.orEmpty()
        if (!path.startsWith(prefix) || path.length <= prefix.length) {
            invalid("$what 不属于本应用的发布仓库，已取消更新")
        }
        // URI 不会自动压平 .. / %2e%2e：拒绝任何可能逃出发布下载目录的路径。
        val normalized = uri.normalize().path.orEmpty()
        if (normalized != path || path.split('/').any { it == ".." || it == "." } || Regex("(?i)%2e|%2f|%5c").containsMatchIn(path)) {
            invalid("$what 地址包含不允许的路径，已取消更新")
        }
        return uri.toASCIIString()
    }

    /** 仅放行 GitHub 及其发布资源节点作为安装包/清单的重定向目标。 */
    fun isTrustedAssetRedirect(text: String): Boolean {
        val uri = try { URI(text) } catch (t: Throwable) { return false }
        if (!uri.scheme.equals("https", ignoreCase = true)) return false
        if (uri.port != -1 && uri.port != 443) return false
        if (uri.userInfo != null) return false
        val host = uri.host?.lowercase(Locale.ROOT) ?: return false
        return host == "github.com" || host == "objects.githubusercontent.com" ||
            host == "release-assets.githubusercontent.com"
    }

    /** 从服务端返回的 Link 头里找出下一份 assets 清单地址（只接受 github.com HTTPS）。 */
    fun nextAssetsPage(linkHeader: String?): String? {
        if (linkHeader.isNullOrBlank()) return null
        for (part in linkHeader.split(",")) {
            val section = part.trim()
            if (!section.contains("rel=\"next\"") && !section.contains("rel=next")) continue
            val target = Regex("<([^>]+)>").find(section)?.groupValues?.get(1) ?: continue
            val uri = try { URI(target) } catch (t: Throwable) { continue }
            val host = uri.host?.lowercase(Locale.ROOT)
            if (uri.scheme.equals("https", ignoreCase = true) && host == "api.github.com" && (uri.port == -1 || uri.port == 443) && uri.userInfo == null) {
                return uri.toASCIIString()
            }
        }
        return null
    }

    /** 解析 GitHub 的 releases/latest 返回；字段缺失或异常直接给出可读错误。 */
    fun parseGithubRelease(json: String): GithubRelease {
        val root = try {
            JSONObject(requireText(json, 512 * 1024, "版本信息"))
        } catch (t: UpdateException) { throw t } catch (t: Throwable) { invalid("更新服务返回了无法识别的数据，请稍后重试") }
        if (root.has("message") && root.optString("tag_name").isBlank()) {
            invalid("更新服务返回错误：${root.optString("message").take(120)}")
        }
        val tag = root.optString("tag_name").trim()
        if (tag.isBlank() || tag.length > 80) invalid("更新服务返回的数据缺少有效版本号")
        val notes = root.optString("body", "").replace("\r\n", "\n").trim()
        val arr = root.optJSONArray("assets") ?: invalid("最新发布中没有安装包列表")
        val assets = mutableListOf<GithubAsset>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val name = o.optString("name").trim()
            if (name.isEmpty() || name.length > 160 || name.contains('/') || name.contains('\\')) continue
            val url = o.optString("browser_download_url").trim()
            if (url.isEmpty()) continue
            val size = o.optLong("size", -1L)
            val rawDigest = o.optString("digest", "")
            val sha = if (rawDigest.isBlank()) null else shaFromDigest(rawDigest)
            assets.add(GithubAsset(name, url, size, sha))
        }
        return GithubRelease(
            tag = tag,
            draft = root.optBoolean("draft", false),
            prerelease = root.optBoolean("prerelease", false),
            notes = notes.take(UpdateSpec.MAX_NOTES_CHARS),
            assets = assets,
        )
    }

    /** 解析 GitHub 资源分页（Link rel=next）中的单个 asset 条目。 */
    fun parseAssetPage(json: String): List<GithubAsset> {
        val root = try { org.json.JSONArray(requireText(json, 512 * 1024, "版本信息")) }
        catch (t: UpdateException) { throw t } catch (t: Throwable) { return emptyList() }
        val out = mutableListOf<GithubAsset>()
        for (i in 0 until root.length()) {
            val o = root.optJSONObject(i) ?: continue
            val name = o.optString("name").trim()
            val url = o.optString("browser_download_url").trim()
            if (name.isEmpty() || name.contains('/') || name.contains('\\') || url.isEmpty()) continue
            val sha = o.optString("digest", "").takeIf { it.isNotBlank() }?.let { shaFromDigest(it) }
            out.add(GithubAsset(name, url, o.optLong("size", -1L), sha))
        }
        return out
    }

    /** 读取随 Release 一起发布的更新清单，版本号、包名、大小和后缀都要核对。 */
    fun parseManifest(text: String): UpdateManifest {
        val root = try {
            JSONObject(requireText(text, UpdateSpec.MAX_METADATA_BYTES.toInt(), "更新清单"))
        } catch (t: UpdateException) { throw t } catch (t: Throwable) { invalid("更新清单格式异常，已取消更新") }
        if (root.optLong("schema", -1L) != UpdateSpec.SCHEMA.toLong()) invalid("更新清单版本不受支持，请稍后重试")
        val pkg = root.optString("package").trim()
        val code = root.optLong("versionCode", 0L)
        val name = root.optString("versionName").trim()
        val apk = root.optString("apk").trim()
        val sha = root.optString("sha256").trim().lowercase(Locale.ROOT)
        val size = root.optLong("size", 0L)
        if (pkg.isEmpty() || code <= 0L || code > 2_100_000_000L) invalid("更新清单的版本信息不完整")
        if (name.isEmpty() || name.length > 64 || name.any { it.isISOControl() }) invalid("更新清单的版本名称无效")
        if (apk.isEmpty() || !apk.endsWith(".apk") || apk == ".apk") invalid("更新清单未指明有效安装包")
        if (!HEX64.matches(sha)) invalid("更新清单缺少有效的 SHA-256，已取消更新")
        if (size <= 0L || size > UpdateSpec.MAX_APK_BYTES) invalid("更新清单的安装包大小超出允许范围")
        return UpdateManifest(pkg, code, name, apk, sha, size)
    }

    /**
     * 历史发布（在当前版本规则之前打的 tag：v0.7.0 与 v0.7.0-android.1..3）真实内置 versionCode 都是 1。
     * 只有这些旧 tag 才允许在缺 android-update.json 时回退（否则已装的旧 APK 永远看不到第一个新版本）；
     * 新版本缺清单一律拒绝，绝不能用 revision 数字反推 versionCode。
     */
    private fun legacyVersionCode(tag: String): Long? {
        val knownLegacy = setOf("v0.7.0", "v0.7.0-android.1", "v0.7.0-android.2", "v0.7.0-android.3")
        return if (tag in knownLegacy) 1L else null
    }

    private fun releaseFromManifest(raw: GithubRelease, m: UpdateManifest, expectedPackage: String): AndroidRelease {
        if (m.packageName != expectedPackage) invalid("更新包不属于当前应用，已拒绝更新")
        val asset = raw.assets.firstOrNull { it.name == m.apk } ?: invalid("更新清单指定的安装包不在该 Release 中")
        val url = trustedGithubUrl(asset.url, "安装包")
        if (asset.size != m.size) invalid("安装包大小与更新清单不一致，已取消更新")
        if (asset.sha256 != null && asset.sha256 != m.sha256) invalid("安装包摘要与更新清单不一致，已取消更新")
        return AndroidRelease(m.versionCode, m.versionName, raw.tag, url, m.sha256, m.size, raw.notes)
    }

    private fun releaseLegacy(raw: GithubRelease): AndroidRelease {
        val code = legacyVersionCode(raw.tag) ?: invalid("最新发布缺少版本清单，无法安全判断版本，已取消更新")
        val asset = raw.assets.firstOrNull { it.name == "DLHelper-android-arm64-debug.apk" || (it.name.startsWith("DLHelper-android-") && it.name.endsWith(".apk")) }
            ?: invalid("最新发布中没有找到适配安卓 arm64 的安装包")
        val url = trustedGithubUrl(asset.url, "安装包")
        if (asset.size <= 0L || asset.size > UpdateSpec.MAX_APK_BYTES) invalid("安装包大小异常，已取消更新")
        val sha = asset.sha256 ?: invalid("最新发布缺少安装包摘要，已取消更新")
        return AndroidRelease(code, raw.tag.removePrefix("v"), raw.tag, url, sha, asset.size, raw.notes)
    }

    /** 有清单时以清单为准；旧 Release 没有清单时回退到带摘要的正式 APK。 */
    fun resolve(
        raw: GithubRelease,
        manifestText: String?,
        currentVersionCode: Long,
        expectedPackage: String = UpdateSpec.EXPECTED_PACKAGE,
    ): UpdateCheckResult {
        val release = try {
            if (raw.draft || raw.prerelease) invalid("最新发布仍是预发布版本，暂不自动更新")
            if (manifestText != null) releaseFromManifest(raw, parseManifest(manifestText), expectedPackage)
            else releaseLegacy(raw)
        } catch (e: UpdateException) { return UpdateCheckResult.Failure(e.message ?: "更新信息校验失败") }
        if (release.versionCode <= currentVersionCode) {
            return UpdateCheckResult.UpToDate(release.versionName)
        }
        return UpdateCheckResult.Available(release)
    }
}