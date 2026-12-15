param(
    [string]$PythonExecutable = $env:TRACKER_ENHANCED_PYTHON,
    [int]$Port = 8765,
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
$reviewUrl = "http://127.0.0.1:$Port/"
function Test-ReviewApp {
    try {
        $response = Invoke-WebRequest -Uri $reviewUrl -UseBasicParsing -TimeoutSec 2
        return $response.Content.Contains('<title>Tracker Motion Lab</title>')
    } catch { return $false }
}
if (-not (Test-ReviewApp)) {
    if ([string]::IsNullOrWhiteSpace($PythonExecutable)) {
        foreach ($relativePath in @('.venv/Scripts/pythonw.exe', '.venv/Scripts/python.exe',
                '../.venv/Scripts/pythonw.exe', '../.venv/Scripts/python.exe')) {
            $candidate = Join-Path $PSScriptRoot $relativePath
            if (Test-Path -LiteralPath $candidate -PathType Leaf) {
                $PythonExecutable = $candidate
                break
            }
        }
        if (-not $PythonExecutable) {
            throw 'No project virtual environment found. Run backend/setup.ps1 or pass -PythonExecutable.'
        }
    }
    if (-not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
        throw "Python not found: $PythonExecutable. Run setup.ps1 or pass -PythonExecutable."
    }
    $PythonExecutable = (Resolve-Path -LiteralPath $PythonExecutable).Path
    $reviewProcess = Start-Process -FilePath $PythonExecutable -ArgumentList @('-m', 'tracker_mcp.webapp', '--port', "$Port") -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
    $ready = $false
    for ($attempt = 0; $attempt -lt 25; $attempt++) {
        if (Test-ReviewApp) { $ready = $true; break }
        if ($reviewProcess.HasExited) { break }
        Start-Sleep -Milliseconds 200
    }
    if (-not $ready) { throw "Review app could not start on port $Port. Try another -Port." }
}
Write-Output "Tracker Motion Lab: $reviewUrl"
if (-not $NoBrowser) { Start-Process $reviewUrl }
