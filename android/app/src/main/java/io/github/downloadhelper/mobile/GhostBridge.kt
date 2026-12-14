package io.github.downloadhelper.mobile

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * 与 Ghost Downloader 的浏览器桥接通信（协议版本 2）。
 *
 * 为什么走这条路而不是系统分享：
 *   分享给 GD 只能传纯文本 URL，带不了请求头；而网盘直链里有几家（百度）
 *   不带 UA+Cookie 一律 403。桥接的 create_task 报文里有 headers 字段，
 *   能把取链时拿到的头一起交给 GD。
 *
 * 协议事实（取自 Ghost-Downloader-3 的 app/services/browser_service.py）：
 *   - MessageType: hello / hello_ack / pair_request / pair_result /
 *     create_task / create_task_result / task_snapshot
 *   - PROTOCOL_VERSION = 2；hello 必须带 protocolVersion=2 与 token
 *   - CANDIDATE_PORTS = 14370, 24370, 34370, 44370, 38370（从前往后试）
 *   - create_task: {type, requestId, source:"resource", draft,
 *                   payload:{url, filename, size, headers, supportsRange}}
 *   - create_task_result: {type, requestId, status: created|drafted|rejected, message}
 *
 * 未验证的部分（必须在界面上说清楚）：
 *   1. 安卓端是否同样监听这些端口（官方文档只说安卓能接收扩展推送，未给端口）。
 *   2. GD 在手机上监听的地址是 127.0.0.1 还是局域网地址。
 *   所以这里把「连不上」当成一等公民：每个候选端口都试，失败给出可读原因。
 */
object GhostBridge {

    private val PORTS = listOf(14370, 24370, 34370, 44370, 38370)
    private const val PROTOCOL_VERSION = 2

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(2, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }

    data class Result(val ok: Boolean, val message: String, val taskIds: List<String> = emptyList())

    /**
     * 把一批直链推给 GD。
     *
     * 每个直链是一份独立任务（网盘分享的多个文件不是一个多资源任务）。
     * draft=false：直接入队，不弹 GD 的确认窗——用户在本应用里已经勾选过了。
     */
    fun push(host: String, port: Int, token: String, items: List<LinkItem>): Result {
        val url = "ws://$host:$port"
        val done = CountDownLatch(1)
        var outcome = Result(false, "没有收到 Ghost Downloader 的回应")
        var pending = items.size
        var lastError = ""
        val taskIds = mutableListOf<String>()

        val listener = object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: okhttp3.Response) {
                // 第一步永远是 hello：不带 token 时 GD 会 error(unauthorized) 并断开。
                val hello = JSONObject()
                    .put("type", "hello")
                    .put("requestId", UUID.randomUUID().toString())
                    .put("protocolVersion", PROTOCOL_VERSION)
                    .put("token", token)
                    .put("extensionVersion", "1.0.0")
                    .put("installType", "app")
                webSocket.send(hello.toString())
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val msg = try { JSONObject(text) } catch (t: Throwable) { return }
                when (msg.optString("type")) {
                    "hello_ack" -> items.forEach { webSocket.send(createTaskPayload(it)) }
                    "error" -> {
                        // unauthorized / protocol_mismatch 都在这里：必须原样告诉用户，
                        // 因为这正是「Token 配错了」和「GD 太旧」两种可修复的情况。
                        lastError = msg.optString("message", "GD 返回错误")
                        webSocket.close(1000, null)
                        outcome = Result(false, lastError)
                        done.countDown()
                    }
                    "create_task_result" -> {
                        if (msg.optString("status") == "rejected") {
                            lastError = msg.optString("message", "GD 拒绝了任务")
                        } else {
                            val id = msg.optString("taskId")
                            if (id.isNotEmpty()) taskIds.add(id)
                        }
                        pending -= 1
                        if (pending <= 0) {
                            outcome = Result(lastError.isEmpty(), 
                                lastError.ifEmpty { "已提交 ${items.size} 个下载任务" },
                                taskIds)
                            done.countDown()
                        }
                    }
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: okhttp3.Response?) {
                outcome = Result(false, "连不上 Ghost Downloader：${t.message ?: t.javaClass.simpleName}")
                done.countDown()
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (pending > 0) {
                    outcome = Result(false, lastError.ifEmpty { "GD 主动断开了连接（code=$code）" })
                    done.countDown()
                }
            }
        }

        val request = Request.Builder().url(url).build()
        client.newWebSocket(request, listener)
        // 最多等 12 秒：连不上要尽快报错，而不是让界面一直转圈。
        if (!done.await(12, TimeUnit.SECONDS)) {
            return Result(false, "等待 Ghost Downloader 超时（$url）")
        }
        return outcome
    }

    private fun createTaskPayload(item: LinkItem): String {
        val headers = JSONObject()
        item.headers.forEach { (k, v) -> headers.put(k, v) }
        val payload = JSONObject()
            .put("url", item.url)
            .put("filename", item.name)
            .put("size", item.size)
            .put("headers", headers)
            .put("supportsRange", true)
        return JSONObject()
            .put("type", "create_task")
            .put("requestId", UUID.randomUUID().toString())
            .put("source", "resource")
            .put("title", item.name)
            .put("draft", false)
            .put("payload", payload)
            .toString()
    }

    /** 给界面显示用的端口列表文案，避免界面上硬编码一串数字。 */
    fun portsText(): String = PORTS.joinToString("/")

    /**
     * 带令牌的“测试连接”：发 hello 并等 hello_ack。
     * 光看端口通不通不够——GD 可能开着但令牌是旧的。拿到 hello_ack 才说明配对可用。
     * 与 push 共用同一套 client / 超时；任何不是 hello_ack 的回应都算失败并给出原因。
     */
    fun probe(host: String, port: Int, token: String): Result {
        val url = "ws://$host:$port"
        val done = CountDownLatch(1)
        var outcome = Result(false, "没有收到 Ghost Downloader 的回应")
        val request = Request.Builder().url(url).build()
        val listener = object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: okhttp3.Response) {
                val hello = JSONObject()
                    .put("type", "hello")
                    .put("requestId", UUID.randomUUID().toString())
                    .put("protocolVersion", PROTOCOL_VERSION)
                    .put("token", token)
                    .put("extensionVersion", "1.0.0")
                    .put("installType", "app")
                webSocket.send(hello.toString())
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val msg = try { JSONObject(text) } catch (t: Throwable) { return }
                when (msg.optString("type")) {
                    "hello_ack" -> {
                        outcome = Result(true, "已连接")
                        webSocket.close(1000, null)
                        done.countDown()
                    }
                    "error" -> {
                        outcome = Result(false, msg.optString("message", "GD 返回错误"))
                        webSocket.close(1000, null)
                        done.countDown()
                    }
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: okhttp3.Response?) {
                outcome = Result(false, "连不上 Ghost Downloader：${t.message ?: t.javaClass.simpleName}")
                done.countDown()
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                done.countDown()
            }
        }
        client.newWebSocket(request, listener)
        if (!done.await(6, TimeUnit.SECONDS)) {
            return Result(false, "等待 Ghost Downloader 回应超时（$url）")
        }
        return outcome
    }

    /** 逐个候选端口探测，第一个连上的就往下走。 */
    fun firstReachablePort(host: String): Int? = PORTS.firstOrNull { port ->
        try {
            java.net.Socket(host, port).use { true }
        } catch (t: Throwable) {
            false
        }
    }
}

/** 一条待推送的直链。 */
data class LinkItem(
    val url: String,
    val name: String,
    val size: Long,
    val headers: Map<String, String>,
)