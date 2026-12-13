$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$json = & (Join-Path $root '.venv\Scripts\python.exe') -X utf8 (Join-Path $root 'backend\app\workbench.py')
if ($LASTEXITCODE -ne 0) { throw 'Workbench build failed. Check dependencies with setup.cmd.' }
$build = $json | ConvertFrom-Json
if (-not $build.ui_ready -or -not $build.build_id) { throw 'Invalid build identity.' }
return $build
