param([string]$TrackerHome = "$env:ProgramFiles/Tracker", [string]$JdkHome)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$ready = Join-Path $root 'READY.txt'
if (Test-Path -LiteralPath $ready) { Remove-Item -LiteralPath $ready }
$manifest = Get-Content -Raw -LiteralPath (Join-Path $root 'downloads.json') | ConvertFrom-Json
$cache = Join-Path $root 'downloads'
New-Item -ItemType Directory -Path $cache -Force | Out-Null
function Get-VerifiedDownload($item) {
    $target = Join-Path $cache $item.filename
    if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -eq $item.sha256) { return $target }
    $temporary = "$target.download"
    Write-Host "Downloading $($item.filename)"
    Invoke-WebRequest -UseBasicParsing -Uri $item.url -OutFile $temporary
    if ((Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant() -ne $item.sha256) { throw "SHA-256 mismatch for $($item.filename)" }
    Move-Item -LiteralPath $temporary -Destination $target -Force
    return $target
}
if (-not (Test-Path -LiteralPath (Join-Path $TrackerHome 'tracker.jar'))) {
    $installer = Get-VerifiedDownload $manifest.tracker
    Write-Host 'Install official Tracker 6.3.5, then close its window to continue assembling the portable folder.'
    Start-Process -FilePath $installer -Verb RunAs -Wait
    if (-not (Test-Path -LiteralPath (Join-Path $TrackerHome 'tracker.jar'))) { throw 'Tracker was not installed in the expected folder. Run Bootstrap.ps1 -TrackerHome with your chosen installation folder.' }
}
$pythonFolder = Join-Path $root 'runtime/python'
$pythonArchive = Get-VerifiedDownload $manifest.python
Expand-Archive -LiteralPath $pythonArchive -DestinationPath $pythonFolder -Force
$arguments = @((Join-Path $root 'assemble.py'), '--root', $root, '--tracker-home', $TrackerHome, '--cache', $cache)
if ($JdkHome) { $arguments += @('--jdk-home', $JdkHome) }
& (Join-Path $pythonFolder 'python.exe') @arguments
if ($LASTEXITCODE -ne 0) { throw 'Assembly failed. Rerun Bootstrap.cmd to retry verified downloads.' }
if (-not (Test-Path -LiteralPath (Join-Path $root 'demo'))) {
    & (Join-Path $pythonFolder 'python.exe') (Join-Path $root 'Make-Demo.py')
    if ($LASTEXITCODE -ne 0) { throw 'Demo generation failed.' }
}
