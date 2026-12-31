# 构建安卓 debug APK。
#
# 为什么需要脚本：Android 构建依赖三个环境变量（JAVA_HOME / ANDROID_HOME /
# Gradle 路径），少一个就报「找不到 sdk」。把它们固定在一处，别人不必猜。
#
# 用法：
#   pwsh -File android/build_apk.ps1
# 产物：
#   android/app/build/outputs/apk/debug/app-debug.apk

$ErrorActionPreference = "Stop"

$Repo = Split-Path -Parent $PSScriptRoot
$env:JAVA_HOME = "C:\Program Files\Java\jdk-17"
$env:ANDROID_HOME = Join-Path $Repo "android-sdk"

$Gradle = Join-Path $Repo "build\gradle\gradle-8.13\bin\gradle.bat"
if (-not (Test-Path $Gradle)) {
    throw "找不到 Gradle：$Gradle（解压 gradle-8.13-bin.zip 到 build\gradle）"
}
if (-not (Test-Path $env:ANDROID_HOME)) {
    throw "找不到 Android SDK：$($env:ANDROID_HOME)（先跑 android/setup_sdk.ps1）"
}

# 旧增量缓存里的打包中间产物（packaged_manifests / compressed_assets / mergeDebugAssets）
# 会让 AndroidManifest 与部分未压缩资源带着几 MB 的 4K 对齐补零（实测 +3.4 MB）。每次构建前
# 清掉这些纯派生的 debug 中间目录与旧 APK，让 assembleDebug 重新合并/压缩/对齐，产物可复现。
$Intermediates = Join-Path $Repo "android\app\build\intermediates"
foreach ($Rel in @("compressed_assets\debug", "assets\debug", "packaged_manifests\debug", "packaged_manifests\debugAndroidTest")) {
    $Stale = Join-Path $Intermediates $Rel
    if (Test-Path -LiteralPath $Stale) { Remove-Item -LiteralPath $Stale -Recurse -Force }
}
$OldApk = Join-Path $Repo "android\app\build\outputs\apk\debug\app-debug.apk"
if (Test-Path -LiteralPath $OldApk) { Remove-Item -LiteralPath $OldApk -Force }

Push-Location (Join-Path $Repo "android")
try {
    & $Gradle --no-daemon --console=plain assembleDebug
    if ($LASTEXITCODE -ne 0) { throw "Gradle 构建失败（exit $LASTEXITCODE）" }
} finally {
    Pop-Location
}

$Apk = Join-Path $Repo "android\app\build\outputs\apk\debug\app-debug.apk"
if (-not (Test-Path $Apk)) { throw "构建结束但没有产物：$Apk" }

# 分发路径：README 指向的就是它。曾经它停在旧包，用户按文档装到的是旧界面
# （2026-12-14 真机截图实锤：按钮还是旧样式）。构建完就同步，两处保持同一份。
$Python = if ($env:DLHELPER_PYTHON) { $env:DLHELPER_PYTHON } elseif (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "python3" }
$VersionInfo = & $Python (Join-Path $Repo "tools/release/android_version.py")
if ($LASTEXITCODE -ne 0 -or -not $VersionInfo) { throw "无法读取安卓发布版本规则" }
$VersionName = ([regex]::Match($VersionInfo, "versionName=([^\s]+)")).Groups[1].Value
if (-not $VersionName) { throw "版本规则没有返回 versionName" }
$DistDir = Join-Path $Repo "dist-android"
$DistApk = Join-Path $DistDir "DLHelper-$VersionName-arm64.apk"
if (-not (Test-Path $DistDir)) { New-Item -ItemType Directory -Path $DistDir | Out-Null }
Copy-Item -LiteralPath $Apk -Destination $DistApk -Force

$Hash = (Get-FileHash -LiteralPath $Apk -Algorithm SHA256).Hash
$DistHash = (Get-FileHash -LiteralPath $DistApk -Algorithm SHA256).Hash
if ($Hash -ne $DistHash) { throw "分发 APK 与构建产物不一致：$DistApk" }
$Size = [math]::Round((Get-Item $Apk).Length / 1MB, 1)
Write-Host "OK  $Apk  ($Size MB)"
Write-Host "SYNC  $DistApk  (sha256 $Hash)"
Write-Host "提示：手机上请安装上面这个分发路径的包（或 build 目录里同一份）。"