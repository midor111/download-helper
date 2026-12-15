$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$cache = Join-Path $env:USERPROFILE '.gradle/caches/modules-2/files-2.1'
$deps = Join-Path $PSScriptRoot 'jvm-test/deps'
$mainClasses = Join-Path $PSScriptRoot 'jvm-test/main'
$testClasses = Join-Path $PSScriptRoot 'jvm-test/test'
$kotlin = '2.0.21'
New-Item -ItemType Directory -Force -Path $deps | Out-Null
function Find-CachedJar([string]$groupPath, [string]$pattern) {
    $dir = Join-Path $cache $groupPath
    if (-not (Test-Path $dir)) { return $null }
    return Get-ChildItem $dir -Recurse -Filter $pattern -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch 'sources' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
function Ensure-Dep([string]$fileName, [string]$url, [string]$cachePath, [string]$pattern) {
    $dest = Join-Path $deps $fileName
    if (-not (Test-Path $dest)) {
        $found = if ($cachePath) { Find-CachedJar $cachePath $pattern } else { $null }
        if (-not $found) {
            $alt = Join-Path $PSScriptRoot ('../build/android-jvm-test/' + $fileName)
            if (Test-Path $alt) { $found = (Resolve-Path $alt).Path }
        }
        if (-not $found -and $url) {
            try { Invoke-WebRequest -Uri $url -OutFile $dest -TimeoutSec 30 -UseBasicParsing; $found = $dest } catch { }
        }
        if (-not $found) { Write-Host "缺少测试依赖：$fileName（离线 JVM 测试跳过；联网或先准备 Gradle 缓存即可）"; exit 3 }
        if ((Resolve-Path $found).Path -ne (Join-Path (Resolve-Path $deps).Path $fileName)) { Copy-Item $found $dest -Force }
    }
    return $dest
}
$compiler = Find-CachedJar "org.jetbrains.kotlin/kotlin-compiler-embeddable/$kotlin" 'kotlin-compiler-embeddable-*.jar'
$stdlib = Find-CachedJar "org.jetbrains.kotlin/kotlin-stdlib/$kotlin" 'kotlin-stdlib-*.jar'
$scriptRt = Find-CachedJar "org.jetbrains.kotlin/kotlin-script-runtime/$kotlin" 'kotlin-script-runtime-*.jar'
$reflect = Find-CachedJar 'org.jetbrains.kotlin/kotlin-reflect' 'kotlin-reflect-*.jar'
$coroutines = Find-CachedJar 'org.jetbrains.kotlinx/kotlinx-coroutines-core-jvm/1.8.1' 'kotlinx-coroutines-core-jvm-*.jar'
$trove = Find-CachedJar 'org.jetbrains.intellij.deps/trove4j' 'trove4j-*.jar'
$annotations = Find-CachedJar 'org.jetbrains/annotations' 'annotations-*.jar'
$okhttp = Find-CachedJar 'com.squareup.okhttp3/okhttp/4.12.0' 'okhttp-4.12.0.jar'
$okio = Find-CachedJar 'com.squareup.okio/okio-jvm' 'okio-jvm-*.jar'
$json = Ensure-Dep 'json-20160810.jar' 'https://repo1.maven.org/maven2/org/json/json/20160810/json-20160810.jar' 'org.json/json' 'json-*.jar'
$mock = Ensure-Dep 'mockwebserver-4.12.0.jar' 'https://repo1.maven.org/maven2/com/squareup/okhttp3/mockwebserver/4.12.0/mockwebserver-4.12.0.jar' 'com.squareup.okhttp3/mockwebserver' 'mockwebserver-*.jar'
$junit = Ensure-Dep 'junit-4.13.2.jar' 'https://repo1.maven.org/maven2/junit/junit/4.13.2/junit-4.13.2.jar' 'junit/junit' 'junit-*.jar'
$hamcrest = Ensure-Dep 'hamcrest-core-1.3.jar' 'https://repo1.maven.org/maven2/org/hamcrest/hamcrest-core/1.3/hamcrest-core-1.3.jar' 'org.hamcrest/hamcrest-core' 'hamcrest-core-*.jar'
foreach ($required in @(@($compiler,'kotlin-compiler-embeddable'),@($stdlib,'kotlin-stdlib'),@($scriptRt,'kotlin-script-runtime'),@($reflect,'kotlin-reflect'),@($coroutines,'kotlinx-coroutines'),@($trove,'trove4j'),@($annotations,'annotations'),@($okhttp,'okhttp'),@($okio,'okio'))) { if (-not $required[0]) { Write-Host "缺少本地 Gradle 缓存依赖：$($required[1])"; exit 3 } }
$androidJar = Join-Path $repo 'android-sdk/platforms/android-35/android.jar'
$cp = @($compiler,$stdlib,$scriptRt,$reflect,$coroutines,$trove,$annotations,$okhttp,$okio,$json,$mock,$junit,$hamcrest,$androidJar) -join ';'
$sources = @(
  'app/src/main/java/io/github/downloadhelper/mobile/UpdateCore.kt',
  'app/src/main/java/io/github/downloadhelper/mobile/UpdateHttp.kt',
  'app/src/main/java/io/github/downloadhelper/mobile/LocalRecords.kt',
  'app/src/main/java/io/github/downloadhelper/mobile/LocalTypes.kt'
)
if (Test-Path $mainClasses) { Remove-Item -Recurse -Force $mainClasses }
if (Test-Path $testClasses) { Remove-Item -Recurse -Force $testClasses }
New-Item -ItemType Directory -Force -Path $mainClasses,$testClasses | Out-Null
& java -cp $cp org.jetbrains.kotlin.cli.jvm.K2JVMCompiler -jvm-target 17 -no-stdlib -cp "$stdlib;$coroutines;$okhttp;$okio;$json;$androidJar" -d $mainClasses @($sources | ForEach-Object { Join-Path $PSScriptRoot $_ })
if ($LASTEXITCODE -ne 0) { throw 'Kotlin main compile failed' }
& java -cp $cp org.jetbrains.kotlin.cli.jvm.K2JVMCompiler -jvm-target 17 -no-stdlib "-Xfriend-paths=$mainClasses" -cp "$stdlib;$mainClasses;$okhttp;$okio;$json;$junit;$hamcrest;$androidJar;$mock" -d $testClasses @((Get-ChildItem (Join-Path $PSScriptRoot 'app/src/test/java/io/github/downloadhelper/mobile') -Filter '*.kt' | ForEach-Object FullName))
if ($LASTEXITCODE -ne 0) { throw 'Kotlin test compile failed' }
$runCp = @($stdlib,$coroutines,$mainClasses,$testClasses,$okhttp,$okio,$json,$junit,$hamcrest,$androidJar,$mock,$scriptRt) -join ';'
& java -cp $runCp org.junit.runner.JUnitCore io.github.downloadhelper.mobile.UpdateCoreTest io.github.downloadhelper.mobile.UpdateHttpTest io.github.downloadhelper.mobile.LocalRecordsTest
exit $LASTEXITCODE