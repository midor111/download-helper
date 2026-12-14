package io.github.downloadhelper.mobile

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.provider.Settings
import android.view.Gravity
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * 扫码页：CameraX 预览 + 逐帧分析，ZXing 离线解码。
 *
 * 不依赖 GMS/ML Kit：国产无 GMS 机型也能用。
 * 命中后把二维码文本交给 MainActivity.handleRecognizedText()，由其自动解析。
 * 布局：相机预览铺满，顶部一条渐变遮罩放「返回 + 对准分享二维码」，底部一句提示；
 * 不整屏压暗，取景框之外也能看清。
 */
class ScanPage(private val a: MainActivity) {

    val root = FrameLayout(a).apply { setBackgroundColor(Color.BLACK) }
    private var previewView: PreviewView? = null
    private var provider: ProcessCameraProvider? = null
    private var analysisExecutor: ExecutorService = Executors.newSingleThreadExecutor()
    private var handedOff = false
    private var started = false
    private var denied = false

    private val permissionLauncher = a.registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) startCamera() else showDenied()
    }

    /** 进入页面时调用：有权限就开相机，没有就申请一次。可重复调用。 */
    fun onShown() {
        if (started) return
        started = true
        handedOff = false
        denied = false
        if (ContextCompat.checkSelfPermission(a, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    /** 离开页面/返回键时调用：释放相机与线程；可重复调用。 */
    fun release() {
        started = false
        try { provider?.unbindAll() } catch (t: Throwable) { /* 已释放 */ }
        provider = null
        try { analysisExecutor.shutdownNow() } catch (t: Throwable) { /* 已停 */ }
        analysisExecutor = Executors.newSingleThreadExecutor()
    }

    private fun topBar(): LinearLayout = LinearLayout(a).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        setPadding(a.dp(12), a.dp(10), a.dp(20), a.dp(10))
        layoutParams = FrameLayout.LayoutParams(MATCH, WRAP, Gravity.TOP)
    }

    private fun addTopBar(hint: String) {
        val bar = topBar()
        val back = FrameLayout(a).apply {
            background = a.ripple(null, 22, 0x33FFFFFF)
            layoutParams = LinearLayout.LayoutParams(a.dp(44), a.dp(44)).apply { marginEnd = a.dp(6) }
            isClickable = true
            setOnClickListener { a.leaveScan() }
        }
        back.addView(a.icon(R.drawable.ic_back, 24, Color.WHITE).apply {
            (layoutParams as LinearLayout.LayoutParams).gravity = Gravity.CENTER
        })
        bar.addView(back)
        bar.addView(a.textView(hint, 16f, Color.WHITE, 600, 0.01f), LinearLayout.LayoutParams(0, WRAP, 1f))
        root.addView(bar)
    }

    private fun bottomTip(): TextView = a.textView("把分享二维码放进画面，识别后自动解析", 13f, Color.WHITE, 500, 0.01f, Gravity.CENTER).apply {
        setPadding(a.dp(16), a.dp(10), a.dp(16), a.dp(10))
        background = a.rounded(0x99000000.toInt(), 16)
        layoutParams = FrameLayout.LayoutParams(MATCH, WRAP, Gravity.BOTTOM).apply {
            bottomMargin = a.dp(28); leftMargin = a.dp(24); rightMargin = a.dp(24)
        }
    }

    private fun startCamera() {
        root.removeAllViews()
        denied = false
        if (analysisExecutor.isShutdown) analysisExecutor = Executors.newSingleThreadExecutor()
        val pv = PreviewView(a).apply {
            layoutParams = FrameLayout.LayoutParams(MATCH, MATCH)
            scaleType = PreviewView.ScaleType.FILL_CENTER
        }
        previewView = pv
        root.addView(pv)
        addTopBar("对准分享二维码")
        root.addView(bottomTip())
        val future = ProcessCameraProvider.getInstance(a)
        future.addListener({
            if (!started) { try { future.get().unbindAll() } catch (t: Throwable) { /* 已释放 */ }; return@addListener }
            try {
                val cameraProvider = future.get()
                provider = cameraProvider
                val preview = Preview.Builder().build().also { it.setSurfaceProvider(pv.surfaceProvider) }
                val analysis = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    // 让 CameraX 按屏幕方向输出帧（旋转由系统完成，解码不用自己转）
                    .setOutputImageRotationEnabled(true)
                    .build()
                analysis.targetRotation = a.windowManager.defaultDisplay.rotation
                analysis.setAnalyzer(analysisExecutor) { image -> analyze(image) }
                cameraProvider.unbindAll()
                cameraProvider.bindToLifecycle(a, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            } catch (t: Throwable) {
                showMessage("无法打开相机：${t.message ?: t.javaClass.simpleName}")
            }
        }, ContextCompat.getMainExecutor(a))
    }

    private fun analyze(image: ImageProxy) {
        try {
            if (!handedOff) {
                val plane = image.planes.firstOrNull()
                if (plane != null) {
                    val buffer = plane.buffer
                    val bytes = ByteArray(buffer.remaining())
                    buffer.get(bytes)
                    val text = QrDecoder.decodeLuminance(bytes, image.width, image.height)
                    if (text != null) {
                        handedOff = true
                        a.runOnUiThread { a.handleRecognizedText(text, fromScan = true) }
                    }
                }
            }
        } catch (t: Throwable) {
            // 单帧异常忽略，下一帧继续
        } finally {
            image.close()
        }
    }

    private fun showDenied() {
        denied = true
        showMessage("需要相机权限才能扫码。可以重新授权，或到系统设置里开启；也可以改用「从相册识别」。")
    }

    private fun showMessage(msg: String) {
        root.removeAllViews()
        val mask = android.view.View(a).apply {
            setBackgroundColor(Color.BLACK)
            layoutParams = FrameLayout.LayoutParams(MATCH, MATCH)
        }
        root.addView(mask)
        addTopBar("扫二维码")
        val box = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(a.dp(28), a.dp(28), a.dp(28), a.dp(28))
            layoutParams = FrameLayout.LayoutParams(MATCH, MATCH)
        }
        box.addView(a.textView(msg, 15f, Color.WHITE, 500, 0.005f, Gravity.CENTER))
        if (denied) {
            val retry = a.pillButton("重新授权", R.drawable.ic_refresh, primary = true) {
                permissionLauncher.launch(Manifest.permission.CAMERA)
            }
            retry.root.layoutParams = LinearLayout.LayoutParams(a.dp(160), a.dp(PILL_HEIGHT_DP)).apply {
                gravity = Gravity.CENTER_HORIZONTAL; topMargin = a.dp(22)
            }
            box.addView(retry.root)
            val settings = a.textView("去系统设置开启相机", 14f, Palette.ACCENT_HI, 600, 0.01f, Gravity.CENTER).apply {
                isClickable = true
                setPadding(a.dp(16), a.dp(14), a.dp(16), a.dp(14))
                setOnClickListener {
                    try {
                        a.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", a.packageName, null)))
                    } catch (t: Throwable) { a.toast("打不开系统设置：${t.message ?: t.javaClass.simpleName}") }
                }
            }
            box.addView(settings)
        }
        root.addView(box)
    }
}