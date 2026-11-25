param([string]$Output)
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1" -ErrorAction Stop
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not $Output) { $Output = Join-Path $projectRoot '.runtime\stop-profile-verification.json' }
$Output = [IO.Path]::GetFullPath($Output)
$originalLocation = Get-Location
$runtimeRoot = Join-Path $projectRoot '.runtime'
$fixtureRoot = Join-Path $runtimeRoot ('stop-profile-test-' + [guid]::NewGuid().ToString('N'))
$sourcePath = Join-Path $projectRoot 'stop.ps1'
$sourceHash = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant()
$caseResults = @()

# All three operations are mocked in this test process. Even a failed case
# cannot call the real process cmdlets or contact either running application.
function Invoke-RestMethod {
    param($Uri, $TimeoutSec)
    $global:PulseLensStopRestCalls += [string]$Uri
    return $global:PulseLensStopHealth[([uri]$Uri).Port]
}
function Get-Process {
    param([int]$Id, $ErrorAction)
    $global:PulseLensStopGetCalls += $Id
    return $global:PulseLensStopProcesses[$Id]
}
function Stop-Process {
    param([int]$Id, $ErrorAction)
    $global:PulseLensStopCalls += $Id
    if ($global:PulseLensStopAllowedIds -notcontains $Id) { throw 'Unexpected mocked stop request.' }
}

try {
    New-Item -ItemType Directory -Path (Join-Path $fixtureRoot '.runtime') -Force | Out-Null
    $copiedScript = Join-Path $fixtureRoot 'stop.ps1'
    Copy-Item -LiteralPath $sourcePath -Destination $copiedScript
    $serverRecordPath = Join-Path $fixtureRoot '.runtime\server.json'
    $mysqlRecordPath = Join-Path $fixtureRoot '.runtime\server-mysql.json'
    $started = [datetime]::SpecifyKind([datetime]'2026-11-15 00:00:00', [DateTimeKind]::Utc)
    $serverId = 2100000001
    $mysqlId = 2100000002
    $secondId = 2100000003
    $serverExecutable = Join-Path $fixtureRoot 'server-python.exe'
    $mysqlExecutable = Join-Path $fixtureRoot 'mysql-python.exe'

    foreach ($case in @('mysql_profile_only', 'default_profile_only', 'wrong_instance', 'wrong_checkout',
                         'wrong_executable', 'wrong_started_at', 'missing_record', 'other_service',
                         'wrong_profile', 'second_process_identity_changed', 'unhealthy_owned_profile', 'already_exited_profile')) {
        $server = @{root=$fixtureRoot; port=18499; instance_id='owned-sqlite-instance';
                    processes=@(@{pid=$serverId; executable=$serverExecutable; started_at=$started.ToString('o')})}
        $mysql = @{root=$fixtureRoot; port=18501; instance_id='owned-mysql-instance';
                   processes=@(@{pid=$mysqlId; executable=$mysqlExecutable; started_at=$started.ToString('o')})}
        $global:PulseLensStopCalls = @()
        $global:PulseLensStopGetCalls = @()
        $global:PulseLensStopRestCalls = @()
        $global:PulseLensStopAllowedIds = @()
        $global:PulseLensStopHealth = @{
            18499=@{service='pulselens'; instance_id='owned-sqlite-instance'}
            18501=@{service='pulselens'; instance_id='owned-mysql-instance'}
        }
        $global:PulseLensStopProcesses = @{
            $serverId=[PSCustomObject]@{Id=$serverId; Path=$serverExecutable; StartTime=$started}
            $mysqlId=[PSCustomObject]@{Id=$mysqlId; Path=$mysqlExecutable; StartTime=$started}
        }
        $profile = 'mysql'
        $expectedFailure = $null
        switch ($case) {
            'mysql_profile_only' { $global:PulseLensStopAllowedIds = @($mysqlId) }
            'default_profile_only' { $profile = 'server'; $global:PulseLensStopAllowedIds = @($serverId) }
            'wrong_instance' { $global:PulseLensStopHealth[18501].instance_id = 'another-instance'; $expectedFailure = '*different service instance*' }
            'wrong_checkout' { $mysql.root = Join-Path $runtimeRoot 'another-checkout'; $expectedFailure = '*different checkout*' }
            'wrong_executable' { $global:PulseLensStopProcesses[$mysqlId].Path = Join-Path $fixtureRoot 'unrelated.exe'; $expectedFailure = '*Process identity changed*' }
            'wrong_started_at' { $global:PulseLensStopProcesses[$mysqlId].StartTime = $started.AddSeconds(1); $expectedFailure = '*Process identity changed*' }
            'other_service' { $global:PulseLensStopHealth[18501].service = 'unrelated-service'; $expectedFailure = '*different service instance*' }
            'wrong_profile' { $mysql.profile='server'; $expectedFailure='*different profile*' }
            'second_process_identity_changed' {
                $mysql.processes += @{pid=$secondId; executable=$mysqlExecutable; started_at=$started.ToString('o')}
                $global:PulseLensStopProcesses[$secondId]=[PSCustomObject]@{Id=$secondId; Path=$mysqlExecutable; StartTime=$started.AddSeconds(1)}
                $expectedFailure='*Process identity changed*'
            }
            'unhealthy_owned_profile' { $global:PulseLensStopHealth[18501]=$null; $global:PulseLensStopAllowedIds=@($mysqlId) }
            'already_exited_profile' { $global:PulseLensStopHealth[18501]=$null; $global:PulseLensStopProcesses.Remove($mysqlId) }
        }
        [System.IO.File]::WriteAllText($serverRecordPath, ($server | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
        [System.IO.File]::WriteAllText($mysqlRecordPath, ($mysql | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
        if ($case -eq 'missing_record') { Remove-Item -LiteralPath $mysqlRecordPath }
        $selectedPath = if ($profile -eq 'mysql') { $mysqlRecordPath } else { $serverRecordPath }
        $otherPath = if ($profile -eq 'mysql') { $serverRecordPath } else { $mysqlRecordPath }
        $otherHash = (Get-FileHash -LiteralPath $otherPath -Algorithm SHA256).Hash
        $selectedHash = if (Test-Path -LiteralPath $selectedPath) { (Get-FileHash -LiteralPath $selectedPath -Algorithm SHA256).Hash } else { $null }
        $failure = $null
        try {
            if ($profile -eq 'server') { & $copiedScript } else { & $copiedScript -RuntimeName mysql }
        } catch { $failure = $_.Exception.Message }

        if ((Get-FileHash -LiteralPath $otherPath -Algorithm SHA256).Hash -ne $otherHash) { throw "Case $case modified the other profile's record." }
        if ($expectedFailure) {
            if (-not $failure -or $failure -notlike $expectedFailure) { throw "Case $case did not reject the correct ownership boundary: $failure" }
            if ($global:PulseLensStopCalls.Count -ne 0) { throw "Case $case attempted to stop a process." }
            if (-not (Test-Path -LiteralPath $selectedPath) -or (Get-FileHash -LiteralPath $selectedPath -Algorithm SHA256).Hash -ne $selectedHash) { throw "Case $case modified its rejected ownership record." }
            if ($case -in @('wrong_instance','wrong_checkout','other_service','wrong_profile') -and $global:PulseLensStopGetCalls.Count -ne 0) { throw "Case $case consulted processes before checking ownership." }
            $outcome = 'rejected_without_stop'
        } elseif ($case -eq 'missing_record') {
            if ($failure -or $global:PulseLensStopCalls.Count -ne 0 -or $global:PulseLensStopGetCalls.Count -ne 0 -or $global:PulseLensStopRestCalls.Count -ne 0) { throw 'Missing-record case must not contact a service or inspect/stop processes.' }
            if (Test-Path -LiteralPath $selectedPath) { throw 'Missing-record case unexpectedly created a record.' }
            $outcome = 'no_record_no_action'
        } else {
            $expectedId = if ($profile -eq 'mysql') { $mysqlId } else { $serverId }
            if ($failure) { throw "Case $case unexpectedly failed: $failure" }
            if ($case -eq 'already_exited_profile') {
                if ($global:PulseLensStopCalls.Count -ne 0) { throw 'An exited profile must not stop a different process.' }
            } elseif ($global:PulseLensStopCalls.Count -ne 1 -or $global:PulseLensStopCalls[0] -ne $expectedId) { throw "Case $case did not stop only its selected fake PID." }
            if (Test-Path -LiteralPath $selectedPath) { throw "Case $case did not remove only its selected profile record." }
            if ($global:PulseLensStopGetCalls.Count -ne 1 -or $global:PulseLensStopGetCalls[0] -ne $expectedId) { throw "Case $case inspected an unrelated process." }
            $outcome = 'selected_profile_only'
        }
        $caseResults += @{case=$case; status='passed'; outcome=$outcome; mock_stops=@($global:PulseLensStopCalls); other_record_unchanged=$true}
    }
    if ((Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sourceHash) { throw 'Production stop script changed during the isolated test.' }
    $result = @{status='passed'; scope='isolated stop RuntimeName ownership regression'; cases=$caseResults;
                stop_script_sha256=$sourceHash; real_processes_stopped=0; real_http_requests=0;
                production_records_untouched=$true; fake_pids=@($serverId,$mysqlId)}
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Output -Encoding utf8
    Write-Host "Stop profile checks passed: $($caseResults.Count); all process and HTTP operations mocked."
} finally {
    Remove-Variable -Name PulseLensStopCalls,PulseLensStopGetCalls,PulseLensStopRestCalls,PulseLensStopAllowedIds,PulseLensStopHealth,PulseLensStopProcesses -Scope Global -ErrorAction SilentlyContinue
    Set-Location -LiteralPath $originalLocation.Path
    if (Test-Path -LiteralPath $fixtureRoot) {
        $resolvedFixture = (Resolve-Path -LiteralPath $fixtureRoot).Path
        $resolvedRuntime = (Resolve-Path -LiteralPath $runtimeRoot).Path.TrimEnd('\') + '\'
        if (-not $resolvedFixture.StartsWith($resolvedRuntime, [StringComparison]::OrdinalIgnoreCase)) { throw 'Fixture cleanup escaped the project runtime directory.' }
        Remove-Item -LiteralPath $resolvedFixture -Recurse -Force
    }
}
