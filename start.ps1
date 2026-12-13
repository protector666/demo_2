param([ValidateRange(1,65535)][int]$Port = 8000, [ValidateRange(100,1000000)][int]$SampleRows = 100000, [switch]$NoBrowser,
    [ValidateSet('server','mysql')][string]$RuntimeName = 'server')
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1" -ErrorAction Stop
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
Set-Location -LiteralPath $PSScriptRoot
$recordName = if ($RuntimeName -eq 'server') { 'server' } else { 'server-mysql' }
$managedRecord = Join-Path $PSScriptRoot ".runtime\$recordName.json"
$errorLogPath = ".runtime/$recordName-error.log"
$expectedDialect = if ($env:DATABASE_URL -like 'mysql*') { 'mysql' } else { 'sqlite' }
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Run .\setup.ps1 first to install dependencies and build the interface.'
}
$build = & (Join-Path $PSScriptRoot 'scripts\workbench.ps1')
$expectedVersion = $build.version
$address = "http://127.0.0.1:$Port"
$record = $null
if (Test-Path -LiteralPath $managedRecord) {
    $record = Get-Content -Raw -Encoding UTF8 -LiteralPath $managedRecord | ConvertFrom-Json
    if ($record.root -ne $PSScriptRoot -or ($record.profile -and $record.profile -ne $RuntimeName)) {
        throw 'The running service is not the recorded instance for this checkout and profile. Stop it in its original terminal before restarting.'
    }
}

function Assert-RecordedProcessIdentity($ownedRecord) {
    $alive = 0
    foreach ($entry in $ownedRecord.processes) {
        $owned = Get-Process -Id ([int]$entry.pid) -ErrorAction SilentlyContinue
        if (-not $owned) { continue }
        if ($owned.Path -ne $entry.executable -or $owned.StartTime.ToUniversalTime().Ticks -ne ([datetime]$entry.started_at).ToUniversalTime().Ticks) {
            throw 'Process identity changed; refusing to overwrite an ownership record for another process.'
        }
        $alive++
    }
    return $alive
}

# A profile owns one process set, even when a different requested port is free.
# Do not orphan its previous instance by replacing the profile's record.
if ($record -and $record.port -ne $Port) {
    try { $recordedHealth = Invoke-RestMethod "http://127.0.0.1:$($record.port)/api/health" -TimeoutSec 2 } catch { $recordedHealth = $null }
    if ($recordedHealth -and ($recordedHealth.service -ne 'pulselens' -or $recordedHealth.instance_id -ne $record.instance_id)) {
        throw 'The recorded profile port belongs to a different service instance; refusing to overwrite its ownership record.'
    }
    $recordedAlive = Assert-RecordedProcessIdentity $record
    if ($recordedHealth -or $recordedAlive -gt 0) {
        throw 'The profile is still running at another port. Stop that profile before changing -Port.'
    }
}
try { $existing = Invoke-RestMethod "$address/api/health" -TimeoutSec 2 } catch { $existing = $null }
if ($existing) {
    if ($existing.service -eq 'pulselens' -and $existing.status -eq 'ok') {
        if (-not (Test-Path -LiteralPath $managedRecord)) {
            throw 'A service is running without this checkout ownership record. Stop it in its original terminal, or choose another -Port.'
        }
        if ($record.root -ne $PSScriptRoot -or $record.port -ne $Port -or $record.instance_id -ne $existing.instance_id) {
            throw 'The running service is not the recorded instance for this checkout. Stop it in its original terminal before restarting.'
        }
        if ($existing.database -ne $expectedDialect) {
            throw 'The recorded service uses another database backend. Stop that profile before changing its connection.'
        }
        $null = Assert-RecordedProcessIdentity $record
        if ($existing.version -eq $expectedVersion -and $existing.build_id -eq $build.build_id) {
            Write-Host "PulseLens $expectedVersion is already running at $address."
            if (-not $NoBrowser) { Start-Process $address }
            return
        }
        Write-Host "Restarting the managed service for PulseLens $expectedVersion."
        & (Join-Path $PSScriptRoot 'stop.ps1') -RuntimeName $RuntimeName
        if (-not $?) { throw 'The previous service could not be stopped safely.' }
    } else {
        throw "Port $Port is already occupied. Choose another -Port."
    }
}
if (-not $existing -and $record -and $record.port -eq $Port -and (Assert-RecordedProcessIdentity $record) -gt 0) {
    throw 'The recorded profile still has an active process but is not healthy. Stop that profile before starting another instance.'
}
Push-Location -LiteralPath 'backend'
try {
    & $pythonPath -m app.cli import-local --limit $SampleRows --if-empty
    if ($LASTEXITCODE -ne 0) { throw 'Initial import failed. Check local source files or import through the API.' }
} finally { Pop-Location }
New-Item -ItemType Directory -Path '.runtime' -Force | Out-Null
$arguments = @('-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', "$Port")
$server = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput ".runtime/$recordName.log" -RedirectStandardError $errorLogPath
$ready = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    Start-Sleep -Milliseconds 350
    if ($server.HasExited) { throw "Server stopped. Read $errorLogPath." }
    try {
        $health = Invoke-RestMethod "$address/api/health" -TimeoutSec 2
        if ($health.status -eq 'ok' -and $health.service -eq 'pulselens' -and $health.version -eq $expectedVersion -and $health.build_id -eq $build.build_id -and $health.database -eq $expectedDialect) { $ready = $true; break }
    } catch { }
}
if (-not $ready) { throw "Server did not become ready. Read $errorLogPath." }
$ownedProcesses = @()
foreach ($ownedId in @([int]$health.process_id, $server.Id) | Select-Object -Unique) {
    $owned = Get-Process -Id $ownedId -ErrorAction SilentlyContinue
    if ($owned) {
        $ownedProcesses += @{ pid = $owned.Id; executable = $owned.Path; started_at = $owned.StartTime.ToUniversalTime().ToString('o') }
    }
}
@{ port = $Port; root = $PSScriptRoot; profile = $RuntimeName; instance_id = $health.instance_id; processes = $ownedProcesses } | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 $managedRecord
Write-Host "PulseLens is ready: $address"
Write-Host "API docs: /docs; stop: .\stop.ps1 -RuntimeName $RuntimeName"
if (-not $NoBrowser) { Start-Process $address }
