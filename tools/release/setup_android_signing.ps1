# 在 Windows 本机生成 Android 固定发布签名并写入 GitHub Secrets。
#
# 用法（在仓库根目录、已登录 gh 的电脑上运行一次）：
#   pwsh -NoProfile -File tools/release/setup_android_signing.ps1
#
# 脚本做什么：
# 1. 用 keytool 生成新的固定签名密钥库，保存到仓库外（默认 ~/.dlhelper/android-release.jks）
#    —— 不会写进仓库，也不会提交到 Git。
# 2. 把四项签名材料通过 gh secret set 写入仓库 Actions Secrets。
# 3. 触发当前版本 tag 的 release 工作流，并提示你查看进度。
#
# 重要：这个密钥库是以后所有正式 Releases 的共同签名，丢了就无法再用同一签名更新。
# 请把密钥库文件、口令和 alias 保存在安全的地方（例如密码管理器）。
# 已有密钥库时加 -ReuseExisting，只上传已有签名材料，不重新生成。

param(
    [string]$Repo = "midor111/download-helper",
    [string]$KeyStorePath = (Join-Path $HOME ".dlhelper\android-release.jks"),
    [string]$Alias = "dlhelper-release",
    [string]$ValidityDays = "10000",
    [switch]$ReuseExisting
)

$ErrorActionPreference = "Stop"

$keytool = "C:\Program Files\Java\jdk-17\bin\keytool.exe"
if (-not (Test-Path -LiteralPath $keytool)) {
    $found = Get-Command keytool -ErrorAction SilentlyContinue
    if ($found) { $keytool = $found.Source } else { throw "找不到 keytool（需要 JDK 17）" }
}
$gh = Get-Command gh -ErrorAction SilentlyContinue
if (-not $gh) { throw "找不到 gh CLI，请先安装并运行 gh auth login" }
& gh auth status 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { throw "gh 未登录，请先运行 gh auth login" }

function New-RandomPassword {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$keyDir = Split-Path -Parent $KeyStorePath
if (-not (Test-Path -LiteralPath $keyDir)) { New-Item -ItemType Directory -Path $keyDir -Force | Out-Null }

if (Test-Path -LiteralPath $KeyStorePath) {
    if (-not $ReuseExisting) {
        throw "已存在密钥库：$KeyStorePath。请先妥善备份，或用 -ReuseExisting 复用已有密钥；不要重新生成覆盖它。"
    }
    Write-Host "复用已有密钥库：$KeyStorePath"
} else {
    $storePassword = New-RandomPassword
    $keyPassword = $storePassword
    $dname = "CN=DLHelper Android Release, OU=Mobile, O=DLHelper, L=Local, C=CN"
    & $keytool -genkeypair -noprompt -alias $Alias -keyalg RSA -keysize 4096 -validity $ValidityDays -storetype PKCS12 -keystore $KeyStorePath -storepass $storePassword -keypass $keyPassword -dname $dname 2>&1 | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "keytool 生成密钥失败" }
    $secretsFile = Join-Path $keyDir "android-release-secrets.json"
    [ordered]@{
        repo = $Repo
        keystorePath = $KeyStorePath
        alias = $Alias
        storePassword = $storePassword
        keyPassword = $keyPassword
        createdAt = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json | Set-Content -LiteralPath $secretsFile -Encoding UTF8
    Write-Host "已生成固定签名密钥库：$KeyStorePath"
    Write-Host "口令与 alias 已保存到（仅供你本机保管）：$secretsFile"
    Write-Host "请立即把密钥库和口令备份到密码管理器；它们不会也不可以提交到 GitHub。"
} 

if ($ReuseExisting) {
    $secretsFile = Join-Path $keyDir "android-release-secrets.json"
    if (-not (Test-Path -LiteralPath $secretsFile)) { throw "找不到口令文件：$secretsFile；无法复用已有密钥库上传" }
    $saved = Get-Content -LiteralPath $secretsFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $storePassword = [string]$saved.storePassword
    $keyPassword = [string]$saved.keyPassword
    if ($saved.alias) { $Alias = [string]$saved.alias }
}

if (-not (Test-Path -LiteralPath $KeyStorePath)) { throw "找不到密钥库：$KeyStorePath" }
# 上传前确认密钥库口令与 alias 真实可用，避免把错误材料写入 GitHub Secrets。
& $keytool -list -keystore $KeyStorePath -storepass $storePassword -alias $Alias 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { throw "密钥库口令或 alias 不正确：$KeyStorePath" }

$keystore64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($KeyStorePath))
$secrets = [ordered]@{
    DLHELPER_ANDROID_KEYSTORE_BASE64 = $keystore64
    DLHELPER_ANDROID_KEYSTORE_PASSWORD = $storePassword
    DLHELPER_ANDROID_KEY_ALIAS = $Alias
    DLHELPER_ANDROID_KEY_PASSWORD = $keyPassword
}
foreach ($name in $secrets.Keys) {
    $secrets[$name] | & gh secret set $name --repo $Repo
    if ($LASTEXITCODE -ne 0) { throw "写入 GitHub Secret 失败：$name" }
    Write-Host "已写入 Secret：$name"
}

$versionLine = & uv run python tools/release/android_version.py --tag
if ($LASTEXITCODE -ne 0 -or -not $versionLine) {
    $versionLine = & python tools/release/android_version.py --tag
}
if ($LASTEXITCODE -ne 0 -or -not $versionLine) { throw "无法读取当前发布 tag；请检查 Python 环境" }
$tag = $versionLine.Trim()
Write-Host "触发 release 工作流：$tag"
gh workflow run release.yml --repo $Repo --ref $tag
if ($LASTEXITCODE -ne 0) { throw "触发 release 工作流失败；请到 GitHub Actions 手动运行 release 工作流（ref 选 $tag）" }
Write-Host "已触发。查看进度：gh run list --repo $Repo --workflow release.yml --limit 3"
Write-Host "之后打新版本时按 android/README.md 递增版本规则即可；密钥不用再改。"
