param([switch]$Apply, [string]$Output)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$dataRoot = (Resolve-Path -LiteralPath (Join-Path $projectRoot 'backend\data')).Path.TrimEnd('\')
$dataCursor = Get-Item -LiteralPath $dataRoot
while ($dataCursor.FullName -ne $projectRoot) {
    if (($dataCursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Refusing reparse points above the data directory.' }
    $dataCursor = $dataCursor.Parent
}
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$database = Join-Path $dataRoot 'pulselens.db'
if (-not $Output) { $Output = Join-Path $projectRoot '.runtime\permissions-verification.json' }

# The database is read-only. Only registered artifacts and snapshots are in scope;
# temporary QA directories, source files and unrelated folders are never changed.
$inventoryCode = @'
import json,re,sqlite3,sys
from pathlib import Path
c=sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=ro',uri=True)
try:
    paths=[]
    for eid,config in c.execute('SELECT id,config FROM model_experiment'):
        if json.loads(config or '{}').get('artifact'):
            assert re.fullmatch('[a-f0-9]{32}',eid), 'invalid experiment ID'
            paths.append('experiments/'+eid)
    for sid, in c.execute('SELECT id FROM research_study'):
        assert re.fullmatch('[a-f0-9]{32}',sid), 'invalid study ID'
        paths.append('studies/'+sid)
    for dataset,version in c.execute('SELECT dataset_id,version FROM dataset_version'):
        assert re.fullmatch('[a-z0-9_]+',dataset) and re.fullmatch('[a-zA-Z0-9_-]{1,80}',version), 'invalid dataset version'
        paths.append('versions/'+dataset+'/'+version)
    print(json.dumps(sorted(set(paths))))
finally:
    c.close()
'@
$inventory = & $python -c $inventoryCode $database
if ($LASTEXITCODE -ne 0) { throw 'Cannot read the registered artifact inventory.' }
$relativePaths = ConvertFrom-Json -InputObject ($inventory -join [Environment]::NewLine)
if ($relativePaths.Count -eq 0) { throw 'No registered artifact directories.' }
$directories = @()
$beforeHashes = @{}
$beforeMembers = @{}
foreach ($relative in $relativePaths) {
    $candidate = Join-Path $dataRoot $relative
    $resolved = (Resolve-Path -LiteralPath $candidate).Path
    if (-not $resolved.StartsWith($dataRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Artifact path escaped the data directory.' }
    $cursor = Get-Item -LiteralPath $resolved
    if (-not $cursor.PSIsContainer) { throw 'Registered artifact path is not a directory.' }
    while ($cursor.FullName -ne $dataRoot) {
        if (($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Refusing reparse points in artifact paths.' }
        $cursor = $cursor.Parent
    }
    $acl = Get-Acl -LiteralPath $resolved
    $directories += [PSCustomObject]@{relative=$relative; path=$resolved; protected=$acl.AreAccessRulesProtected; sddl=$acl.Sddl}
    if (@(Get-ChildItem -LiteralPath $resolved -Directory -Force).Count -gt 0) { throw 'Expected flat immutable artifact directories.' }
    $beforeMembers[$resolved] = @(Get-ChildItem -LiteralPath $resolved -File -Force | Select-Object -ExpandProperty Name | Sort-Object)
    foreach ($file in Get-ChildItem -LiteralPath $resolved -File -Force) {
        if (($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Refusing reparse-point artifact files.' }
        $beforeHashes[$file.FullName] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    }
}
$outputFull = [IO.Path]::GetFullPath($Output)
if ($outputFull -eq $database -or $beforeHashes.ContainsKey($outputFull)) { throw 'Output must not overwrite a registered release input.' }
$fileInventory = @($beforeHashes.Keys | Sort-Object | ForEach-Object { @{path=$_.Substring($dataRoot.Length+1).Replace('\','/');sha256=$beforeHashes[$_].ToLowerInvariant()} })
$protected = @($directories | Where-Object protected)
$backup = $null
if ($Apply -and $protected.Count -gt 0) {
    $repairId = [guid]::NewGuid().ToString('N')
    $backupRoot = Join-Path $projectRoot ('.runtime\permissions-backup-' + $repairId)
    $runtimeParent = Get-Item -LiteralPath (Split-Path $backupRoot -Parent)
    if (($runtimeParent.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Refusing a reparse-point backup parent.' }
    New-Item -ItemType Directory -Path $backupRoot | Out-Null
    $backupCursor = Get-Item -LiteralPath $backupRoot
    while ($backupCursor.FullName -ne $projectRoot) {
        if (($backupCursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Refusing reparse points in backup paths.' }
        $backupCursor = $backupCursor.Parent
    }
    $backup = Join-Path $backupRoot 'inventory.json'
    @{root=$projectRoot; directories=$directories; files=$fileInventory; method='Verified byte copy into inherited directories; originals retained.'} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $backup -Encoding utf8
    foreach ($entry in $protected) {
        # Ordinary owners can copy their private files even where changing a
        # DACL requires unavailable Windows privileges. Keep original directories
        # as rollback copies, and publish identical bytes under parent inheritance.
        if (@(Get-ChildItem -LiteralPath $entry.path -Directory -Force).Count -gt 0) { throw 'Expected flat immutable artifact directory.' }
        $staging = Join-Path (Split-Path $entry.path -Parent) ('.permissions-staging-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $staging | Out-Null
        $archive = Join-Path $backupRoot $entry.relative
        New-Item -ItemType Directory -Path (Split-Path $archive -Parent) -Force | Out-Null
        $resolvedStaging = (Resolve-Path -LiteralPath $staging).Path
        $archiveFull = [IO.Path]::GetFullPath($archive)
        if (-not $resolvedStaging.StartsWith($dataRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
            -not $archiveFull.StartsWith($backupRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Replacement or backup path escaped the project.' }
        if ((Get-Acl -LiteralPath $staging).AreAccessRulesProtected) { throw 'Replacement must inherit the project directory policy.' }
        foreach ($file in Get-ChildItem -LiteralPath $entry.path -File -Force) {
            $copy = Join-Path $staging $file.Name
            Copy-Item -LiteralPath $file.FullName -Destination $copy
            if ((Get-FileHash -LiteralPath $copy -Algorithm SHA256).Hash -ne $beforeHashes[$file.FullName]) { throw 'Copied bytes do not match the original artifact.' }
        }
        $copiedNames = @(Get-ChildItem -LiteralPath $staging -File -Force | Select-Object -ExpandProperty Name | Sort-Object)
        if (($copiedNames -join "`0") -ne ($beforeMembers[$entry.path] -join "`0")) { throw 'Copied artifact member set differs.' }
        Move-Item -LiteralPath $entry.path -Destination $archive
        try { Move-Item -LiteralPath $staging -Destination $entry.path }
        catch {
            if (-not (Test-Path -LiteralPath $entry.path)) { Move-Item -LiteralPath $archive -Destination $entry.path }
            throw
        }
    }
}
$remaining = @($directories | Where-Object { (Get-Acl -LiteralPath $_.path).AreAccessRulesProtected })
foreach ($entry in $directories) {
    $afterNames = @(Get-ChildItem -LiteralPath $entry.path -File -Force | Select-Object -ExpandProperty Name | Sort-Object)
    if (($afterNames -join "`0") -ne ($beforeMembers[$entry.path] -join "`0")) { throw 'Artifact members changed during permission repair.' }
}
foreach ($filePath in $beforeHashes.Keys) {
    if ((Get-FileHash -LiteralPath $filePath -Algorithm SHA256).Hash -ne $beforeHashes[$filePath]) { throw 'An artifact changed during the ACL operation.' }
}
$result = @{status=$(if($remaining.Count -eq 0){'passed'}else{'needs_repair'}); mode=$(if($Apply){'apply'}else{'audit'});
    registered_directories=$directories.Count; protected_before=$protected.Count; protected_after=$remaining.Count;
    changed_directories=$(if($Apply){@($protected | ForEach-Object relative)}else{@()}); files_hashed=$beforeHashes.Count;
    file_bytes_unchanged=$true; file_members_unchanged=$true; files=$fileInventory; acl_backup=$backup;
    scope='Registered directories only; byte-identical copies inherit the existing project policy. Original directories retained; no ACL grants or owner edits. Per-directory rollback, not a batch transaction.'}
$result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Output -Encoding utf8
Write-Host "Artifact permissions: $($result.status); registered=$($directories.Count), protected=$($remaining.Count), unchanged files=$($beforeHashes.Count)."
if ($Apply -and $remaining.Count -gt 0) { exit 1 }
