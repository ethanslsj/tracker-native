param([string]$Project, [switch]$Console)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$tracker = Join-Path $root 'runtime/tracker'
$python = Join-Path $root 'runtime/python/python.exe'
$ffmpeg = Join-Path $root 'runtime/ffmpeg'
if (-not (Test-Path -LiteralPath (Join-Path $root 'READY.txt'))) {
    throw 'Run Bootstrap.cmd first.'
}
$env:PATH = "$ffmpeg;$env:PATH"
$env:TRACKER_HOME = $tracker
$env:XUGGLE_HOME = Join-Path $tracker 'Xuggle'
$env:TRACKER_RELAUNCH = 'true'
$java = Get-ChildItem -LiteralPath $tracker -Directory -Filter '*.jre' | Select-Object -First 1
$app = Join-Path $root 'app'
$classpath = "$app/build/tracker-enhancements.jar;$app/lib/flatlaf.jar;$tracker/tracker.jar;$tracker/xuggle-xuggler-server-all.jar;$tracker/slf4j-api.jar"
$arguments = @('-Xmx3g', '-Dtracker.enhanced.noSplash=true',
    "-Dtracker.enhanced.home=$app", "-Dtracker.enhanced.backend=$app/backend",
    "-Dtracker.enhanced.python=$python", "-Dtracker.enhanced.ffmpeg=$ffmpeg/ffmpeg.exe",
    "-Dtracker.enhanced.ffprobe=$ffmpeg/ffprobe.exe", "-Dsun.awt.fontconfig=$tracker/fontconfig.properties",
    '-cp', $classpath, 'org.opensourcephysics.cabrillo.tracker.Tracker')
if ($Project) { $arguments += (Resolve-Path -LiteralPath $Project).Path.Replace('\', '/') }
if ($Console) { & (Join-Path $java.FullName 'bin/java.exe') @arguments }
else {
    $quoted = $arguments | ForEach-Object { '"' + $_ + '"' }
    Start-Process -FilePath (Join-Path $java.FullName 'bin/javaw.exe') -ArgumentList $quoted -WorkingDirectory $root -WindowStyle Normal
}
