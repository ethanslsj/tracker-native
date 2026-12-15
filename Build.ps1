param(
    [string]$TrackerHome = "$env:ProgramFiles/Tracker",
    [string]$JdkHome = $env:JAVA_HOME
)
$ErrorActionPreference = 'Stop'
if (-not $JdkHome) { throw 'Set JAVA_HOME or pass -JdkHome pointing to a JDK 21 installation.' }
$trackerJar = Join-Path $TrackerHome 'tracker.jar'
if ((Get-FileHash -LiteralPath $trackerJar).Hash -ne '3B655F4370613AFA5C4224C8E2E435D21A1F1FDCC28274937890FEB90E1460D0') {
    throw 'This build requires the original Windows Tracker 6.3.5 tracker.jar.'
}
$lib = Join-Path $PSScriptRoot 'lib'
$build = Join-Path $PSScriptRoot 'build'
New-Item -ItemType Directory -Force -Path $lib,$build | Out-Null
$flatLaf = Join-Path $lib 'flatlaf.jar'
if (-not (Test-Path -LiteralPath $flatLaf)) {
    Invoke-WebRequest -UseBasicParsing 'https://repo.maven.apache.org/maven2/com/formdev/flatlaf/3.6.2/flatlaf-3.6.2.jar' -OutFile $flatLaf
}
if ((Get-FileHash -LiteralPath $flatLaf).Hash -ne '32C79DEE6D51341A3F8603598415841B4461FE535DE2C34BCC8EE40E91E72267') {
    throw 'FlatLaf checksum mismatch.'
}
$classes = Join-Path $build ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $classes | Out-Null
# Tracker declares a SwingJS field, but the Java-only distribution omits this browser API.
# Resolve the type only at compile time. Never package the declaration in the desktop jar.
$interfaces = Join-Path $build 'compile-only'
New-Item -ItemType Directory -Path $interfaces -Force | Out-Null
$declaration = Join-Path $interfaces 'JSUtilI.java'
Set-Content -LiteralPath $declaration -Value 'package swingjs.api; public interface JSUtilI {}' -Encoding ASCII
& (Join-Path $JdkHome 'bin/javac.exe') --release 21 -d $interfaces $declaration
if ($LASTEXITCODE -ne 0) { throw 'Compilation of the browser API declaration failed.' }
$sources = @(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src') -Recurse -File -Filter '*.java' | ForEach-Object FullName)
& (Join-Path $JdkHome 'bin/javac.exe') -encoding UTF-8 --release 21 -classpath "$trackerJar;$flatLaf;$interfaces" -d $classes @sources
if ($LASTEXITCODE -ne 0) { throw 'Tracker compilation failed.' }
$temporaryJar = "$classes.jar"
& (Join-Path $JdkHome 'bin/jar.exe') --create --file $temporaryJar -C $classes .
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
Move-Item -LiteralPath $temporaryJar -Destination (Join-Path $build 'tracker-enhancements.jar') -Force
