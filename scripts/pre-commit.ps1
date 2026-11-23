# 拦下超过 20KB 的提交文件。
#
# 为什么是 20KB：agent 读文件是整份读进上下文的，
# 一个大文件会挤掉几十个有用的小文件（约 5000 token）。
#
# 豁免：图片、lockfile、构建产物、外部研究克隆 —— agent 不会整份读它们。

$ErrorActionPreference = "Stop"
$Limit = 20480

$skipPattern = @(
    "\.(png|jpg|jpeg|gif|webp|ico|svg|pdf)$",
    "\.lock$",
    "lock\.json$",
    "^(dist|build|\.venv|_research)/",
    "\.pyc$"
)

$staged = git diff --cached --name-only --diff-filter=ACM
if (-not $staged) { exit 0 }

$failed = @()

foreach ($f in $staged) {
    $norm = $f -replace "\\", "/"
    $skip = $false
    foreach ($p in $skipPattern) {
        if ($norm -match $p) { $skip = $true; break }
    }
    if ($skip) { continue }

    if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { continue }
    $size = (Get-Item -LiteralPath $f).Length
    if ($size -gt $Limit) {
        $kb = [math]::Round($size / 1024, 1)
        $failed += "  $f  ($kb KB)"
    }
}

if ($failed.Count -gt 0) {
    Write-Host ""
    Write-Host "提交被拦下：这些文件超过 20KB 上限" -ForegroundColor Red
    $failed | ForEach-Object { Write-Host $_ }
    Write-Host ""
    Write-Host "agent 每次都要整份读进上下文，太大就挤掉别的文件。"
    Write-Host "请按功能拆成几个文件，或把细节挪进 docs/ 并在注释里指过去。"
    Write-Host ""
    exit 1
}

exit 0