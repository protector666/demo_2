param([string]$Python = 'python')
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
& '.\.venv\Scripts\python.exe' -m pip install --cache-dir '.cache/pip' -r 'backend/requirements.txt'
if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
Push-Location -LiteralPath 'frontend'
try {
    & npm.cmd ci --cache '../.cache/npm' --no-fund --no-audit
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
} finally { Pop-Location }
$build = & (Join-Path $PSScriptRoot 'scripts\workbench.ps1')
Write-Host "PulseLens $($build.version) ready. Run start.cmd."
