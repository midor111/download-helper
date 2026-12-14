plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "io.github.downloadhelper.mobile"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.downloadhelper.mobile"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"

        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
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
            install("pycryptodome")
        }
    }
    sourceSets {
        // 直接把仓库里的 src 挂进来：解析层只有一份，安卓与桌面共用（任务卡 C1）。
        // 注意 srcDir 的值是「Python 包根」：下面的 dlhelper/ 才是包本身。
        // 写成 ../src/dlhelper 会把包拆平，import dlhelper.mobile 就会失败。
        getByName("main") {
            // 相对路径会被解析成「相对 app 模块目录」（android/app），不是仓库根：
            // 指向仓库根的 ../src 实际会落到 android/src（不存在），结果是 app.imy
            // 变成空 zip —— 构建照样成功，装到手机上却 import 不到 dlhelper。
            // 所以按仓库根拼绝对路径，避免对路径的任何假设。
            setSrcDirs(listOf(rootProject.projectDir.parentFile.resolve("src").absolutePath))
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    // 与 Ghost Downloader 的浏览器桥接通信（WebSocket）。版本与 GD 自身依赖对齐。
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    // 扫码：CameraX 取帧 + ZXing core 纯 Java 解码。
    // 不用 ML Kit：那是 GMS 依赖，国产无 GMS 机型装上就用不了（用户真机就是此类）。
    val camerax = "1.4.2"
    implementation("androidx.camera:camera-core:$camerax")
    implementation("androidx.camera:camera-camera2:$camerax")
    implementation("androidx.camera:camera-lifecycle:$camerax")
    implementation("androidx.camera:camera-view:$camerax")
    implementation("com.google.zxing:core:3.5.3")
}
