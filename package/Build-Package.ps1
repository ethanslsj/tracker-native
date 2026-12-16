param(
    [string]$PatchJar,
    [string]$TrackerHome = "$env:ProgramFiles/Tracker",
    [string]$Python = 'python',
    [string]$FFmpegHome,
    [switch]$RefreshManifest
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$archive = Join-Path $root 'Tracker-Enhanced-Windows-x64-Bootstrap.zip'
$run = Join-Path $root ('artifacts/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$stage = Join-Path $run 'Tracker-Enhanced'
New-Item -ItemType Directory -Path $run -Force | Out-Null
$arguments = @((Join-Path $root 'prepare_release.py'), '--destination', $stage, '--zip', $archive)
if ($RefreshManifest) { $arguments += '--refresh-manifest' }
& $Python @arguments
if ($LASTEXITCODE -ne 0) { throw 'Source Bootstrap packaging failed.' }
& $Python (Join-Path $root 'Audit-Package.py') $archive --bootstrap
if ($LASTEXITCODE -ne 0) { throw 'Bootstrap archive audit failed.' }
$checksum = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $root 'SHA256SUMS.txt') -Encoding ASCII -Value "$checksum  $([IO.Path]::GetFileName($archive))"
Write-Host "Online installer: $archive"

# The optional local build is kept separate from the release files.
if (-not $PatchJar) { return }
$patch = (Resolve-Path -LiteralPath $PatchJar).Path
$arguments = @((Join-Path $root 'assemble.py'), '--root', $stage, '--tracker-home', $TrackerHome,
    '--cache', (Join-Path $root 'cache'), '--patch-jar', $patch)
if ($FFmpegHome) { $arguments += @('--ffmpeg-home', $FFmpegHome) }
& $Python @arguments
if ($LASTEXITCODE -ne 0) { throw 'Portable assembly failed.' }
& (Join-Path $stage 'runtime/python/python.exe') (Join-Path $stage 'Make-Demo.py')
if ($LASTEXITCODE -ne 0) { throw 'Synthetic demo generation failed.' }
$hash = (Get-FileHash -LiteralPath $patch -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $stage 'PATCH-SHA256.txt') -Value $hash -Encoding ASCII
$localArchive = Join-Path $run 'Tracker-Enhanced-Windows-x64-Portable.zip'
& $Python (Join-Path $root 'prepare_release.py') --destination $stage --archive-existing --zip $localArchive
if ($LASTEXITCODE -ne 0) { throw 'Portable ZIP packaging failed.' }
& $Python (Join-Path $root 'Audit-Package.py') $localArchive
if ($LASTEXITCODE -ne 0) { throw 'Portable archive audit failed.' }
Write-Host "Local build: $localArchive"
