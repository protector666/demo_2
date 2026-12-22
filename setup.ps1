param([string]$Python = 'python', [switch]$Locked)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue) -or -not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js and npm before setup.'
}
& node -e "const [a,b]=process.versions.node.split('.').map(Number);process.exit((a===20&&b>=19)||(a===22&&b>=12)||a>22 ? 0 : 1)"
if ($LASTEXITCODE -ne 0) { throw 'Node.js 20.19+ (20.x) or 22.12+ is required by Vite.' }
if (Test-Path -LiteralPath '.venv\Scripts\python.exe') { $Python = '.\.venv\Scripts\python.exe' }
& $Python -c "import sys;sys.exit(sys.version_info < (3,11))"
if ($LASTEXITCODE -ne 0) { throw 'Use Python 3.11 or later.' }
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
$venvPython = '.\.venv\Scripts\python.exe'
$requirements = @('-r', 'backend/requirements.txt')
if ($Locked) {
    & $venvPython -c "import sys, sysconfig; from pathlib import Path; sys.exit(not (sys.version_info[:2] == (3, 14) and sys.implementation.name == 'cpython' and sysconfig.get_platform() == 'win-amd64' and sys.prefix != sys.base_prefix and Path(sys.base_prefix, 'Lib/site-packages') not in map(Path, sys.path)))"
    if ($LASTEXITCODE -ne 0) { throw 'Locked setup requires isolated CPython 3.14 for Windows x64.' }
    $requirements = @('--only-binary=:all:', '--require-hashes', '-r', 'backend/requirements-win314.lock')
}
& $venvPython -m pip install --cache-dir '.cache/pip' @requirements
if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
if ($Locked) {
    & $venvPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Inconsistent Python dependencies.' }
}
Push-Location -LiteralPath 'frontend'
try {
    & npm.cmd ci --cache '../.cache/npm' --no-fund --no-audit
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
} finally { Pop-Location }
$build = & (Join-Path $PSScriptRoot 'scripts\workbench.ps1')
Write-Host "PulseLens $($build.version) ready. Run start.cmd."
