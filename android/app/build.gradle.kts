plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

fun envValue(name: String): String = System.getenv(name)?.trim().orEmpty()

// 只有发布工作流提供密钥时才启用稳定签名；本地普通构建仍沿用既有 debug 签名。
val releaseStorePath = envValue("DLHELPER_ANDROID_KEYSTORE")
val releaseStorePassword = envValue("DLHELPER_ANDROID_KEYSTORE_PASSWORD")
val releaseKeyAlias = envValue("DLHELPER_ANDROID_KEY_ALIAS")
val releaseKeyPassword = envValue("DLHELPER_ANDROID_KEY_PASSWORD")
val useReleaseSigning = releaseStorePath.isNotEmpty() && releaseStorePassword.isNotEmpty() && releaseKeyAlias.isNotEmpty() && releaseKeyPassword.isNotEmpty()

// 单一事实源：tools/release/android_version.py 同时给 CI、Gradle 与测试提供版本码；
// 环境变量仅用于发布流水线显式覆盖，且必须与规则文件一致，不能悄悄漂移。
val versionRuleFile = rootProject.projectDir.parentFile.resolve("tools/release/android_version.py")
val isWindowsHost = System.getProperty("os.name").orEmpty().lowercase().contains("win")
val pythonForVersion = envValue("DLHELPER_PYTHON").ifEmpty { if (isWindowsHost) "python" else "python3" }
val plannedVersion = providers.exec {
    commandLine(pythonForVersion, versionRuleFile.absolutePath)
}.standardOutput.asText.get().trim()
fun parsePlanned(key: String): String = Regex("(?:^|\\s)" + key + "=([^\\s]+)").find(plannedVersion)?.groupValues?.get(1)
    ?: error("无法从 android_version.py 读取 $key：$plannedVersion")
val ruleVersionCode = parsePlanned("versionCode")
val ruleVersionName = parsePlanned("versionName")
val envVersionCode = envValue("DLHELPER_ANDROID_VERSION_CODE")
val envVersionName = envValue("DLHELPER_ANDROID_VERSION_NAME")
if (envVersionCode.isNotEmpty() && envVersionCode != ruleVersionCode) {
    error("DLHELPER_ANDROID_VERSION_CODE=$envVersionCode 与版本规则 $ruleVersionCode 不一致")
}
if (envVersionName.isNotEmpty() && envVersionName != ruleVersionName) {
    error("DLHELPER_ANDROID_VERSION_NAME=$envVersionName 与版本规则 $ruleVersionName 不一致")
}
val packagedVersionCode = ruleVersionCode.toInt()
val packagedVersionName = ruleVersionName

android {
    namespace = "io.github.downloadhelper.mobile"
    compileSdk = 35
    buildFeatures { buildConfig = true }

    defaultConfig {
        applicationId = "io.github.downloadhelper.mobile"
        minSdk = 26
        targetSdk = 35
        versionCode = packagedVersionCode
        versionName = packagedVersionName

        ndk { abiFilters += listOf("arm64-v8a") }
    }

    signingConfigs {
        if (useReleaseSigning) {
            create("releaseStable") {
                storeFile = file(releaseStorePath)
                storePassword = releaseStorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        getByName("debug") {
            if (useReleaseSigning) signingConfig = signingConfigs.getByName("releaseStable")
        }
        getByName("release") {
            isMinifyEnabled = false
            if (useReleaseSigning) signingConfig = signingConfigs.getByName("releaseStable")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}
chaquopy {
    defaultConfig {
        version = "3.12"

        // buildPython 不写死本机路径：默认 Chaquopy 会按 Python 版本去 PATH 里找
        // （Windows 上依次试 py -3.12 / py -3 / python）。写死绝对路径的后果是
        // 「换台机器或上 CI 就构建不了」，而且报错指向 Python 而不是路径配置。
        // 需要覆盖时用环境变量 CHAQUOPY_BUILD_PYTHON，不要改这一行。
        System.getenv("CHAQUOPY_BUILD_PYTHON")?.takeIf { it.isNotBlank() }?.let {
            buildPython(it)
        }
        pip {
            install("httpx")
            // pycryptodome 已由 shared/dlhelper/core/signing.py 纯 Python AES 取代（Windows/Android 共用）。
        }
    }
    sourceSets {
        // 解析层只有一份：移动后的 shared/dlhelper 同时服务 Android 与 Windows。
        // android/python/dlhelper/mobile.py 是 Kotlin↔Python JSON 桥入口。
        // Chaquopy 的 srcDirs 是「Python 包根」：目录下必须直接有 dlhelper/ 包。
        getByName("main") {
            // 相对路径会被解析成「相对 app 模块目录」（android/app），不是仓库根：
            // 不能写 ../src；按仓库根拼绝对路径，避免对路径的任何假设。
            setSrcDirs(listOf(
                rootProject.projectDir.parentFile.resolve("shared").absolutePath,
                rootProject.projectDir.parentFile.resolve("android/python").absolutePath,
            ))
        }
    }
}

// Chaquopy 生成的 .imy 含整套 CPython stdlib 与未用的传递依赖；生成后立即裁剪，
// 让 mergeDebugAssets 拷入的是裁剪过的归档（直接 gradle assembleDebug 与 build_apk.ps1 都生效）。
// 挂在各生成任务的 doLast 上：裁剪发生在该任务输出快照之前，后续 merge 一定看到裁剪后的文件。
// 脚本只保留从 Android 入口静态可达的模块，细节见 android/prune_python_assets.py。
val repoRootForPython = rootProject.projectDir.parentFile
val pruneScript = repoRootForPython.resolve("android/prune_python_assets.py")
fun pruneChaquopyStage(stage: String) {
    val proc = providers.exec {
        commandLine(pythonForVersion, pruneScript.absolutePath, repoRootForPython.absolutePath, stage)
        isIgnoreExitValue = true
    }
    val exit = proc.result.get().exitValue
    val out = proc.standardOutput.asText.get().trim()
    if (out.isNotEmpty()) logger.info(out)
    val err = proc.standardError.asText.get().trim()
    if (err.isNotEmpty()) logger.warn(err)
    if (exit != 0) error("裁剪 Chaquopy 资产失败（" + stage + "，exit " + exit.toString() + "）")
}
tasks.matching { it.name.startsWith("generate") && it.name.endsWith("PythonMiscAssets") }.configureEach {
    doLast { pruneChaquopyStage("misc") }
}
tasks.matching { it.name.startsWith("generate") && it.name.endsWith("PythonRequirementsAssets") }.configureEach {
    doLast { pruneChaquopyStage("requirements") }
}
tasks.matching { it.name.startsWith("generate") && it.name.endsWith("PythonBuildAssets") }.configureEach {
    doLast { pruneChaquopyStage("build") }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    // 页面是纯自绘 View；原先引入 appcompat/material 只为 AppCompatActivity + SwitchCompat + 主题，
    // 换成 ComponentActivity + 原生 Switch + 系统 Material 主题后，省掉整套 Material 资源与 dex 类。
    implementation("androidx.activity:activity:1.8.0")
    // activity 1.8.0 传递依赖 profileinstaller 1.3.0；显式保持 1.3.1（与去掉 appcompat 前解析到的版本一致）。
    implementation("androidx.profileinstaller:profileinstaller:1.3.1")
    // 原先由 appcompat 顺带把 collection 升到 1.1.0；去掉后显式保留 1.1.0，避免解析退回更旧的 1.0.0。
    implementation("androidx.collection:collection:1.1.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    // 与 Ghost Downloader 的浏览器桥接通信（WebSocket）。版本与 GD 自身依赖对齐。
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    // 扫码：CameraX 取帧 + ZXing core 纯 Java 解码。
    // 不用 ML Kit：那是 GMS 依赖，国产无 GMS 机型装上就用不了（用户真机就是此类）。
    val camerax = "1.4.2"
    implementation("androidx.camera:camera-core:$camerax")
    implementation("androidx.camera:camera-camera2:$camerax")
    implementation("androidx.camera:camera-lifecycle:$camerax")
    // camera-view 的 POM 声明了 appcompat，但它的类（PreviewView 等）不引用 AppCompat；
    // 已去掉 appcompat/material，这里排除以免把整套 AppCompat 又拖回来。
    implementation("androidx.camera:camera-view:$camerax") { exclude(group = "androidx.appcompat") }
    implementation("com.google.zxing:core:3.5.3")
}