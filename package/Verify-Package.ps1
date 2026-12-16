param(
    [Parameter(Mandatory = $true)][string]$PackageRoot,
    [Parameter(Mandatory = $true)][string]$JdkHome
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $PackageRoot).Path
$work = Join-Path $PSScriptRoot ('validation/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$classes = Join-Path $work 'classes'
$profile = Join-Path $work 'profile'
New-Item -ItemType Directory -Path $classes,$profile -Force | Out-Null
$tracker = Join-Path $root 'runtime/tracker'
$app = Join-Path $root 'app'
$classpath = "$app/build/tracker-enhancements.jar;$app/lib/flatlaf.jar;$tracker/tracker.jar;$tracker/xuggle-xuggler-server-all.jar;$tracker/slf4j-api.jar"
& (Join-Path $JdkHome 'bin/javac.exe') -encoding UTF-8 --release 21 -classpath $classpath -d $classes (Join-Path $PSScriptRoot 'PortableSmoke.java')
if ($LASTEXITCODE -ne 0) { throw 'Portable smoke compilation failed.' }
if (-not (Test-Path -LiteralPath (Join-Path $root 'demo/synthetic-motion.trk'))) {
    & (Join-Path $root 'runtime/python/python.exe') (Join-Path $root 'Make-Demo.py')
    if ($LASTEXITCODE -ne 0) { throw 'Portable synthetic video generation failed.' }
}
& (Join-Path $root 'runtime/python/python.exe') (Join-Path $PSScriptRoot 'Verify-MCP.py')
if ($LASTEXITCODE -ne 0) { throw 'Portable MCP stdio verification failed.' }
$javaFolder = Get-ChildItem -LiteralPath $tracker -Directory -Filter '*.jre' | Select-Object -First 1
$savedLocal = $env:LOCALAPPDATA
$savedTracker = $env:TRACKER_HOME
$savedXuggle = $env:XUGGLE_HOME
$savedRelaunch = $env:TRACKER_RELAUNCH
try {
    $env:LOCALAPPDATA = $profile
    $env:TRACKER_HOME = $tracker
    $env:XUGGLE_HOME = Join-Path $tracker 'Xuggle'
    $env:TRACKER_RELAUNCH = 'true'
    $arguments = @('-Xmx1g', "-Duser.home=$profile", '-Dtracker.enhanced.noSplash=true',
        "-Dtracker.enhanced.home=$app", "-Dtracker.enhanced.backend=$app/backend",
        "-Dtracker.enhanced.python=$root/runtime/python/python.exe",
        "-Dtracker.enhanced.ffmpeg=$root/runtime/ffmpeg/ffmpeg.exe",
        "-Dtracker.enhanced.ffprobe=$root/runtime/ffmpeg/ffprobe.exe",
        '-cp', "$classes;$classpath", 'org.opensourcephysics.cabrillo.tracker.PortableSmoke',
        (Join-Path $root 'demo/synthetic-motion.trk'))
    & (Join-Path $javaFolder.FullName 'bin/java.exe') @arguments | Tee-Object -FilePath (Join-Path $work 'desktop-smoke.log')
    if ($LASTEXITCODE -ne 0) { throw 'Portable desktop smoke failed.' }
} finally {
    $env:LOCALAPPDATA = $savedLocal
    $env:TRACKER_HOME = $savedTracker
    $env:XUGGLE_HOME = $savedXuggle
    $env:TRACKER_RELAUNCH = $savedRelaunch
}
& (Join-Path $root 'runtime/ffmpeg/ffprobe.exe') -v error -show_entries stream=width,height,nb_frames -of json (Join-Path $root 'demo/synthetic-motion.avi') |
    Tee-Object -FilePath (Join-Path $work 'ffprobe.json')
if ($LASTEXITCODE -ne 0) { throw 'Portable FFprobe failed.' }
Write-Host "Package validation passed. Evidence: $work"
