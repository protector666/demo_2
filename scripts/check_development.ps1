# Run in a local worktree or a clean checkout. Does not start the production service.
param([switch]$Locked)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run setup.cmd first.' }
function Invoke-DevelopmentCheck([string]$Name, [string]$Program, [string[]]$Arguments) {
    Write-Host "== $Name =="
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Name failed (exit $LASTEXITCODE)." }
}
Push-Location -LiteralPath $root
try {
    $run = Join-Path $root ('.runtime\checks\' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $run | Out-Null
    Write-Host "Run folder $run"
    Invoke-DevelopmentCheck 'Python dependency consistency' $python @('-m','pip','check')
    $requirements = @('-m','pip','install','--disable-pip-version-check','--no-index','--dry-run','-r','backend/requirements.txt')
    if ($Locked) { $requirements += @('-c','backend/requirements-win314.lock') }
    Invoke-DevelopmentCheck 'Installed workbench requirements' $python $requirements
    Invoke-DevelopmentCheck 'Frontend dependency tree' 'npm.cmd' @('--prefix','frontend','ls','--depth=0')
    Invoke-DevelopmentCheck 'Backend and research' $python @('-X','utf8','-m','pytest','backend/tests','scripts/tests','research','-q','-rs','--tb=short','--junitxml',"$run\pytest.xml")
    Invoke-DevelopmentCheck 'Frontend tests' 'npm.cmd' @('--prefix','frontend','test')
    Invoke-DevelopmentCheck 'Launcher ownership' 'powershell.exe' @('-NoProfile','-ExecutionPolicy','Bypass','-File','scripts\tests\test_launcher.ps1','-Output',"$run\launcher.json")
    $build = & (Join-Path $PSScriptRoot 'workbench.ps1')
    Write-Host "Development checks passed. Build $($build.build_id)"
} finally {
    Pop-Location
}
