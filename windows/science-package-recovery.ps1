# Read-only package checks and a narrowly scoped reversible duplicate repair.
function Get-SciencePayloadPath {
    param([string]$Prefix,[string]$Relative)
    if (-not $Relative -or $Relative -match '[\\:*?"<>|\x00-\x1f]' -or $Relative -match '(^|/)(\.{0,2}|[^/]*[. ]|(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.[^/]*)?)(/|$)') {throw 'Unsafe path in package manifest.'}
    return [IO.Path]::Combine($Prefix, $Relative.Replace('/',[IO.Path]::DirectorySeparatorChar))
}
function Assert-ScienceNativePayload {
    param([string]$Prefix,$Records,[string[]]$RepairNames=@())
    foreach($r in $Records.Values){
        if($RepairNames -contains $r.name){continue}
        if($r.files -isnot [array]){throw ('Missing or invalid package file list: '+$r.name)}
        foreach($rel in $r.files){
            if($rel -notmatch '\.(?:dll|pyd|exe)$'){continue}
            # spyder-base's reviewed Windows post-link renames gui-64.exe to spyder.exe.
            if($r.name -ceq 'spyder-base' -and $rel -ieq 'Scripts/gui-64.exe' -and [IO.File]::Exists((Join-Path $Prefix 'Scripts/spyder.exe'))){continue}
            $path=Get-SciencePayloadPath $Prefix $rel
            if(-not [IO.File]::Exists($path)){throw "Missing package executable or library: $($r.name) / $rel"}
        }
    }
}
function Get-ScienceRecoveryDigest {
    param([string]$Path)
    Assert-ScienceRegularPath $Path
    $stream=[IO.File]::Open($Path,'Open','Read','Read'); $sha=[Security.Cryptography.SHA256]::Create()
    try {return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}
    finally {$sha.Dispose(); $stream.Dispose()}
}
function Assert-ScienceRepairSettled {
    param($Layout)
    $backup=Join-Path $Layout.Root '.science-package-recovery'
    if(Test-Path -LiteralPath $backup){
        Assert-ScienceTransactionPath $backup
        $journal=Read-ScienceJson (Join-Path $backup 'journal.json')
        if ($journal.status -cne 'verified') {throw 'Package repair is unfinished. Inspect the recovery journal and use Restore before Update.'}
    }
}
function Get-ScienceRecoveryPaths {
    param($Record)
    if ($Record.files -isnot [array] -or $Record.paths_data.paths -isnot [array]) {throw 'Missing package ownership or installed path digests.'}
    $paths=@{}
    foreach($entry in $Record.paths_data.paths){
        $rel=[string]$entry._path
        if(-not $rel -or $paths.ContainsKey($rel)){throw 'Invalid or ambiguous package payload path.'}
        $paths[$rel]=$entry
    }
    if($paths.Count -ne $Record.files.Count){throw 'File ownership and installed paths disagree.'}
    $unique=New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach($rel in $Record.files){if(-not $unique.Add($rel) -or -not $paths.ContainsKey($rel)){throw 'File ownership and installed paths disagree.'}}
    return $paths
}
function Get-ScienceCheckedPayloadHash {
    param([string]$Prefix,$Entry)
    $relative=[string]$Entry._path
    $path=Get-SciencePayloadPath $Prefix $relative
    if($Entry.path_type -cne 'hardlink'){throw 'Automatic repair requires regular, hash-verifiable package payloads.'}
    $hash=[string]$Entry.sha256_in_prefix
    if(-not $hash -and -not $Entry.prefix_placeholder){$hash=[string]$Entry.sha256}
    if($hash -cnotmatch '^[a-f0-9]{64}$' -or (Get-ScienceRecoveryDigest $path) -cne $hash){throw "Unproven installed content: $relative"}
    return $hash
}
function Get-ScienceDuplicateRepairPlan {
    param($Layout,[string]$Transaction)
    if($Transaction -cnotmatch '^science-transaction-[0-9a-f]{32}$'){throw 'Specify the approved transaction directory name shown by the failed update.'}
    $state=Get-SciencePreparedInstallationState $Layout
    if($state.science_owner_id){Assert-ScienceOwnedPrefix $Layout $state}else{Assert-ScienceLegacyPrefixMarker $Layout}
    if($state.finalization_stage -cne 'package-commit'){throw 'No interrupted package commit identifies a need for this repair.'}
    $directory=Join-Path $Layout.Tmp $Transaction
    $lockPath=Join-Path $directory 'approved-lock.json'
    $sealed=[bool]($state.approved_transaction -and $state.approved_lock_sha256 -cmatch '^[0-9a-f]{64}$')
    if(($state.approved_transaction -or $state.approved_lock_sha256) -and (-not $sealed -or $state.approved_transaction -cne $Transaction -or $state.approved_lock_sha256 -cne (Get-ScienceRecoveryDigest $lockPath))){throw 'The transaction does not match the recorded commit receipt.'}
    $lock=Read-ScienceJson $lockPath
    $committed=Read-ScienceJson (Join-Path $directory 'committed-plan.json')
    if($lock.schema -ne 1 -or $lock.prefix -ine $Layout.Science -or $lock.config_sha256 -cne (Get-ScienceFileSha256 (Get-ScienceConfigurationPath)) -or $lock.executable_sha256 -cne (Get-ScienceFileSha256 $Layout.Micromamba)){throw 'Approved lock does not match the selected installation.'}
    Assert-SciencePlanPrefix $committed $Layout.Science
    Assert-ScienceSameTransaction $lock.approved $committed 'Repair evidence'
    $null=Get-ScienceRecordSignature @($lock.before); $null=Get-ScienceRecordSignature @($lock.after)
    $old=@{}; foreach($r in $lock.before){$old[(Get-ScienceIdentity $r)]=$r}
    $unlinked=@{}; foreach($r in $lock.approved.actions.UNLINK){if($r){$unlinked[(Get-ScienceIdentity $r)]=$true}}
    $linked=@{}; foreach($r in $lock.approved.actions.LINK){if($r){$linked[(Get-ScienceIdentity $r)]=$r}}
    $wanted=@{}; foreach($r in $lock.after){$wanted[$r.name]=Get-ScienceIdentity $r}
    $kept=@{}; $stale=@{}; $owned=New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $metadata=Join-Path $Layout.Science 'conda-meta'; Assert-ScienceTransactionPath $metadata
    foreach($f in Get-ChildItem -LiteralPath $metadata -Filter '*.json' -Force -File -ErrorAction Stop){
        $r=Read-ScienceJson $f.FullName; $id=Get-ScienceIdentity $r
        if($f.Name -cne "$($r.name)-$($r.version)-$($r.build).json" -or -not $wanted.ContainsKey($r.name)){throw 'Unexpected record or filename; repair stopped.'}
        if($wanted[$r.name] -ceq $id){
            $kept[$r.name]=$r
            if($r.files -isnot [array]){throw 'Missing ownership manifest.'}
            foreach($rel in $r.files){[void]$owned.Add($rel)}
        }elseif($old.ContainsKey($id) -and $unlinked.ContainsKey($id) -and -not $stale.ContainsKey($r.name)){$stale[$r.name]=$r}
        else{throw 'Extra record is not a unique approved unlink.'}
    }
    if($kept.Count -ne $wanted.Count -or -not $stale.Count){throw 'No proven duplicate-only repair matches this transaction.'}
    $files=New-Object 'Collections.Generic.List[object]'; $removed=New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach($name in @($stale.Keys|Sort-Object)){
        $current=$kept[$name]; $id=Get-ScienceIdentity $current
        if(-not $linked.ContainsKey($id)){throw 'Retained duplicate identity is not an approved link.'}
        $artifact=$linked[$id]; $archive=Join-Path (Join-Path (Join-Path $directory 'channel') $artifact.subdir) (Get-ScienceArtifactName $artifact)
        if((Get-ScienceRecoveryDigest $archive) -cne $artifact.sha256){throw 'Approved archive checksum differs.'}
        $paths=Get-ScienceRecoveryPaths $current
        foreach($entry in $paths.Values){$null=Get-ScienceCheckedPayloadHash $Layout.Science $entry}
        $prior=$stale[$name]; $approved=Get-ScienceRecoveryPaths $old[(Get-ScienceIdentity $prior)]; $previous=Get-ScienceRecoveryPaths $prior
        if($previous.Count -ne $approved.Count){throw 'Stale package manifest differs from the pre-transaction lock.'}
        foreach($rel in @($previous.Keys|Sort-Object)){
            if(-not $approved.ContainsKey($rel)){throw 'Unexpected stale owned path.'}
            if($owned.Contains($rel)){continue}
            if($rel -imatch '^conda-meta/' -or -not $removed.Add($rel)){throw 'Ambiguous stale-file ownership.'}
            $hash=Get-ScienceCheckedPayloadHash $Layout.Science $approved[$rel]
            $files.Add([pscustomobject]@{path=$rel;sha256=$hash})
        }
        $rel="conda-meta/$($prior.name)-$($prior.version)-$($prior.build).json"
        $files.Add([pscustomobject]@{path=$rel;sha256=(Get-ScienceRecoveryDigest (Get-SciencePayloadPath $Layout.Science $rel))})
    }
    Assert-ScienceNativePayload $Layout.Science $kept
    return [ordered]@{schema=1;prefix=$Layout.Science;transaction=$Transaction;receipt_verified=$sealed;status='prepared';history=(Get-ScienceRecoveryDigest (Join-Path $metadata 'history'));before=(Get-SciencePrefixDigest $Layout.Science);after=(Get-ScienceRecordSignature @($lock.after));packages=@($stale.Keys|Sort-Object);files=@($files.ToArray())}
}
function Restore-SciencePackageRepair {
    param($Layout,[string]$Backup)
    $journalPath=Join-Path $Backup 'journal.json'
    $journal=Read-ScienceJson $journalPath
    if($journal.schema -ne 1 -or $journal.prefix -ine $Layout.Science -or $journal.status -cnotin @('prepared','moving','verified','restoring','restored') -or (Get-ScienceRecoveryDigest (Join-Path $Layout.Science 'conda-meta/history')) -cne $journal.history){throw 'Backup does not match the installation or package history.'}
    if($journal.status -ceq 'verified' -and (Get-SciencePrefixDigest $Layout.Science) -cne $journal.verified_digest){throw 'Package metadata changed after repair; restore refused.'}
    foreach($row in $journal.files){
        $source=Get-SciencePayloadPath $Layout.Science $row.path; $copy=Get-SciencePayloadPath (Join-Path $Backup 'files') $row.path
        Assert-ScienceTransactionPath $source; Assert-ScienceTransactionPath $copy
        $held=[IO.File]::Exists($copy);$present=[IO.File]::Exists($source)
        if($held -eq $present){throw 'Restore requires exactly one verified copy of every original file.'}
        $location=if($held){$copy}else{$source}
        if((Get-ScienceRecoveryDigest $location) -cne $row.sha256){throw 'Restore checksum mismatch; both locations preserved.'}
    }
    $journal.status='restoring';Write-ScienceTransactionJson $journalPath $journal
    foreach($row in $journal.files){
        $source=Get-SciencePayloadPath $Layout.Science $row.path; $copy=Get-SciencePayloadPath (Join-Path $Backup 'files') $row.path
        if([IO.File]::Exists($copy)){
            Assert-ScienceTransactionPath $source; Assert-ScienceRegularPath $copy
            if((Get-ScienceRecoveryDigest $copy) -cne $row.sha256){throw 'Backup changed during restore.'}
            [IO.File]::Move($copy,$source)
        }
    }
    if((Get-SciencePrefixDigest $Layout.Science) -cne $journal.before){throw 'Restore metadata verification failed; journal retained.'}
    $journal.status='restored'; Write-ScienceTransactionJson $journalPath $journal
    # Keep an audit record in the existing transaction and free the active backup slot.
    $destination=Join-Path (Join-Path $Layout.Tmp $journal.transaction) 'last-restored-repair.json'
    Write-ScienceTransactionJson $destination $journal
    $tree=Join-Path $Backup 'files'
    if([IO.Directory]::Exists($tree)){
        # Remove only empty directories created for the reviewed files, from the leaves up.
        $parents=@(foreach($row in $journal.files){$dir=[IO.Path]::GetDirectoryName((Get-SciencePayloadPath $tree $row.path));while($dir.Length -ge $tree.Length){$dir;$dir=[IO.Path]::GetDirectoryName($dir)}})
        foreach($dir in @($parents|Sort-Object Length -Descending|Select-Object -Unique)){if([IO.Directory]::Exists($dir)){[IO.Directory]::Delete($dir,$false)}}
    }
    [IO.File]::Delete($journalPath)
    [IO.Directory]::Delete($Backup,$false)
}
function Invoke-SciencePackageRepair {
    param($Layout,[string]$Transaction,[ValidateSet('Preview','Apply','Restore')][string]$Action='Preview',[scriptblock]$Review={param($message) (Read-Host $message).Trim() -match '^(?i:y|yes)$'})
    if([IO.Path]::GetFullPath($Layout.Science) -ine [IO.Path]::GetFullPath((Join-Path $Layout.Root 'envs/science'))){throw 'Unexpected Science target.'}
    Assert-ScienceTransactionPath $Layout.Science
    $backup=Join-Path $Layout.Root '.science-package-recovery'; Assert-ScienceTransactionPath $backup
    if($Action -cne 'Restore' -and [IO.Directory]::Exists($backup)){
        $existing=Read-ScienceJson (Join-Path $backup 'journal.json')
        if($existing.status -ceq 'verified' -and $existing.prefix -ieq $Layout.Science -and $existing.transaction -ceq $Transaction -and
           (Get-SciencePrefixDigest $Layout.Science) -ceq $existing.verified_digest){
            $actual=Get-ScienceRecords $Layout.Science
            if((Get-ScienceRecordSignature @($actual.Values)) -cne $existing.after){throw 'Retained repair evidence differs from the installed records.'}
            Assert-ScienceNativePayload $Layout.Science $actual
            foreach($name in $existing.packages){
                $paths=Get-ScienceRecoveryPaths $actual[$name]
                foreach($entry in $paths.Values){$null=Get-ScienceCheckedPayloadHash $Layout.Science $entry}
            }
            foreach($row in $existing.files){
                $source=Get-SciencePayloadPath $Layout.Science $row.path
                $copy=Get-SciencePayloadPath (Join-Path $backup 'files') $row.path
                Assert-ScienceTransactionPath $source
                if((Test-Path -LiteralPath $source) -or (Get-ScienceRecoveryDigest $copy) -cne $row.sha256){throw 'Retained repair backup or installed payload changed.'}
            }
            Write-Host 'The recorded repair has already been verified.'
            if($Action -ceq 'Preview'){return @{status='already-verified';files=@();packages=@()}}
            return
        }
        throw 'A different or unfinished recovery backup exists. Review it before another repair.'
    }
    if($Action -ceq 'Preview'){return Get-ScienceDuplicateRepairPlan $Layout $Transaction}
    $leasePath=Join-Path $Layout.Root '.science-update.lock'; Assert-ScienceTransactionPath $leasePath
    $lease=[IO.File]::Open($leasePath,'OpenOrCreate','ReadWrite','None')
    try {
        Assert-ScienceNotInUse $Layout
        if($Action -ceq 'Restore'){
            $state=Get-SciencePreparedInstallationState $Layout
            if($state.science_owner_id){Assert-ScienceOwnedPrefix $Layout $state}else{Assert-ScienceLegacyPrefixMarker $Layout}
            $journal=Read-ScienceJson (Join-Path $backup 'journal.json')
            if($journal.transaction -cnotmatch '^science-transaction-[0-9a-f]{32}$'){throw 'Invalid recovery journal.'}
            Write-Host ('Restore original files: '+$journal.files.Count+'; target: '+$Layout.Science)
            if(-not (& $Review 'Restore the reviewed files and original package records? [y/N]')){return}
            Assert-ScienceNotInUse $Layout
            Restore-SciencePackageRepair $Layout $backup; return
        }
        if(Test-Path -LiteralPath $backup){throw 'A retained rollback backup exists. Review it before another repair.'}
        $plan=Get-ScienceDuplicateRepairPlan $Layout $Transaction
        if(-not $plan.receipt_verified){throw 'The earlier installer did not seal this transaction. Keep the read-only preview and review a separate recovery or rebuild plan.'}
        Write-Host ('Repair target: '+$Layout.Science+'; approved packages: '+($plan.packages -join ', '))
        foreach($row in $plan.files){Write-Host ('Back up and remove obsolete file: '+$row.path)}
        Write-Host ('Rollback location: '+$backup)
        if(-not (& $Review 'Apply exactly this repair? [y/N]')){return}
        Assert-ScienceNotInUse $Layout
        $checked=Get-ScienceDuplicateRepairPlan $Layout $Transaction
        if(($plan|ConvertTo-Json -Compress -Depth 8) -cne ($checked|ConvertTo-Json -Compress -Depth 8)){throw 'Repair evidence changed after review.'}
        [void][IO.Directory]::CreateDirectory($backup)
        $journalPath=Join-Path $backup 'journal.json'
        try {Write-ScienceTransactionJson $journalPath $plan}catch{[IO.Directory]::Delete($backup,$false);throw}
        try {
            $plan.status='moving';Write-ScienceTransactionJson $journalPath $plan
            foreach($row in $plan.files){
                $source=Get-SciencePayloadPath $Layout.Science $row.path; $copy=Get-SciencePayloadPath (Join-Path $backup 'files') $row.path
                if((Get-ScienceRecoveryDigest $source) -cne $row.sha256){throw 'Payload changed after approval.'}
                Assert-ScienceTransactionPath $copy; [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($copy))
                # Same-volume rename preserves bytes, attributes and NTFS ACLs. Locked files fail here.
                [IO.File]::Move($source,$copy)
            }
            $actual=Get-ScienceRecords $Layout.Science
            if((Get-ScienceRecordSignature @($actual.Values)) -cne $plan.after){throw 'Repaired identities disagree with the approved lock.'}
            Assert-ScienceNativePayload $Layout.Science $actual
            $plan.status='verified';$plan['verified_digest']=Get-SciencePrefixDigest $Layout.Science
            Write-ScienceTransactionJson $journalPath $plan
            Write-Host ('Repair verified. Rollback files: '+$backup)
        }catch{
            $original=$_
            try{Restore-SciencePackageRepair $Layout $backup}catch{Write-Warning ('Rollback is incomplete. Keep the backup and use Restore: '+$backup)}
            throw $original
        }
    }finally{$lease.Dispose()}
}
function Get-ScienceDeepPayloadReport {
    param([string]$Prefix,$Records)
    $checked=0; $unverified=0; $differences=0; $packages=@{}
    foreach($r in $Records.Values){
        if($r.paths_data.paths -isnot [array]){$unverified++;continue}
        foreach($entry in $r.paths_data.paths){
            $rel=[string]$entry._path
            # These files are generated or modified by Python or reviewed Windows post-link hooks.
            if($rel -match '\.(pyc|pyo)$' -or $entry.path_type -cne 'hardlink' -or
               ($r.name -ceq 'spyder-base' -and $rel -imatch '^(Menu/spyder-menu\.json|Scripts/(gui-64\.exe|spyder-script\.py))$') -or
               ($r.name -ceq 'khronos-opencl-icd-loader' -and $rel -imatch '(?:khronos-opencl-icd-loader_(?:de)?activate|opencl-helper)\.bat$')){$unverified++;continue}
            $expected=[string]$entry.sha256_in_prefix
            if(-not $expected -and -not $entry.prefix_placeholder){$expected=[string]$entry.sha256}
            if($expected -cnotmatch '^[a-f0-9]{64}$'){$unverified++;continue}
            try {
                $path=Get-SciencePayloadPath $Prefix $rel
                $observed=Get-ScienceRecoveryDigest $path
                $checked++
                if($observed -ceq $expected){continue}
            }catch{}
            $differences++; $packages[$r.name]=1+[int]$packages[$r.name]
        }
    }
    return @{hashes_read=$checked;unverified_entries=$unverified;differences=$differences;package_difference_counts=$packages}
}
function Set-SciencePackageDiagnostics {
    param([hashtable]$Report,$Layout,[string]$OutputDirectory,[switch]$Deep)
    $records=$null
    $problems=New-Object 'Collections.Generic.List[string]'
    try {
        if(-not [IO.Directory]::Exists($layout.Science)){throw 'Science unavailable.'}
        $records=Get-ScienceRecords $layout.Science $problems
        $report.packages=@(foreach($row in @($records.Values|Sort-Object name)){
            @{name=$row.name;version=$row.version;build=$row.build;subdir=$row.subdir}
        })
        try{Assert-ScienceNativePayload $layout.Science $records}catch{$problems.Add('native-payload-unverified')}
    } catch {$problems.Add('unreadable-package-metadata')}
    if($Deep -and $records){
        $report.payload_audit=Get-ScienceDeepPayloadReport $layout.Science $records
        if($report.payload_audit.differences){$problems.Add('payload-differences-need-review')}
    }
    $report.package_database_issues=@($problems.ToArray())
    $report.package_database_status=if($problems.Count){'REPAIR_REQUIRED'}else{'PASS'}
    try {Assert-ScienceRepairSettled $layout;$report.package_repair_pending=$false}catch{$report.package_repair_pending=$true}
    try {
        $state=Get-SciencePreparedInstallationState $layout
        if($state.finalization_stage -cin @('package-commit','verified-packages','powershell-hook','opencl','launchers','complete')){$report.finalization_stage=$state.finalization_stage}
    }catch{$report.finalization_stage='unknown'}
    $python=Join-Path $layout.Science 'python.exe'
    $report.runtime_status='UNAVAILABLE'
    if ([IO.File]::Exists($python) -and -not $problems.Count) {
        try {
            $path=Get-ScienceSpyderPath -OriginalPath $env:Path -Science $layout.Science
            $result=Invoke-ScienceNative $python @('-I',(Join-Path $PSScriptRoot 'science-runtime-check.py'),'--prefix',$layout.Science,'--output',(Join-Path $OutputDirectory 'runtime.json')) @{PATH=$path} -TimeoutSeconds 180
            $report.runtime_probe_exit=$result.ExitCode
            $report.runtime_status=if ($result.ExitCode -eq 0) { 'MEETS_V12_R2' } else { 'DOES_NOT_MEET_V12_R2' }
        }catch{$report.runtime_status='PROBE_FAILED'}
    }
}
