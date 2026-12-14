package io.github.downloadhelper.mobile

import android.content.ClipboardManager
import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * MainActivity 的新增动作（扫码 / 相册识别 / 图片分享 / 百度登录 / 剪贴板监听）。
 *
 * 单独成文件的原因：MainActivity 已逼近 20KB 上限；这些动作只通过公开方法
 * 操作 MainActivity（showPage / handleRecognizedText / toast 等），不直接碰私有状态。
 */

/** 进入扫码页。 */
internal fun MainActivity.openScanner() {
    // showPage(PAGE_SCAN) 内部会调 scanPage.onShown()（权限检查 + 开相机），这里不重复触发。
    showPage(MainActivity.PAGE_SCAN)
}

/** 离开扫码页（返回键 / 命中二维码后）。 */
internal fun MainActivity.leaveScan() {
    scanPage.release()
    showPage(MainActivity.PAGE_HOME)
}

/** 相册选图：系统 Photo Picker / 文档选择器，不需要存储权限。 */
internal fun MainActivity.pickImageForQr() {
    try {
        pickImageLauncher.launch("image/" + "*")
    } catch (t: Throwable) {
        toast("没有可用的图片选择器：${t.message ?: t.javaClass.simpleName}")
    }
}

/** 打开百度账号页（整页，非模态）。 */
internal fun MainActivity.openBaiduLogin() {
    showPage(MainActivity.PAGE_BAIDU_LOGIN)
    baiduLoginPage.onShown()
}

internal fun MainActivity.leaveBaiduLogin() {
    showPage(MainActivity.PAGE_SETTINGS)
}

/** 异步验证 + 保存百度登录态；回调在主线程，detail 是可读说明（不含凭据）。 */
internal fun MainActivity.verifyAndSaveBaidu(bduss: String, stoken: String, done: (Boolean, String) -> Unit) {
    val ctx = this
    baiduScope.launch {
        val out = withContext(Dispatchers.IO) { JSONObject(PythonBridge.verifyBaiduLogin(bduss, stoken)) }
        if (!out.optBoolean("ok")) {
            done(false, out.optString("error", "登录态验证失败"))
            return@launch
        }
        // 以 Python 规范化后的值为准（整段 Cookie 也能拆干净），两边口径一致。
        val b = out.optString("bduss").ifBlank { bduss.trim() }
        val s = out.optString("stoken").ifBlank { stoken.trim() }
        val saved = SecurePrefs.save(ctx, b, s)
        if (!saved) {
            done(false, "登录态已验证，但写入加密存储失败（Keystore 不可用）")
            return@launch
        }
        withContext(Dispatchers.IO) { PythonBridge.applyBaiduLogin(b, s) }
        done(true, "登录态已保存并生效")
    }
}

/** 退出百度登录：清加密存储，并清掉 Python 进程里的登录态（否则本进程还会继续"已登录"）。 */
internal fun MainActivity.logoutBaidu() {
    val ctx = this
    SecurePrefs.clear(ctx)
    baiduScope.launch {
        withContext(Dispatchers.IO) { PythonBridge.clearBaiduLogin() }
        baiduLoginPage.refresh()
        if (page == MainActivity.PAGE_SETTINGS) settingsPage.refresh()
    }
}

/** 登录态变化后刷新相关界面。 */
internal fun MainActivity.onBaiduChanged() {
    baiduLoginPage.refresh()
    if (page == MainActivity.PAGE_SETTINGS) settingsPage.refresh()
}

/** 启动时把 Keystore 里保存的百度登录态注入 Python 进程（没有就清除）。 */
internal fun MainActivity.restoreBaiduLogin() {
    baiduScope.launch { restoreBaiduLoginNow() }
}

/** 挂起版本：Python 就绪（ping 成功）后再调一次，确保冷启动时登录态真的注入到位。 */
internal suspend fun MainActivity.restoreBaiduLoginNow() {
    val ctx = this
    withContext(Dispatchers.IO) {
        val b = SecurePrefs.loadBduss(ctx)
        val s = SecurePrefs.loadStoken(ctx)
        if (b.isNotBlank() && s.isNotBlank()) PythonBridge.applyBaiduLogin(b, s) else PythonBridge.clearBaiduLogin()
    }
}

/** 收到二维码/图片识别出的文本：能认出网盘链接就填回首页并提示解析。 */
internal fun MainActivity.handleRecognizedText(text: String, fromScan: Boolean = false) {
    if (fromScan) scanPage.release()
    val clean = text.trim()
    if (clean.isEmpty()) {
        toast("二维码里没有内容")
        showPage(MainActivity.PAGE_HOME)
        return
    }
    home.urlInput.setText(clean)
    home.urlInput.setSelection(clean.length)
    showPage(MainActivity.PAGE_HOME)
    home.snack("已识别分享内容，正在解析…", Tone.INFO)
    // 识别出内容后直接进入解析流程，不再让用户多点一次「解析」。
    startParse()
}

/** 处理其他应用分享进来的图片（ACTION_SEND，类型为 image 下任意）。 */
internal fun MainActivity.handleSharedImage(intent: android.content.Intent) {
    val uri = intent.getParcelableExtra<android.net.Uri>(android.content.Intent.EXTRA_STREAM)
    if (uri == null) { toast("分享的图片里没有可读内容"); return }
    val ctx = this
    scope.launch {
        val text: String? = withContext(Dispatchers.IO) {
            try { ImageRecognition.recognize(ctx, uri) } catch (t: Throwable) { null }
        }
        if (text.isNullOrBlank()) {
            home.snack("这张图片里没有识别到二维码。请确认分享的是带二维码的分享截图", Tone.WARN)
            showPage(MainActivity.PAGE_HOME)
        } else {
            home.snack("已从分享图片识别二维码，正在解析…", Tone.INFO)
            handleRecognizedText(text)
        }
    }
}

/** 根据开关状态挂载/卸载剪贴板监听（事件驱动，不轮询）。 */
internal fun MainActivity.syncClipWatcher() {
    if (ClipWatcher.isEnabled(this)) attachClipListener() else detachClipListener()
}
/** 剪贴板监听器单例（挂在 MainActivity.companion 上，按需 attach/detach）。 */
private var clipListener: ClipboardManager.OnPrimaryClipChangedListener? = null
private var clipTarget: MainActivity? = null

internal fun MainActivity.attachClipListener() {
    detachClipListener()
    val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    val l = ClipboardManager.OnPrimaryClipChangedListener {
        if (page != MainActivity.PAGE_HOME || !ClipWatcher.isEnabled(this)) return@OnPrimaryClipChangedListener
        val text = ClipWatcher.readText(this)
        if (!ClipWatcher.looksLikeShare(text)) return@OnPrimaryClipChangedListener
        if (home.urlInput.text.toString().trim() == text.trim()) return@OnPrimaryClipChangedListener
        home.urlInput.setText(text)
        home.urlInput.setSelection(text.length)
        home.snack("检测到剪贴板里的分享链接，点「解析」继续", Tone.INFO)
    }
    clipListener = l
    clipTarget = this
    try { cm.addPrimaryClipChangedListener(l) } catch (t: Throwable) { /* 个别 ROM 限制 */ }
}

internal fun MainActivity.detachClipListener() {
    val l = clipListener ?: return
    try {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.removePrimaryClipChangedListener(l)
    } catch (t: Throwable) { /* 已卸载 */ }
    clipListener = null
    clipTarget = null
}

/** 相册选到图后：后台离线解码二维码，命中就填回首页。 */
internal fun MainActivity.recognizePickedImage(uri: android.net.Uri) {
    val ctx = this
    home.snack("正在识别图片里的二维码…", Tone.INFO)
    scope.launch {
        val text = withContext(Dispatchers.IO) {
            try { ImageRecognition.recognize(ctx, uri) } catch (t: Throwable) { null }
        }
        if (text.isNullOrBlank()) {
            home.snack("这张图片里没有识别到二维码。请确认选的是带分享二维码的截图", Tone.WARN)
            showPage(MainActivity.PAGE_HOME)
        } else {
            home.snack("已从图片识别二维码，正在解析…", Tone.INFO)
            handleRecognizedText(text)
        }
    }
}
