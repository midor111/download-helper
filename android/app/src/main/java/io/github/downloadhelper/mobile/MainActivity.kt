package io.github.downloadhelper.mobile

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.os.SystemClock
import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import androidx.appcompat.app.AppCompatActivity
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject

/** 主界面：收件台 / 队列 / 设置 + 文件选择、扫码、百度登录子页；下载交给 GD。 */
class MainActivity : AppCompatActivity() {

    internal val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var container: FrameLayout

    internal lateinit var home: HomePage
    private lateinit var picker: FilePickerPage
    private lateinit var queuePage: QueuePage
    internal lateinit var settingsPage: SettingsPage
    // 扫码 / 百度登录页（功能另见 MainFeatures.kt，避免本文件超 20KB）
    internal lateinit var scanPage: ScanPage
    internal lateinit var baiduLoginPage: BaiduLoginPage
    internal val baiduScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    internal val updateUi = UpdateUi()

    enum class GdState { CONNECTED, OFFLINE, UNCONFIGURED }
    var gdState: GdState = GdState.UNCONFIGURED
        private set
    var gdProbing: Boolean = false
        private set

    internal var page = PAGE_HOME
    private var booted = false
    private var lastBackAt = 0L
    internal val pickImageLauncher = registerForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.GetContent(),
    ) { uri -> if (uri != null) recognizePickedImage(uri) }

    // 解析结果（内存态）：当前分享与推送所需的上下文。
    private var currentUrl = ""
    private var currentPwd = ""
    private var currentTitle = ""
    private var currentNetdisk = ""

    // 上一次解析结果（旋转屏幕时保留）。
    private var pendingFiles: JSONObject? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        container = FrameLayout(this).apply {
            setBackgroundColor(Palette.BG)
            // 不用 fitsSystemWindows（会与 WindowInsetsCompat 的 updatePadding 双重留白）。
        }
        home = HomePage(this)
        picker = FilePickerPage(this)
        queuePage = QueuePage(this)
        settingsPage = SettingsPage(this)
        scanPage = ScanPage(this)
        baiduLoginPage = BaiduLoginPage(this)
        setContentView(container)
        applyEdgeToEdge(container)
        restore(savedInstanceState)
        showPage(page)
        restoreBaiduLogin()
        syncClipWatcher()
        handleSharedText(intent)
        // 先确认 Python 真起来了：这一步失败，后面所有动作都是噪声。
        scope.launch { reportPing() }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleSharedText(intent)
    }

    /** 系统返回：子页回首页；已在首页则连按两次退出。 */
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (page == PAGE_SCAN) { leaveScan(); return }
        if (page == PAGE_BAIDU_LOGIN) { leaveBaiduLogin(); return }
        if (page != PAGE_HOME) { showPage(PAGE_HOME); return }
        val now = SystemClock.elapsedRealtime()
        if (now - lastBackAt < 2000) { super.onBackPressed(); return }
        lastBackAt = now
        home.snack("再按一次退出", Tone.INFO)
    }

    // ———————————————————— 页面切换 ————————————————————

    fun showPage(target: Int) {
        page = target
        container.removeAllViews()
        if (target != PAGE_SCAN) scanPage.release()
        val view: View = when (target) {
            PAGE_QUEUE -> { queuePage.render(LocalStore.queue(this)); queuePage.root }
            PAGE_SETTINGS -> { settingsPage.onShown(); settingsPage.root }
            PAGE_BAIDU_LOGIN -> { baiduLoginPage.refresh(); baiduLoginPage.root }
            PAGE_SCAN -> scanPage.root
            PAGE_PICKER -> picker.root
            else -> home.root
        }
        container.addView(view, FrameLayout.LayoutParams(MATCH, MATCH))
        if (target == PAGE_SCAN) scanPage.onShown()
        if (target == PAGE_HOME) {
            home.renderRecent(LocalStore.recent(this))
            refreshConnChip()
        }
    }

    private fun refreshConnChip() {
        home.refreshConn()
    }

    private fun restore(state: Bundle?) {
        if (state == null) return
        page = state.getInt(KEY_PAGE, PAGE_HOME)
        home.urlInput.setText(state.getString(KEY_URL, ""))
        home.pwdInput.setText(state.getString(KEY_PWD, ""))
        currentUrl = state.getString(KEY_CURL, "")
        currentPwd = state.getString(KEY_CPWD, "")
        currentTitle = state.getString(KEY_TITLE, "")
        currentNetdisk = state.getString(KEY_NET, "")
        val savedFiles = state.getString(KEY_FILES, null)
        if (savedFiles != null) {
            try {
                val out = JSONObject(savedFiles)
                if (out.optBoolean("ok")) {
                    picker.bind(out, currentUrl, currentPwd)
                    booted = true
                }
            } catch (t: Throwable) { /* 恢复失败就回到首页空态 */ }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putInt(KEY_PAGE, page)
        outState.putString(KEY_URL, home.urlInput.text.toString())
        outState.putString(KEY_PWD, home.pwdInput.text.toString())
        outState.putString(KEY_CURL, currentUrl)
        outState.putString(KEY_CPWD, currentPwd)
        outState.putString(KEY_TITLE, currentTitle)
        outState.putString(KEY_NET, currentNetdisk)
        pendingFiles?.let { outState.putString(KEY_FILES, it.toString()) }
    }

    private fun handleSharedText(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        if (intent.type?.startsWith("image/") == true) {
            handleSharedImage(intent)
            return
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
        home.urlInput.setText(text)
        home.urlInput.setSelection(text.length)
        showPage(PAGE_HOME)
        home.snack("已从其他应用收到文本，点「解析」继续", Tone.INFO)
    }

    // ———————————————————— 首页动作 ————————————————————

    fun pasteFromClipboard() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = cm.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString().orEmpty()
        if (text.isBlank()) { home.snack("剪贴板是空的", Tone.WARN); return }
        home.urlInput.setText(text)
        home.urlInput.setSelection(text.length)
        home.snack("已从剪贴板粘贴", Tone.INFO)
    }

    fun startParse() {
        val raw = home.urlInput.text.toString().trim()
        if (raw.isEmpty()) { home.snack("先填分享链接", Tone.WARN); return }
        home.setParsing(true)
        home.snack("解析中…", Tone.INFO)
        scope.launch {
            val out: JSONObject = withContext(Dispatchers.IO) {
                val extracted = PythonBridge.extract(raw)
                val ex = JSONObject(extracted)
                if (!ex.optBoolean("ok")) return@withContext ex
                val shares = ex.optJSONArray("shares") ?: JSONArray()
                if (shares.length() == 0) {
                    return@withContext JSONObject().put("ok", false)
                        .put("error", "这段文字里没有认出网盘分享链接")
                }
                val s = shares.getJSONObject(0)
                val url = s.optString("url")
                val pwd = home.pwdInput.text.toString().trim().ifEmpty { s.optString("password") }
                val parsed = JSONObject(PythonBridge.parse(url, pwd))
                if (parsed.optBoolean("ok")) {
                    currentUrl = url
                    currentPwd = pwd
                    currentTitle = parsed.optString("title")
                    currentNetdisk = parsed.optString("netdisk")
                    val label = s.optString("netdisk_label").ifEmpty { netdiskLabel(currentNetdisk) }
                    parsed.put("label", label)
                    parsed.put("_url", url)
                    parsed.put("_pwd", pwd)
                    pendingFiles = parsed
                    LocalStore.remember(
                        this@MainActivity,
                        RecentItem(
                            url = url, netdisk = currentNetdisk, label = label,
                            title = currentTitle, fileCount = parsed.optJSONArray("files")?.length() ?: 0,
                            at = System.currentTimeMillis(),
                        ),
                    )
                }
                parsed
            }
            home.setParsing(false)
            if (!out.optBoolean("ok")) {
                home.snack(out.optString("error", "解析失败"), Tone.ERROR)
                return@launch
            }
            val files = out.optJSONArray("files") ?: JSONArray()
            picker.bind(out, currentUrl, currentPwd)
            booted = true
            showPage(PAGE_PICKER)
            if (files.length() == 0) {
                picker.bindEmpty()
                home.snack("这个分享里没有可下载的文件", Tone.WARN)
            }
        }
    }

    fun openRecent(item: RecentItem) {
        home.urlInput.setText(item.url)
        home.urlInput.setSelection(item.url.length)
        home.pwdInput.setText("")
        startParse()
    }

    // ———————————————————— 推送 ————————————————————

    fun pushSelected(url: String, pwd: String, selected: List<JSONObject>) {
        if (selected.isEmpty()) { home.snack("先勾选要下载的文件", Tone.WARN); return }
        home.snack("正在取直链…", Tone.INFO)
        scope.launch {
            val fids = JSONArray(selected.map { it.optString("fid") }).toString()
            val out = withContext(Dispatchers.IO) {
                JSONObject(PythonBridge.directLinks(url, pwd, fids))
            }
            if (!out.optBoolean("ok")) {
                failAll(selected, out.optString("error", "取直链失败"))
                return@launch
            }
            val links = out.optJSONArray("links") ?: JSONArray()
            if (links.length() == 0) { failAll(selected, "没有取到任何直链"); return@launch }
            val failDesc = HashMap<String, String>()
            out.optJSONArray("failed")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val f = arr.optJSONObject(i) ?: continue
                    failDesc[f.optString("fid")] = f.optString("error", "取直链失败")
                }
            }
            deliver(links, failDesc)
            // 取链失败的文件也要进队列写明原因。
            if (failDesc.isNotEmpty()) {
                val now = System.currentTimeMillis()
                val recs = selected.mapNotNull { f ->
                    val fid = f.optString("fid")
                    failDesc[fid]?.let { TaskRecord(0, f.optString("name"), "FAILED", it, now) }
                }
                LocalStore.appendQueue(this@MainActivity, recs)
            }
            // 结果回首页用底部确认条报告。
            showPage(PAGE_HOME)
        }
    }

    private suspend fun deliver(links: JSONArray, failDesc: Map<String, String>) {
        val items = mutableListOf<LinkItem>()
        for (i in 0 until links.length()) {
            val l = links.getJSONObject(i)
            val h = HashMap<String, String>()
            l.optJSONObject("extra_headers")?.let { obj -> obj.keys().forEach { k -> h[k] = obj.optString(k) } }
            items.add(LinkItem(url = l.optString("url"), name = l.optString("name"), size = l.optLong("size"), headers = h))
        }
        val host = BridgePrefs.host(this)
        val token = BridgePrefs.token(this)
        val port = BridgePrefs.port(this)

        if (token.isBlank()) {
            gdState = GdState.UNCONFIGURED
            recordAll(items, "FAILED", "未配置 GD：已改用系统分享，直链不能带请求头")
            home.snack("还没填 GD 配对令牌，已改用系统分享。带上令牌走桥接，才能把 UA/Cookie 一起交给 GD。", Tone.WARN)
            shareToGhost(items.map { it.url })
            return
        }
        val portToUse = port.takeIf { it > 0 } ?: withContext(Dispatchers.IO) { GhostBridge.firstReachablePort(host) }
        if (portToUse == null) {
            gdState = GdState.OFFLINE
            recordAll(items, "FAILED", "没找到 Ghost Downloader（端口都试过）：已改用系统分享")
            home.snack("没找到 Ghost Downloader，已改用系统分享。请确认 GD 正在运行，或在设置里检查地址。", Tone.WARN)
            shareToGhost(items.map { it.url })
            return
        }
        val res = withContext(Dispatchers.IO) { GhostBridge.push(host, portToUse, token, items) }
        if (res.ok) {
            gdState = GdState.CONNECTED
            recordAll(items, "SUBMITTED", "已交给 Ghost Downloader")
            home.snack("已交给 GD · ${res.message}（${friendlyTime(System.currentTimeMillis())}）", Tone.OK, action = "查看")
        } else {
            val needHeaders = items.count { it.headers.isNotEmpty() }
            val extra = if (needHeaders > 0) "。其中 $needHeaders 个文件需要请求头，改走分享后会 403" else ""
            gdState = GdState.OFFLINE
            recordAll(items, "FAILED", "桥接失败：${res.message}；已改用系统分享$extra")
            home.snack("桥接失败：${res.message}，已改用系统分享$extra", Tone.WARN)
            shareToGhost(items.map { it.url })
        }
        if (page == PAGE_HOME) home.renderRecent(LocalStore.recent(this))
    }

    private fun failAll(selected: List<JSONObject>, message: String) {
        val now = System.currentTimeMillis()
        LocalStore.appendQueue(this, selected.map { TaskRecord(0, it.optString("name"), "FAILED", message, now) })
        home.snack(message, Tone.ERROR, action = "查看")
    }

    private fun recordAll(items: List<LinkItem>, state: String, detail: String) {
        val now = System.currentTimeMillis()
        LocalStore.appendQueue(this, items.map { TaskRecord(0, it.name, state, detail, now) })
    }

    /**
     * 把直链交给 Ghost Downloader。
     * 用 ACTION_SEND 分享文本：GD 安卓端收到分享文本后会自动提取链接建任务。
     */
    private fun shareToGhost(urls: List<String>) {
        val text = urls.joinToString("\n")
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(android.content.ClipData.newPlainText("直链", text))
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
        }
        startActivity(Intent.createChooser(send, "用 Ghost Downloader 打开"))
    }

    // ———————————————————— 队列 / 设置 ————————————————————

    fun refreshQueue() {
        queuePage.render(LocalStore.queue(this))
    }

    fun openRecord(r: TaskRecord) {
        home.snack("这条是「${r.name}」的推送记录", Tone.INFO)
        showPage(PAGE_HOME)
    }

    /** 带令牌探测：hello→hello_ack 成功才算连上。 */
    fun testConnection(announce: Boolean = true) {
        if (gdProbing) return
        val token = BridgePrefs.token(this)
        if (token.isBlank()) {
            gdState = GdState.UNCONFIGURED
            settingsPage.refresh(); home.refreshConn()
            if (announce) toast("还没填配对令牌：下载会改用系统分享")
            return
        }
        gdProbing = true
        settingsPage.refresh()
        scope.launch {
            val host = BridgePrefs.host(this@MainActivity)
            val port = BridgePrefs.port(this@MainActivity)
            val portToUse = if (port > 0) port else withContext(Dispatchers.IO) { GhostBridge.firstReachablePort(host) }
            if (portToUse == null) {
                gdProbing = false
                gdState = GdState.OFFLINE
                settingsPage.refresh(); home.refreshConn()
                if (announce) toast("连不上 Ghost Downloader：确认它正在运行，或到设置里改地址")
                return@launch
            }
            val res = withContext(Dispatchers.IO) { GhostBridge.probe(host, portToUse, token) }
            gdProbing = false
            gdState = if (res.ok) GdState.CONNECTED else GdState.OFFLINE
            settingsPage.refresh(); home.refreshConn()
            if (announce) toast(if (res.ok) "已连上 Ghost Downloader，配对令牌有效" else "配对失败：${res.message}")
        }
    }

    fun onBridgeChanged() {
        gdState = if (BridgePrefs.token(this).isBlank()) GdState.UNCONFIGURED else gdState
        settingsPage.refresh(); home.refreshConn()
        picker.refreshWhere()
        if (BridgePrefs.token(this).isNotBlank()) testConnection(announce = true)
    }

    // ———————————————————— Python 就绪 ————————————————————

    /** 确认 Python 起来了；首次解压 stdlib 较慢，放到 IO 线程。 */
    private suspend fun reportPing() {
        val out = withContext(Dispatchers.IO) { JSONObject(PythonBridge.ping()) }
        if (out.optBoolean("ok")) {
            val disks = out.optJSONArray("netdisks")?.length() ?: 0
            home.snack("解析引擎已就绪 · 支持 $disks 个网盘", Tone.INFO)
            // Python 可能刚初始化完：再注入一次已保存的百度登录态，确保冷启动后取链真的带上。
            restoreBaiduLoginNow()
            if (BridgePrefs.token(this).isNotBlank()) testConnection(announce = false)
        } else {
            home.snack(out.optString("error", "Python 启动失败"), Tone.ERROR)
        }
    }

    fun toast(msg: String) {
        android.widget.Toast.makeText(this, msg, android.widget.Toast.LENGTH_SHORT).show()
    }

    override fun onResume() {
        super.onResume()
        // 剪贴板只在前台监听（Android 10+ 限制后台读剪贴板；也避免离开后还挂事件）。
        syncClipWatcher()
        settingsPage.onShown()
    }

    override fun onPause() {
        detachClipListener()
        super.onPause()
    }

    override fun onDestroy() {
        detachClipListener()
        try { scanPage.release() } catch (t: Throwable) { /* 尚未初始化 */ }
        updateUi.cancel()
        baiduScope.cancel()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        const val PAGE_HOME = 0
        const val PAGE_PICKER = 1
        const val PAGE_QUEUE = 2
        const val PAGE_SETTINGS = 3
        const val PAGE_SCAN = 4
        const val PAGE_BAIDU_LOGIN = 5
        private const val KEY_PAGE = "page"
        private const val KEY_URL = "url"
        private const val KEY_PWD = "pwd"
        private const val KEY_CURL = "curl"
        private const val KEY_CPWD = "cpwd"
        private const val KEY_TITLE = "title"
        private const val KEY_NET = "net"
        private const val KEY_FILES = "files"
    }
}
