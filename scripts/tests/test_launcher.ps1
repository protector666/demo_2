param([string]$Output)
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1" -ErrorAction Stop
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not $Output) { $Output = Join-Path $projectRoot '.runtime\launcher-verification.json' }
$Output = [IO.Path]::GetFullPath($Output)
$originalLocation = Get-Location
$savedDatabaseUrl = $env:DATABASE_URL
$runtimeRoot = Join-Path $projectRoot '.runtime'
$fixtureRoot = Join-Path $runtimeRoot ('launcher-test-' + [guid]::NewGuid().ToString('N'))
$caseResults = @()
$global:PulseLensLauncherLaunchAttempts = 0
$global:PulseLensLauncherStopAttempts = 0

# These functions are visible to the copied entry point only in this test
# process. Every case stops before import, process creation or termination.
function Invoke-RestMethod { param($Uri, $TimeoutSec) return $global:PulseLensLauncherMockHealth[([uri]$Uri).Port] }
function Get-Process {
    param([int]$Id, $ErrorAction)
    $global:PulseLensLauncherProcessLookups += $Id
    return $global:PulseLensLauncherProcesses[$Id]
}
function Start-Process { $global:PulseLensLauncherLaunchAttempts++; throw 'Unexpected process launch during ownership test.' }
function Stop-Process { $global:PulseLensLauncherStopAttempts++; throw 'Unexpected process stop during ownership test.' }

try {
    New-Item -ItemType Directory -Path (Join-Path $fixtureRoot '.venv\Scripts'), (Join-Path $fixtureRoot 'scripts'), (Join-Path $fixtureRoot '.runtime') -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $projectRoot 'start.ps1') -Destination (Join-Path $fixtureRoot 'start.ps1')
    New-Item -ItemType File -Path (Join-Path $fixtureRoot '.venv\Scripts\python.exe'), (Join-Path $fixtureRoot 'scripts\workbench.ps1') | Out-Null
    Set-Content -LiteralPath (Join-Path $fixtureRoot 'scripts\workbench.ps1') -Value '[pscustomobject]@{version="fixture";build_id="test"}'
    $launchPath = Join-Path $fixtureRoot 'start.ps1'
    $recordPath = Join-Path $fixtureRoot '.runtime\server.json'
    $mysqlRecordPath = Join-Path $fixtureRoot '.runtime\server-mysql.json'
    $started = [datetime]::SpecifyKind([datetime]'2026-11-15 00:00:00', [DateTimeKind]::Utc)
    $fakeId = 2100000011
    $executable = Join-Path $fixtureRoot 'owned-python.exe'
    $env:DATABASE_URL = $null
    foreach ($case in @('owned_same_version', 'foreign_checkout', 'wrong_port', 'wrong_instance', 'missing_record', 'other_service', 'older_foreign_checkout', 'wrong_database_backend', 'owned_mysql_profile', 'mysql_missing_profile_record',
                         'active_mysql_other_port', 'unhealthy_mysql_other_port', 'unhealthy_same_port', 'reused_pid_executable', 'reused_pid_started', 'reused_pid_other_port', 'wrong_profile_record')) {
        $ownedHealth = @{ service = 'pulselens'; status = 'ok'; version = 'fixture'; build_id = 'test'; instance_id = 'owned-instance'; database = 'sqlite' }
        $global:PulseLensLauncherMockHealth = @{18499=$ownedHealth}
        $global:PulseLensLauncherProcesses = @{$fakeId=[PSCustomObject]@{Id=$fakeId; Path=$executable; StartTime=$started}}
        $global:PulseLensLauncherProcessLookups = @()
        $record = @{ root = $fixtureRoot; port = 18499; instance_id = 'owned-instance';
                     processes = @(@{pid=$fakeId; executable=$executable; started_at=$started.ToString('o')}) }
        $profile = 'server'
        $requestedPort = 18499
        $env:DATABASE_URL = $null
        switch ($case) {
            'foreign_checkout' { $record.root = Join-Path $runtimeRoot 'another-checkout' }
            'wrong_port' { $record.port = 18500; $global:PulseLensLauncherMockHealth[18500] = $ownedHealth }
            'wrong_instance' { $record.instance_id = 'stale-instance' }
            'other_service' { $ownedHealth.service = 'unrelated' }
            'older_foreign_checkout' { $ownedHealth.version = '1.5.0'; $record.root = Join-Path $runtimeRoot 'another-checkout' }
            'wrong_database_backend' { $ownedHealth.database = 'mysql' }
            'owned_mysql_profile' { $profile = 'mysql'; $env:DATABASE_URL = 'mysql+pymysql://fixture@localhost/pulselens_fixture'; $ownedHealth.database = 'mysql' }
            'mysql_missing_profile_record' { $profile = 'mysql'; $env:DATABASE_URL = 'mysql+pymysql://fixture@localhost/pulselens_fixture'; $ownedHealth.database = 'mysql' }
            'active_mysql_other_port' { $profile='mysql'; $requestedPort=18502; $record.port=18501; $ownedHealth.database='mysql'; $global:PulseLensLauncherMockHealth=@{18501=$ownedHealth} }
            'unhealthy_mysql_other_port' { $profile='mysql'; $requestedPort=18502; $record.port=18501; $global:PulseLensLauncherMockHealth=@{} }
            'unhealthy_same_port' { $global:PulseLensLauncherMockHealth=@{} }
            'reused_pid_executable' { $global:PulseLensLauncherProcesses[$fakeId].Path=Join-Path $fixtureRoot 'unrelated.exe' }
            'reused_pid_started' { $global:PulseLensLauncherProcesses[$fakeId].StartTime=$started.AddSeconds(1) }
            'reused_pid_other_port' { $profile='mysql'; $requestedPort=18502; $record.port=18501; $global:PulseLensLauncherMockHealth=@{}; $global:PulseLensLauncherProcesses[$fakeId].Path=Join-Path $fixtureRoot 'unrelated.exe' }
            'wrong_profile_record' { $profile='mysql'; $record.profile='server' }
        }
        if ($profile -eq 'mysql') { $env:DATABASE_URL = 'mysql+pymysql://fixture@localhost/pulselens_fixture' }
        if ($case -eq 'missing_record') {
            if (Test-Path -LiteralPath $recordPath) { Remove-Item -LiteralPath $recordPath }
        } else {
            [System.IO.File]::WriteAllText($recordPath, ($record | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding($false)))
        }
        if ($profile -eq 'mysql') {
            if ($case -ne 'mysql_missing_profile_record') { [System.IO.File]::WriteAllText($mysqlRecordPath, ($record | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding($false))) }
            elseif (Test-Path -LiteralPath $mysqlRecordPath) { Remove-Item -LiteralPath $mysqlRecordPath }
        }
        $recordHashes = @{}
        foreach ($recordFile in @($recordPath,$mysqlRecordPath)) {
            $recordHashes[$recordFile] = if (Test-Path -LiteralPath $recordFile) { (Get-FileHash -LiteralPath $recordFile -Algorithm SHA256).Hash } else { $null }
        }
        $failure = $null
        try { & $launchPath -Port $requestedPort -NoBrowser -RuntimeName $profile } catch { $failure = $_.Exception.Message }
        if ($case -in @('owned_same_version','owned_mysql_profile')) {
            if ($failure) { throw "Owned service reuse failed: $failure" }
        } else {
            $expected = if ($case -in @('missing_record','mysql_missing_profile_record')) { '*without this checkout ownership record*' }
                        elseif ($case -eq 'other_service') { '*already occupied*' }
                        elseif ($case -eq 'wrong_database_backend') { '*another database backend*' }
                        elseif ($case -in @('wrong_port','active_mysql_other_port','unhealthy_mysql_other_port')) { '*still running at another port*' }
                        elseif ($case -eq 'unhealthy_same_port') { '*active process but is not healthy*' }
                        elseif ($case -like 'reused_pid_*') { '*Process identity changed*' }
                        else { '*not the recorded instance*' }
            if (-not $failure -or $failure -notlike $expected) { throw "Case $case did not reject the correct boundary: $failure" }
        }
        foreach ($recordFile in $recordHashes.Keys) {
            $afterHash = if (Test-Path -LiteralPath $recordFile) { (Get-FileHash -LiteralPath $recordFile -Algorithm SHA256).Hash } else { $null }
            if ($afterHash -ne $recordHashes[$recordFile]) { throw "Case $case overwrote an ownership record." }
        }
        if ($global:PulseLensLauncherLaunchAttempts -ne 0 -or $global:PulseLensLauncherStopAttempts -ne 0) { throw 'Ownership tests must never launch or stop services.' }
        $caseResults += @{ case = $case; status = 'passed'; outcome = $(if ($failure) { 'rejected' } else { 'reused' }); records_unchanged=$true }
    }
    $result = @{ status = 'passed'; scope = 'isolated ownership regression'; cases = $caseResults; new_processes = 0; running_services_untouched = $true; start_script_sha256 = (Get-FileHash -LiteralPath (Join-Path $projectRoot 'start.ps1') -Algorithm SHA256).Hash.ToLowerInvariant() }
    $result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $Output -Encoding utf8
    Write-Host "Launcher ownership checks passed: $($caseResults.Count)."
} finally {
    $env:DATABASE_URL = $savedDatabaseUrl
    Remove-Variable -Name PulseLensLauncherMockHealth,PulseLensLauncherLaunchAttempts,PulseLensLauncherStopAttempts,PulseLensLauncherProcesses,PulseLensLauncherProcessLookups -Scope Global -ErrorAction SilentlyContinue
    Set-Location -LiteralPath $originalLocation.Path
    if (Test-Path -LiteralPath $fixtureRoot) {
        $resolvedFixture = (Resolve-Path -LiteralPath $fixtureRoot).Path
        $resolvedRuntime = (Resolve-Path -LiteralPath $runtimeRoot).Path.TrimEnd('\') + '\'
        if (-not $resolvedFixture.StartsWith($resolvedRuntime, [StringComparison]::OrdinalIgnoreCase)) { throw 'Fixture cleanup escaped the project runtime directory.' }
        Remove-Item -LiteralPath $resolvedFixture -Recurse -Force
    }
}
