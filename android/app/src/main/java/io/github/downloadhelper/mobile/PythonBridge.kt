package io.github.downloadhelper.mobile

import com.chaquo.python.PyObject
import com.chaquo.python.Python
import org.json.JSONObject

/**
 * Kotlin 与 Python 之间唯一的桥。
 *
 * 三层约定：
 *  1. Python 侧（dlhelper/mobile.py）每个函数都返回 JSON 字符串，
 *     且**永不抛异常**——异常在 Python 内被兜住并转成 {"ok":false,"error":...}。
 *     所以这里不需要 try/catch 去猜 Python 里发生了什么，但要为「Python 根本起不来」兜底。
 *  2. 所有调用都在后台线程（见 call()），因为解析要联网。
 *  3. 只暴露四个动作：ping / extract / parse / directLinks。
 */
object PythonBridge {

    private val module: PyObject by lazy { Python.getInstance().getModule("dlhelper.mobile") }

    /** 同步执行一次 Python 调用，返回 JSON。必须是后台线程。 */
    private fun call(name: String, vararg args: Any): String {
        return try {
            module.callAttr(name, *args).toString()
        } catch (t: Throwable) {
            // Python 运行时没起来（AAR 缺 ABI、pip 包缺失等）。
            // 这条必须原样透到界面，否则用户只会看到「什么都没发生」。
            JSONObject().put("ok", false)
                .put("error", "Python 运行时不可用：${t.message ?: t.javaClass.simpleName}")
                .toString()
        }
    }

    fun ping(): String = call("ping")
    fun extract(text: String): String = call("extract", text)
    fun parse(url: String, password: String): String = call("parse", url, password)
    fun directLinks(url: String, password: String, fidsJson: String): String =
        call("direct_links", url, password, fidsJson)

    // 百度登录态（进程内环境注入；持久化由 SecurePrefs 负责）
    fun applyBaiduLogin(bduss: String, stoken: String): String = call("apply_baidu_login", bduss, stoken)
    fun verifyBaiduLogin(bduss: String, stoken: String): String = call("verify_baidu_login", bduss, stoken)
    fun clearBaiduLogin(): String = call("clear_baidu_login")
    fun baiduLoginStatus(): String = call("baidu_login_status")
}