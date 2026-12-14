package io.github.downloadhelper.mobile

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject

/**
 * 主界面。
 *
 * 刻意不偏离 Ghost Downloader 的「用 GD 下载」这个分工：
 * 本应用只做「分享链接 → 直链」，下载交给 GD 安卓版。
 * 所以这里没有下载进度、没有文件写入权限。
 *
 * 界面风格按明亮扁平：浅彩底 + 白实心卡片 + 细彩边，不做玻璃和模态框。
 */
class MainActivity : AppCompatActivity() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var urlInput: EditText
    private lateinit var pwdInput: EditText
    private lateinit var statusText: TextView
    private lateinit var fileList: LinearLayout
    private lateinit var actionButton: Button

    private var currentUrl = ""
    private var currentPwd = ""
    //: 勾选的文件 fid。默认全不选，避免误下（与桌面版同一约定）。
    private val selected = mutableMapOf<String, JSONObject>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildUi())
        handleSharedText(intent)
        // 先确认 Python 真起来了：这一步失败，后面所有动作都是噪声。
        scope.launch { reportPing() }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleSharedText(intent)
    }

    /** 从别的应用「分享文本到本应用」时，把链接直接填进输入框。 */
    private fun handleSharedText(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
        urlInput.setText(text)
        status("已从其他应用收到文本，点「解析」继续", Tone.INFO)
    }

    // ---------------------------------------------------------------- 界面

    internal fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun card(): LinearLayout {
        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.background = GradientDrawable().apply {
            setColor(Color.WHITE)
            cornerRadius = dp(16).toFloat()
            setStroke(dp(1), ContextCompat.getColor(this@MainActivity, R.color.card_border))
        }
        val pad = dp(16)
        box.setPadding(pad, pad, pad, pad)
        val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.bottomMargin = dp(12)
        box.layoutParams = lp
        return box
    }

    private fun label(text: String): TextView = TextView(this).apply {
        this.text = text
        setTextColor(ContextCompat.getColor(this@MainActivity, R.color.ink))
        textSize = 16f
        setPadding(0, 0, 0, dp(8))
    }

    private fun buildUi(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ContextCompat.getColor(this@MainActivity, R.color.page_bg))
            setPadding(dp(16), dp(24), dp(16), dp(24))
        }
        val scroll = ScrollView(this)
        val inner = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(inner)
        root.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        // 标题
        inner.addView(TextView(this).apply {
            text = "网盘直链 → Ghost Downloader"
            textSize = 20f
            setTextColor(ContextCompat.getColor(this@MainActivity, R.color.ink))
            setPadding(0, 0, 0, dp(4))
        })
        inner.addView(TextView(this).apply {
            text = "粘贴分享链接，解析出直链后推给 Ghost Downloader 下载"
            textSize = 13f
            setTextColor(ContextCompat.getColor(this@MainActivity, R.color.muted))
            setPadding(0, 0, 0, dp(16))
        })

        // 输入卡片
        val inputCard = card()
        inputCard.addView(label("分享链接"))
        urlInput = EditText(this).apply {
            hint = "https://pan.quark.cn/s/..."
            textSize = 15f
            setSingleLine(false)
            background = fill(Color.parseColor("#F4F6FB"), dp(10).toFloat())
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        inputCard.addView(urlInput)
        inputCard.addView(label("提取码（有就填）"))
        pwdInput = EditText(this).apply {
            hint = "可选"
            textSize = 15f
            setSingleLine(true)
            background = fill(Color.parseColor("#F4F6FB"), dp(10).toFloat())
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        inputCard.addView(pwdInput)
        val btnRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        btnRow.addView(secondaryButton("粘贴") { pasteFromClipboard() })
        btnRow.addView(secondaryButton("GD 设置") {
            showBridgeSettings {
                status(
                    if (BridgePrefs.isPaired(this)) "桥接已配置，直链会连 Ghost Downloader 推送" else "已保存（未填令牌，仍走系统分享）",
                    if (BridgePrefs.isPaired(this)) Tone.OK else Tone.WARN,
                )
            }
        })
        actionButton = primaryButton("解析") { startParse() }
        btnRow.addView(actionButton)
        inputCard.addView(btnRow, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(12) })
        inner.addView(inputCard)

        // 状态卡片
        val statusCard = card()
        statusCard.addView(TextView(this).apply { text = "状态"; textSize = 13f
            setTextColor(ContextCompat.getColor(this@MainActivity, R.color.muted)) })
        statusText = TextView(this).apply {
            text = "启动中…"
            textSize = 15f
            setTextColor(ContextCompat.getColor(this@MainActivity, R.color.ink))
            setPadding(0, dp(6), 0, 0)
        }
        statusCard.addView(statusText)
        inner.addView(statusCard)

        // 文件卡片
        val listCard = card()
        listCard.addView(label("文件"))
        fileList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        listCard.addView(fileList)
        inner.addView(listCard)

        return root
    }

    internal fun fill(color: Int, radius: Float): GradientDrawable = GradientDrawable().apply {
        setColor(color)
        cornerRadius = radius
    }

    private fun primaryButton(text: String, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text
            isAllCaps = false
            textSize = 15f
            setTextColor(Color.WHITE)
            background = fill(ContextCompat.getColor(this@MainActivity, R.color.accent), dp(10).toFloat())
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

    private fun secondaryButton(text: String, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text
            isAllCaps = false
            textSize = 15f
            setTextColor(ContextCompat.getColor(this@MainActivity, R.color.accent))
            background = fill(Color.WHITE, dp(10).toFloat()).apply {
                setStroke(dp(1), ContextCompat.getColor(this@MainActivity, R.color.accent))
            }
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.5f)
        }

    // ---------------------------------------------------------------- 动作

    private fun pasteFromClipboard() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = cm.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString().orEmpty()
        if (text.isBlank()) { status("剪贴板是空的", Tone.WARN); return }
        urlInput.setText(text)
        status("已从剪贴板粘贴", Tone.INFO)
    }

    private fun startParse() {
        val raw = urlInput.text.toString().trim()
        if (raw.isEmpty()) { status("先填分享链接", Tone.WARN); return }
        actionButton.isEnabled = false
        status("解析中…", Tone.INFO)
        fileList.removeAllViews()
        selected.clear()
        scope.launch {
            val out: JSONObject = withContext(Dispatchers.IO) {
                // 先识别：用户可能粘的是「我用夸克网盘给你分享了…」这种整段话
                val extracted = PythonBridge.extract(raw)
                val ex = JSONObject(extracted)
                if (!ex.optBoolean("ok")) {
                    return@withContext ex
                }
                val shares = ex.optJSONArray("shares") ?: JSONArray()
                if (shares.length() == 0) {
                    return@withContext JSONObject()
                        .put("ok", false)
                        .put("error", "这段文字里没有认出网盘分享链接")
                }
                val s = shares.getJSONObject(0)
                currentUrl = s.optString("url")
                currentPwd = pwdInput.text.toString().trim()
                    .ifEmpty { s.optString("password") }
                JSONObject(PythonBridge.parse(currentUrl, currentPwd))
            }
            actionButton.isEnabled = true
            renderParse(out)
        }
    }

    /**
     * 确认 Python 起来了。
     *
     * 必须放到 IO 线程：这里会触发 Chaquopy 的 initPython（解压 stdlib、
     * 加载 .imy），首次通常要几秒。在主线程做会让启动瞬间白屏/卡死——
     * 而它恰好是应用启动后第一个动作，所以这个位置尤其重要。
     */
    private suspend fun reportPing() {
        val out = withContext(Dispatchers.IO) { JSONObject(PythonBridge.ping()) }
        if (out.optBoolean("ok")) {
            val disks = out.optJSONArray("netdisks")?.length() ?: 0
            status("Python ${out.optString("python")} 就绪，已注册 $disks 个网盘", Tone.OK)
        } else {
            status(out.optString("error", "Python 启动失败"), Tone.ERROR)
        }
    }

    private fun renderParse(out: JSONObject) {
        if (!out.optBoolean("ok")) {
            status(out.optString("error", "解析失败"), Tone.ERROR)
            return
        }
        val files = out.optJSONArray("files") ?: JSONArray()
        val title = out.optString("title").ifEmpty { "（无标题分享）" }
        status("$title · ${files.length()} 个文件", Tone.OK)

        // 百度这类「直链带不了头」的网盘，必须在这里提前说清楚，
        // 而不是等用户点完才发现下不动（任务卡 C4）。
        val note = out.optString("note")
        if (note.isNotEmpty()) {
            fileList.addView(warningRow(note))
        }
        // 手机端的能力缺口（如百度大文件需登录转存）也必须提前显示。
        val limit = out.optString("limit")
        if (limit.isNotEmpty()) {
            fileList.addView(warningRow(limit))
        }

        val rows = mutableListOf<Pair<JSONObject, CheckBox>>()
        for (i in 0 until files.length()) {
            val f = files.getJSONObject(i)
            val row = fileRow(f) { checked ->
                if (checked) selected[f.optString("fid")] = f
                else selected.remove(f.optString("fid"))
            }
            rows.add(f to row.second)
            fileList.addView(row.first)
        }

        // 全选/清空：分享常常几十个文件，逐个点是劝退级体验。
        if (rows.size > 1) {
            val bar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            bar.addView(secondaryButton("全选") {
                selected.clear()
                rows.forEach { (f, cb) ->
                    cb.isChecked = true
                    selected[f.optString("fid")] = f
                }
            })
            bar.addView(secondaryButton("清空") {
                rows.forEach { (_, cb) -> cb.isChecked = false }
                selected.clear()
            })
            fileList.addView(bar)
        }
        fileList.addView(sendButton())
    }


    private fun sendButton(): Button = primaryButton("取直链并推给 Ghost Downloader") {
        if (selected.isEmpty()) { status("先勾选要下载的文件", Tone.WARN); return@primaryButton }
        status("正在取直链…", Tone.INFO)
        scope.launch {
            val fids = JSONArray(selected.keys.toList()).toString()
            val out = withContext(Dispatchers.IO) {
                JSONObject(PythonBridge.directLinks(currentUrl, currentPwd, fids))
            }
            if (!out.optBoolean("ok")) {
                status(out.optString("error", "取直链失败"), Tone.ERROR)
                return@launch
            }
            val links = out.optJSONArray("links") ?: JSONArray()
            if (links.length() == 0) { status("没有取到任何直链", Tone.ERROR); return@launch }

            // 组装成桥接任务。headers 一并带过去——这正是走桥接而不走分享的理由：
            // 百度这类直链必须带 UA+Cookie，纯文本分享传不了头。
            val items = mutableListOf<LinkItem>()
            for (i in 0 until links.length()) {
                val l = links.getJSONObject(i)
                val h = HashMap<String, String>()
                l.optJSONObject("extra_headers")?.let { obj ->
                    obj.keys().forEach { k -> h[k] = obj.optString(k) }
                }
                items.add(
                    LinkItem(
                        url = l.optString("url"),
                        name = l.optString("name"),
                        size = l.optLong("size"),
                        headers = h,
                    ),
                )
            }

            val host = BridgePrefs.host(this@MainActivity)
            val token = BridgePrefs.token(this@MainActivity)
            val port = BridgePrefs.port(this@MainActivity)

            if (token.isBlank()) {
                // 没配对过就别假装推送成功：直接用系统分享，并告诉用户怎么配上桥接。
                status(
                    "还没填 GD 配对令牌，已改用系统分享。带上令牌走桥接，才能把 UA/Cookie " +
                        "一起交给 GD（百度那种直链靠这个才下得动）。",
                    Tone.WARN,
                )
                shareToGhost(items.map { it.url })
                return@launch
            }

            val portToUse = port.takeIf { it > 0 }
                ?: withContext(Dispatchers.IO) { GhostBridge.firstReachablePort(host) }
            if (portToUse == null) {
                statusAcceptUnverified(
                    "在 ${portList} 上都没找到 Ghost Downloader。" +
                        "请确认 GD 已在后台运行；安卓端是否开放这些端口尚未在真机验证。",
                )
                shareToGhost(items.map { it.url })
                return@launch
            }

            val res = withContext(Dispatchers.IO) { GhostBridge.push(host, portToUse, token, items) }
            if (res.ok) {
                status("已推送给 Ghost Downloader：${res.message}", Tone.OK)
            } else {
                // 桥接失败要退回分享，但必须说清楚代价：需要请求头的文件会下不动。
                val needHeaders = items.count { it.headers.isNotEmpty() }
                val extra = if (needHeaders > 0) {
                    "。其中 $needHeaders 个文件需要请求头，改走分享后会 403"
                } else {
                    ""
                }
                statusAcceptUnverified("桥接失败：${res.message}，已改用系统分享$extra")
                shareToGhost(items.map { it.url })
            }
        }
    }

    /**
     * 把直链交给 Ghost Downloader。
     *
     * 用 ACTION_SEND 分享文本：GD 安卓端收到分享文本后会自动提取其中的链接建任务
     * （官方文档「接收分享」一节）。如果用户没装 GD，就会看到系统的选择器，
     * 这比静默失败诚实。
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

    // ---------------------------------------------------------------- 状态

    enum class Tone { OK, INFO, WARN, ERROR }

    /**
     * 状态必须跟着真实结果显示：颜色与文案一起变，不能只说「完成」。
     *
     * 文案里不许出现没有依据的成功字眼——桥接没验证就说没验证（见
     * [statusAcceptUnverified]），这是任务卡 C4 的硬要求。
     */
    private fun status(text: String, tone: Tone) {
        statusText.text = text
        statusText.setTextColor(
            ContextCompat.getColor(
                this,
                when (tone) {
                    Tone.OK -> R.color.ok
                    Tone.INFO -> R.color.muted
                    Tone.WARN -> R.color.warn
                    Tone.ERROR -> R.color.danger
                },
            ),
        )
    }

    /** 探测顺序的文案，来自 GhostBridge，避免界面上硬编码一串端口。 */
    private val portList: String
        get() = GhostBridge.portsText()

    /**
     * 「未在真机验证」的状态提示。
     *
     * 与 [status] 分开写，是为了让源码里一眼能看出哪些结论是实测的、
     * 哪些是照协议推的。任务卡 C4 要求不许把没验证过的推送说成成功。
     */
    private fun statusAcceptUnverified(text: String) {
        status("$text（此路径尚未在真机验证）", Tone.WARN)
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}