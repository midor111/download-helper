package io.github.downloadhelper.mobile

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri

/**
 * 相册选图 / 其他应用分享图片 的二维码识别（离线，ZXing）。
 * 系统选择器给的 Uri 有临时读权限，不需要存储权限。
 * 识别失败返回 null，由调用方给出可读原因。
 */
object ImageRecognition {
    fun recognize(context: Context, uri: Uri): String? {
        return try {
            // 先按 2 倍降采样读，避免大图 OOM；不行再用原图
            val opts = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
            context.contentResolver.openInputStream(uri)?.use { android.graphics.BitmapFactory.decodeStream(it, null, opts) }
            if (opts.outWidth <= 0 || opts.outHeight <= 0) return null
            var sample = 1
            while (opts.outWidth / (sample * 2) >= 800 && opts.outHeight / (sample * 2) >= 800) sample *= 2
            val real = android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }
            val bmp: Bitmap? = context.contentResolver.openInputStream(uri)?.use {
                android.graphics.BitmapFactory.decodeStream(it, null, real)
            }
            if (bmp == null) null else QrDecoder.decodeBitmap(bmp)
        } catch (t: Throwable) {
            null
        }
    }
}