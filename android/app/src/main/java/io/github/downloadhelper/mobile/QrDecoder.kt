package io.github.downloadhelper.mobile

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer

/**
 * 二维码解码：只依赖 zxing core（纯 Java），离线可用、不依赖 GMS。
 *
 * 与桌面端 qr.py 同样的思路：先试原图，再试缩小/放大/反色——
 * 手机截图里的二维码经常只有几十到几百像素，直接解可能失败。
 * 解码失败一律返回 null，绝不抛异常（调用方要能继续给用户可读原因）。
 */
object QrDecoder {
    private val HINTS: Map<DecodeHintType, Any> = mapOf(
        DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
        DecodeHintType.TRY_HARDER to java.lang.Boolean.TRUE,
        DecodeHintType.CHARACTER_SET to "UTF-8",
    )

    /** 从相机帧（Y 平面亮度）解一个二维码；没有就返回 null。 */
    fun decodeLuminance(luminance: ByteArray, width: Int, height: Int): String? {
        if (width <= 0 || height <= 0 || luminance.size < width * height) return null
        val data = IntArray(width * height)
        for (i in data.indices) {
            val y = luminance[i].toInt() and 0xFF
            data[i] = (0xFF shl 24) or (y shl 16) or (y shl 8) or y
        }
        return decodeRgb(data, width, height)
    }

    /** 从 Bitmap（相册/分享图片）解一个二维码。 */
    fun decodeBitmap(bitmap: Bitmap): String? {
        val w = bitmap.width
        val h = bitmap.height
        if (w <= 0 || h <= 0) return null
        val data = IntArray(w * h)
        bitmap.getPixels(data, 0, w, 0, 0, w, h)
        var found = decodeRgb(data, w, h)
        if (found != null) return found
        // 反色再试一次（深底浅码）
        for (i in data.indices) data[i] = data[i].inv() or (0xFF shl 24)
        found = decodeRgb(data, w, h)
        if (found != null) return found
        // 放大两倍再试（小图里的码）
        val big = Bitmap.createScaledBitmap(bitmap, w * 2, h * 2, false)
        val data2 = IntArray(w * 2 * h * 2)
        big.getPixels(data2, 0, w * 2, 0, 0, w * 2, h * 2)
        return decodeRgb(data2, w * 2, h * 2)
    }

    private fun decodeRgb(data: IntArray, width: Int, height: Int): String? {
        return try {
            val source = RGBLuminanceSource(width, height, data)
            val bitmap = BinaryBitmap(HybridBinarizer(source))
            val result = MultiFormatReader().apply { setHints(HINTS) }.decode(bitmap)
            result.text?.takeIf { it.isNotBlank() }
        } catch (t: Throwable) {
            null
        }
    }

    /** 把图片文件解码成 Bitmap（只读，不申请存储权限；相册走系统选择器给的 Uri）。 */
    fun decodeFile(path: String): Bitmap? {
        return try {
            // 大图先按 2 倍降采样，避免 OOM；二维码通常仍可解
            val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
            BitmapFactory.decodeFile(path, opts)
        } catch (t: Throwable) {
            null
        }
    }
}