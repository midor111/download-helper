package io.github.downloadhelper.mobile

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import java.io.File
import java.security.MessageDigest
import java.util.Locale

/** 安装包与当前应用的兼容性核对，以及交给系统安装器的 Intent（不尝试静默安装）。 */
internal object UpdateInstaller {
    const val AUTHORITY = "io.github.downloadhelper.mobile.updates"

    fun samePackageAndSigning(expected: PackageInfo, verified: PackageInfo): Boolean {
        if (expected.packageName != verified.packageName) return false
        val expectedSigners = signingDigests(expected)
        val verifiedSigners = signingDigests(verified)
        return expectedSigners.isNotEmpty() && expectedSigners == verifiedSigners
    }

    @Suppress("DEPRECATION")
    private fun installedInfo(pm: PackageManager, packageName: String): PackageInfo =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            pm.getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        } else {
            // Android 8.x 不认识 GET_SIGNING_CERTIFICATES 标志；传它会让 PackageManager 返回 null/空签名。
            pm.getPackageInfo(packageName, PackageManager.GET_SIGNATURES)
        }

    fun canInstallSamePackage(context: Context, candidate: PackageInfo): Boolean {
        return samePackageAndSigning(installedInfo(context.packageManager, context.packageName), candidate)
    }

    private fun signingDigests(info: PackageInfo): Set<String> {
        val signatures: Array<Signature>? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            val infoSigning = info.signingInfo ?: return emptySet()
            if (infoSigning.hasMultipleSigners()) infoSigning.apkContentsSigners else infoSigning.signingCertificateHistory
        } else {
            @Suppress("DEPRECATION") val legacy = info.signatures
            legacy
        }
        return signatures.orEmpty().map { sig ->
            MessageDigest.getInstance("SHA-256").digest(sig.toByteArray()).joinToString("") { String.format(Locale.ROOT, "%02x", it.toInt() and 0xff) }
        }.toSet()
    }

    /** 文件须位于 FileProvider 配置的 updates 缓存目录；由系统展示安装/更新确认页。 */
    fun installIntent(context: Context, apk: File): Intent {
        val uri: Uri = FileProvider.getUriForFile(context, AUTHORITY, apk)
        return Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    /** 读取待安装 APK 的包信息；Android 8.x 必须用 GET_SIGNATURES，不能用 P+ 的 signing 标志。 */
    @Suppress("DEPRECATION")
    fun archiveInfo(context: Context, apk: File): PackageInfo? {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            PackageManager.GET_SIGNING_CERTIFICATES
        } else {
            PackageManager.GET_SIGNATURES
        }
        return context.packageManager.getPackageArchiveInfo(apk.absolutePath, flags)
    }

    fun canRequestPackageInstalls(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()

    fun installSettingsIntent(context: Context): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
}
