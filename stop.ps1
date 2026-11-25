param([ValidateSet('server','mysql')][string]$RuntimeName = 'server')
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1" -ErrorAction Stop
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
Set-Location -LiteralPath $PSScriptRoot
$recordName = if ($RuntimeName -eq 'server') { 'server' } else { 'server-mysql' }
$recordPath = Join-Path $PSScriptRoot ".runtime\$recordName.json"
if (-not (Test-Path -LiteralPath $recordPath)) { Write-Host 'No managed server record.'; return }
$record = Get-Content -Raw -Encoding UTF8 -LiteralPath $recordPath | ConvertFrom-Json
if ($record.root -ne $PSScriptRoot) { throw 'Server record belongs to a different checkout.' }
if ($record.profile -and $record.profile -ne $RuntimeName) { throw 'Server record belongs to a different profile.' }
try { $health = Invoke-RestMethod "http://127.0.0.1:$($record.port)/api/health" -TimeoutSec 2 } catch { $health = $null }
if ($health -and ($health.service -ne 'pulselens' -or $health.instance_id -ne $record.instance_id)) {
    throw 'The port now belongs to a different service instance; refusing to stop it.'
}
$ownedProcesses = @()
foreach ($entry in $record.processes) {
    $owned = Get-Process -Id ([int]$entry.pid) -ErrorAction SilentlyContinue
    if (-not $owned) { continue }
    if ($owned.Path -ne $entry.executable -or $owned.StartTime.ToUniversalTime().Ticks -ne ([datetime]$entry.started_at).ToUniversalTime().Ticks) {
        throw 'Process identity changed; refusing to stop an unrelated process.'
    }
    $ownedProcesses += $owned
}
# Verify the full process set before stopping any member.
foreach ($owned in $ownedProcesses) {
    try {
        Stop-Process -Id $owned.Id -ErrorAction Stop
    } catch {
        # Stopping the server can also exit its virtual-environment launcher
        # between Get-Process and Stop-Process. Only that absence is harmless.
        if ($_.FullyQualifiedErrorId -notlike 'NoProcessFoundForGivenId,*') { throw }
    }
}
Remove-Item -LiteralPath $recordPath
Write-Host 'PulseLens server stopped.'
