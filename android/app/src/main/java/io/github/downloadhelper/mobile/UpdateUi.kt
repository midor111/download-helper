package io.github.downloadhelper.mobile

import android.content.ActivityNotFoundException
import android.content.pm.PackageInfo
import android.os.Build
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException

/** 设置页内的非模态更新卡片：检查 → 展示新版本 → 下载进度 → 安装授权/安装。 */
internal class UpdateCard(private val a: MainActivity) {
    val root: LinearLayout = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        background = a.rounded(Palette.SURFACE, 22, Palette.LINE_SOFT)
        elevation = a.dp(1).toFloat()
        setPadding(a.dp(20), a.dp(18), a.dp(20), a.dp(18))
        layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { bottomMargin = a.dp(14) }
    }
    private val title = a.textView("软件更新", 14.5f, Palette.INK, 700, 0.01f)
    private val summary = a.textView("", 13f, Palette.INK2, 400, 0.005f)
    private val notes = a.textView("", 12.5f, Palette.INK2, 400, 0.005f)
    private val progress = android.widget.ProgressBar(a, null, android.R.attr.progressBarStyleHorizontal).apply {
        isIndeterminate = true
        max = 100
        visibility = View.GONE
    }
    private val primary = a.pillButton("检查更新", R.drawable.ic_refresh, primary = true) { onPrimary() }
    private val secondary = a.pillButton("取消", R.drawable.ic_back, primary = false) { cancelDownload() }
    private val head = LinearLayout(a)
    private var state: State = State.IDLE
    private var release: AndroidRelease? = null
    private var downloadedApk: File? = null
    private var failureText: String? = null
    private var waitingInstallPermission = false

    private sealed class State {
        object IDLE : State()
        object Checking : State()
        object UpToDate : State()
        object Available : State()
        data class Downloading(val done: Long, val total: Long) : State()
        object Verifying : State()
        object Ready : State()
        object Installing : State()
        data class WaitingPermission(val detail: String) : State()
        object Incompatible : State()
        object Failed : State()
    }

    init {
        head.orientation = LinearLayout.HORIZONTAL
        head.gravity = Gravity.CENTER_VERTICAL
        head.addView(title, LinearLayout.LayoutParams(0, WRAP, 1f))
        root.addView(head)
        summary.setLineSpacing(1.25f, 1f)
        summary.layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(9) }
        root.addView(summary)
        notes.setLineSpacing(1.25f, 1f)
        notes.layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(8) }
        notes.visibility = View.GONE
        root.addView(notes)
        root.addView(progress, LinearLayout.LayoutParams(MATCH, a.dp(6)).apply { topMargin = a.dp(12) })
        val actions = LinearLayout(a).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            isBaselineAligned = false
            layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply { topMargin = a.dp(12) }
        }
        primary.root.tag = "updatePrimaryBtn"
        primary.root.layoutParams = LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f)
        secondary.root.tag = "updateCancelBtn"
        secondary.root.layoutParams = LinearLayout.LayoutParams(0, a.dp(PILL_HEIGHT_DP), 1f).apply { marginStart = a.dp(10) }
        actions.addView(primary.root)
        actions.addView(secondary.root)
        root.addView(actions)
        render()
    }

    fun onShown() {
        // 回到页面时先收拢后台协程已交付的结果（例如检查期间去了首页再回来），避免界面停在「检查中」。
        val (pendingCheck, pendingDownload) = a.updateSnapshot()
        if (state is State.Checking && pendingCheck != null) {
            when (pendingCheck) {
                is UpdateCheckResult.Available -> { release = pendingCheck.release; state = State.Available }
                is UpdateCheckResult.UpToDate -> { release = null; state = State.UpToDate }
                is UpdateCheckResult.Failure -> { failureText = pendingCheck.message; state = State.Failed }
            }
            render()
        }
        if (state is State.Downloading || state is State.Verifying) {
            pendingDownload?.let { (file, error) ->
                if (file != null) { downloadedApk = file; failureText = null; state = State.Ready }
                else if (error != null) { failureText = error; state = State.Failed }
                render()
            }
        }
        if (waitingInstallPermission) {
            waitingInstallPermission = false
            if (UpdateInstaller.canRequestPackageInstalls(a)) {
                val file = downloadedApk
                if (file != null) openInstaller(file) else { state = State.IDLE; render() }
            } else {
                state = State.WaitingPermission("尚未允许本应用安装更新。请到系统设置打开「允许来自此来源的应用」，返回后再点「去授权安装」。")
                render()
            }
        }
    }

    private fun currentVersionCode(): Long {
        val info: PackageInfo = a.packageManager.getPackageInfo(a.packageName, 0)
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode else @Suppress("DEPRECATION") info.versionCode.toLong()
    }

    private fun onPrimary() {
        when (state) {
            State.IDLE -> startCheck()
            State.UpToDate -> startCheck()
            State.Available -> startDownload()
            State.Ready -> openInstaller(downloadedApk ?: return)
            State.Incompatible -> { state = State.IDLE; failureText = null; render() }
            is State.WaitingPermission -> requestInstallPermission()
            is State.Downloading, is State.WaitingPermission, State.Verifying, State.Installing, State.Checking -> Unit
            State.Failed -> {
                if (downloadedApk != null) openInstaller(downloadedApk!!) else if (release != null) startDownload() else startCheck()
            }
        }
    }

    private fun startCheck() {
        if (state is State.Checking || state is State.Downloading || state is State.Verifying || state is State.Installing) return
        release = null
        downloadedApk = null
        failureText = null
        state = State.Checking
        render()
        a.updateCheck { result ->
            when (result) {
                is UpdateCheckResult.Available -> { release = result.release; state = State.Available }
                is UpdateCheckResult.UpToDate -> { release = null; state = State.UpToDate }
                is UpdateCheckResult.Failure -> { failureText = result.message; state = State.Failed }
            }
            render()
        }
    }

    private fun startDownload() {
        val target = release ?: return
        failureText = null
        state = State.Downloading(0L, target.sizeBytes)
        render()
        a.updateDownload(target,
            onProgress = { done, total ->
                if (state is State.Downloading) { state = State.Downloading(done, total); render() }
            },
            onFinished = { file, error ->
                if (file != null) {
                    downloadedApk = file
                    failureText = null
                    state = State.Ready
                } else {
                    failureText = error ?: "下载失败，请重试"
                    state = State.Failed
                }
                render()
            },
        )
    }

    private fun cancelDownload() {
        a.cancelUpdateDownload()
        failureText = null
        state = State.Available
        render()
    }

    private fun requestInstallPermission() {
        try {
            waitingInstallPermission = true
            a.startActivity(UpdateInstaller.installSettingsIntent(a))
        } catch (t: Throwable) {
            waitingInstallPermission = false
            state = State.WaitingPermission("无法打开安装授权页面，请到系统设置 → 应用 → DL Helper → 安装未知应用，允许后返回重试。")
            render()
        }
    }

    private fun openInstaller(file: File) {
        if (!file.isFile || file.length() <= 0L) {
            downloadedApk = null; failureText = "安装包已不存在，请重新下载"; state = State.Failed; render(); return
        }
        if (!UpdateInstaller.canRequestPackageInstalls(a)) {
            requestInstallPermission()
            return
        }
        var verified: PackageInfo? = null
        try {
            verified = UpdateInstaller.archiveInfo(a, file)
        } catch (t: Throwable) {
            failureText = "无法读取安装包信息：${t.message ?: "安装包可能已损坏"}"
        }
        if (verified == null) {
            if (failureText == null) failureText = "安装包无法解析，请重新下载"
            state = State.Failed; render(); return
        }
        val info = verified
        if (info.packageName != a.packageName) {
            state = State.Incompatible
            failureText = "下载的安装包不是 DL Helper（包名不一致），已拒绝安装。"
            render(); return
        }
        val newCode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode else @Suppress("DEPRECATION") info.versionCode.toLong()
        if (newCode <= currentVersionCode()) {
            state = State.Failed; failureText = "安装包版本不比当前版本新（可能是缓存或发布信息已变化），请重新检查更新。"; downloadedApk = null; render(); return
        }
        if (!UpdateInstaller.canInstallSamePackage(a, info)) {
            state = State.Incompatible
            failureText = UpdateSpec.SIGNATURE_MISMATCH
            render(); return
        }
        try {
            a.startActivity(UpdateInstaller.installIntent(a, file))
            state = State.Installing
            failureText = null
        } catch (e: ActivityNotFoundException) {
            state = State.Failed
            failureText = "系统没有可用的安装器。请允许本应用安装未知应用，或从系统文件管理器中打开下载的 APK。"
        } catch (t: Throwable) {
            state = State.Failed; failureText = "无法打开系统安装器：${t.message ?: t.javaClass.simpleName}"
        }
        render()
    }

    private fun render() {
        val r = release
        val s = state
        title.text = if (r != null && s !is State.UpToDate && s != State.Checking) "发现新版本 ${r.versionName}" else "软件更新"
        progress.visibility = if (s is State.Downloading) View.VISIBLE else View.GONE
        if (s is State.Downloading) {
            progress.isIndeterminate = s.done <= 0L
            if (!progress.isIndeterminate) progress.progress = ((s.done * 100L) / s.total.coerceAtLeast(1L)).toInt().coerceIn(0, 100)
        }
        summary.text = when (s) {
            State.IDLE -> "当前版本 ${BuildConfig.VERSION_NAME}（${BuildConfig.VERSION_CODE}）。检查 GitHub 正式发布，有新版本可直接下载安装。"
            State.Checking -> "正在检查更新…"
            State.UpToDate -> "已是最新版本（${BuildConfig.VERSION_NAME}）。"
            State.Available -> "将下载 ${r?.versionName ?: ""}（${humanSize(r?.sizeBytes ?: 0L)}），只从本项目的 GitHub 正式发布获取并校验。"
            is State.Downloading -> "正在下载：${((s.done * 100L) / s.total.coerceAtLeast(1L)).toInt().coerceIn(0, 100)}%  ·  ${humanSize(s.done)} / ${humanSize(s.total)}"
            State.Verifying -> "下载完成，正在校验…"
            State.Ready -> "下载并校验完成（${humanSize(downloadedApk?.length() ?: 0L)}）。点「安装更新」，在系统页面确认；部分手机还需允许 DL Helper 安装未知应用。"
            State.Installing -> "已交给系统安装器。请在系统页面确认更新；安装完成后再回来打开新版。"
            is State.WaitingPermission -> s.detail
            State.Incompatible -> failureText ?: UpdateSpec.SIGNATURE_MISMATCH
            State.Failed -> failureText ?: "更新失败，请重试"
        }
        summary.setTextColor(if (s is State.Failed || s is State.Incompatible) Palette.ERR else if (s is State.WaitingPermission) Palette.WARN else Palette.INK2)
        notes.visibility = if (r != null && r.notes.isNotBlank() && (s is State.Available || s is State.Downloading || s is State.Ready || s is State.Installing)) View.VISIBLE else View.GONE
        notes.text = r?.notes.orEmpty()
        val action: Triple<String, Int, Boolean> = when (s) {
            State.IDLE -> Triple("检查更新", R.drawable.ic_refresh, true)
            State.Checking -> Triple("检查中…", R.drawable.ic_refresh, false)
            State.UpToDate -> Triple("再次检查", R.drawable.ic_refresh, true)
            State.Available -> Triple("下载更新", R.drawable.ic_download, true)
            is State.Downloading -> Triple("下载中…", R.drawable.ic_download, false)
            State.Verifying -> Triple("校验中…", R.drawable.ic_download, false)
            State.Ready -> Triple("安装更新", R.drawable.ic_download, true)
            State.Installing -> Triple("重新打开安装器", R.drawable.ic_download, true)
            is State.WaitingPermission -> Triple("去授权安装", R.drawable.ic_settings, true)
            State.Incompatible -> Triple("重新检查", R.drawable.ic_refresh, true)
            State.Failed -> {
                when {
                    downloadedApk != null -> Triple("重试安装", R.drawable.ic_download, true)
                    r != null -> Triple("重试下载", R.drawable.ic_download, true)
                    else -> Triple("重试检查", R.drawable.ic_refresh, true)
                }
            }
        }
        val (label, icon, enabled) = action
        primary.label.text = label
        primary.root.alpha = if (enabled) 1f else 0.6f
        primary.root.isEnabled = enabled
        secondary.root.visibility = if (s is State.Downloading) View.VISIBLE else View.GONE
    }
}

internal class UpdateUi {
    private val http = UpdateHttp()
    private val lock = Any()
    private var checkJob: Job? = null
    private var downloadJob: Job? = null
    private var checkSeq = 0L
    private var downloadSeq = 0L
    private var latestCheck: UpdateCheckResult? = null
    private var latestDownload: Pair<File?, String?>? = null

    private fun versionCode(a: MainActivity): Long {
        val info = a.packageManager.getPackageInfo(a.packageName, 0)
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode else @Suppress("DEPRECATION") info.versionCode.toLong()
    }

    fun check(a: MainActivity, done: (UpdateCheckResult) -> Unit) {
        val job: Job
        val seq: Long
        synchronized(lock) {
            if (downloadJob?.isActive == true || checkJob?.isActive == true) return
            checkSeq += 1
            seq = checkSeq
            job = a.scope.launch {
                var result: UpdateCheckResult = UpdateCheckResult.Failure("检查更新已取消")
                try {
                    val current = withContext(Dispatchers.IO) { versionCode(a) }
                    result = withContext(Dispatchers.IO) { http.fetchLatest(current) }
                } catch (e: CancellationException) {
                    throw e
                } finally {
                    synchronized(lock) { if (checkSeq == seq) checkJob = null }
                }
                if (seq == checkSeq) {
                    latestCheck = result
                    done(result)
                }
            }
            checkJob = job
        }
    }

    fun download(a: MainActivity, release: AndroidRelease, onProgress: (Long, Long) -> Unit, finished: (File?, String?) -> Unit) {
        val job: Job
        val seq: Long
        synchronized(lock) {
            if (downloadJob?.isActive == true || checkJob?.isActive == true) return
            downloadSeq += 1
            seq = downloadSeq
            job = a.scope.launch {
                var outcome: Pair<File?, String?> = null to "下载更新失败，请重试"
                try {
                    val dir = File(a.applicationContext.cacheDir, "updates")
                    val file = withContext(Dispatchers.IO) {
                        http.downloadApk(release, dir) { done, total ->
                            if (seq == downloadSeq) {
                                try { a.runOnUiThread { if (seq == downloadSeq) onProgress(done, total) } }
                                catch (t: Throwable) { /* Activity 已销毁：下载仍在私有缓存完成，下次进入以快照恢复 */ }
                            }
                        }
                    }
                    outcome = file to null
                } catch (e: UpdateException) {
                    outcome = null to (e.message ?: "下载更新失败，请重试")
                } catch (e: IOException) {
                    outcome = null to "下载安装包失败：网络连接中断，请检查网络后重试"
                } catch (e: SecurityException) {
                    outcome = null to "无法写入更新缓存，请检查存储空间后重试"
                } catch (e: CancellationException) {
                    synchronized(lock) { if (downloadSeq == seq) downloadJob = null }
                    throw e
                } finally {
                    synchronized(lock) { if (downloadSeq == seq) downloadJob = null }
                }
                if (seq != downloadSeq) return@launch
                if (outcome.first != null) onProgress(outcome.first!!.length(), outcome.first!!.length())
                latestDownload = outcome
                finished(outcome.first, outcome.second)
            }
            downloadJob = job
        }
    }

    /** 进入设置页时取回已完成结果；期间切页不丢结果，也不重复触发检查。 */
    fun snapshot(): Pair<UpdateCheckResult?, Pair<File?, String?>?> = synchronized(lock) { latestCheck to latestDownload }

    /** 取消下载或检查：递增序列使旧协程的后续回调失效，再中断阻塞的 HTTP 调用。 */
    fun cancel() {
        val oldCheck: Job?
        val oldDownload: Job?
        synchronized(lock) {
            checkSeq += 1
            downloadSeq += 1
            oldCheck = checkJob
            oldDownload = downloadJob
            checkJob = null
            downloadJob = null
        }
        oldCheck?.cancel()
        oldDownload?.cancel()
        http.cancel()
    }
}

internal fun MainActivity.updateCheck(done: (UpdateCheckResult) -> Unit) = updateUi.check(this, done)

internal fun MainActivity.updateSnapshot(): Pair<UpdateCheckResult?, Pair<File?, String?>?> = updateUi.snapshot()

internal fun MainActivity.updateDownload(
    release: AndroidRelease,
    onProgress: (Long, Long) -> Unit,
    onFinished: (File?, String?) -> Unit,
) = updateUi.download(this, release, onProgress, onFinished)

internal fun MainActivity.cancelUpdateDownload() = updateUi.cancel()