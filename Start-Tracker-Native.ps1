param(
    [string]$TrackerHome = "$env:ProgramFiles/Tracker",
    [string]$Python = $env:TRACKER_ENHANCED_PYTHON,
    [string]$Project,
    [switch]$Classic,
    [switch]$Console
)
$ErrorActionPreference = 'Stop'
$TrackerHome = (Resolve-Path -LiteralPath $TrackerHome).Path
$javaFolder = Get-ChildItem -LiteralPath $TrackerHome -Directory -Filter '*.jre' | Select-Object -First 1
if (-not $javaFolder) { throw 'Tracker bundled Java runtime is missing.' }
$patch = Join-Path $PSScriptRoot 'build/tracker-enhancements.jar'
if (-not (Test-Path -LiteralPath $patch)) { throw 'Run Build.ps1 first.' }
if ([string]::IsNullOrWhiteSpace($Python)) {
    $Python = 'python'
    foreach ($relativePath in @('backend/.venv/Scripts/python.exe', '.venv/Scripts/python.exe')) {
        $candidate = Join-Path $PSScriptRoot $relativePath
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $Python = $candidate
            break
        }
    }
} elseif (Test-Path -LiteralPath $Python -PathType Leaf) {
    $Python = (Resolve-Path -LiteralPath $Python).Path
}
$env:TRACKER_HOME = $TrackerHome
$env:XUGGLE_HOME = Join-Path $TrackerHome 'Xuggle'
$env:TRACKER_RELAUNCH = 'true'
$flat = Join-Path $PSScriptRoot 'lib/flatlaf.jar'
$cp = "$patch;$flat;$TrackerHome/tracker.jar;$TrackerHome/xuggle-xuggler-server-all.jar;$TrackerHome/slf4j-api.jar"
$jvmArguments = @('-Xmx3g', '-Dtracker.enhanced.noSplash=true', "-Dsun.awt.fontconfig=$TrackerHome/fontconfig.properties",
    "-Dtracker.enhanced.home=$PSScriptRoot", "-Dtracker.enhanced.python=$Python",
    "-Dtracker.enhanced.backend=$PSScriptRoot/backend",
    "-Dtracker.enhanced.classic=$($Classic.IsPresent.ToString().ToLowerInvariant())", '-cp', $cp,
    'org.opensourcephysics.cabrillo.tracker.Tracker')
if ($Project) { $jvmArguments += (Resolve-Path -LiteralPath $Project).Path.Replace('\', '/') }
$java = Join-Path $javaFolder.FullName 'bin/javaw.exe'
if ($Console) { & (Join-Path $javaFolder.FullName 'bin/java.exe') @jvmArguments }
else {
    $quoted = $jvmArguments | ForEach-Object { '"' + $_ + '"' }
    Start-Process -FilePath $java -ArgumentList $quoted -WindowStyle Normal -WorkingDirectory $PSScriptRoot
}
