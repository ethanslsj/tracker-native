param(
    [switch]$Register,
    [string[]]$AllowedFolder = @(),
    [string]$EnvironmentPath = '',
    [string]$PythonExecutable = ''
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($EnvironmentPath)) {
    $EnvironmentPath = Join-Path $ProjectRoot '.venv'
}
$VenvPython = Join-Path (Join-Path $EnvironmentPath 'Scripts') 'python.exe'

if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
    if ([string]::IsNullOrWhiteSpace($PythonExecutable)) {
        $PythonExecutable = (Get-Command python -ErrorAction Stop).Source
    }
    & $PythonExecutable -m venv $EnvironmentPath
    if ($LASTEXITCODE -ne 0) { throw 'Python virtual environment creation failed.' }
}
$VenvPython = (Resolve-Path -LiteralPath $VenvPython).Path

& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
& $VenvPython -m pip install -e ($ProjectRoot + '[video]')
if ($LASTEXITCODE -ne 0) { throw 'Tracker Video MCP installation failed.' }

if ($Register) {
    if ($AllowedFolder.Count -eq 0) {
        throw 'Pass one or more existing folders with -AllowedFolder when registering the MCP.'
    }
    $ResolvedFolders = foreach ($Folder in $AllowedFolder) {
        $Resolved = (Resolve-Path -LiteralPath $Folder -ErrorAction Stop).Path
        if (-not (Test-Path -LiteralPath $Resolved -PathType Container)) {
            throw "Allowed path is not a folder: $Resolved"
        }
        $Resolved
    }
    $RootList = $ResolvedFolders -join [IO.Path]::PathSeparator
    codex mcp add tracker-video --env "TRACKER_MCP_ALLOWED_ROOTS=$RootList" -- $VenvPython -m tracker_mcp.server
    if ($LASTEXITCODE -ne 0) { throw 'Codex MCP registration failed. If tracker-video already exists, remove or rename that entry first.' }
    Write-Host 'Registered tracker-video. Restart or refresh Codex to load the new MCP server.'
} else {
    Write-Host "Installed Tracker Video MCP. Run with $VenvPython -m tracker_mcp.server"
    Write-Host 'To also register in Codex, rerun with -Register and explicit -AllowedFolder paths.'
}
