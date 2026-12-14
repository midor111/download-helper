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

Push-Location (Join-Path $Repo "android")
try {
    & $Gradle --no-daemon --console=plain assembleDebug
    if ($LASTEXITCODE -ne 0) { throw "Gradle 构建失败（exit $LASTEXITCODE）" }
} finally {
    Pop-Location
}

$Apk = Join-Path $Repo "android\app\build\outputs\apk\debug\app-debug.apk"
if (-not (Test-Path $Apk)) { throw "构建结束但没有产物：$Apk" }
$Size = [math]::Round((Get-Item $Apk).Length / 1MB, 1)
Write-Host "OK  $Apk  ($Size MB)"