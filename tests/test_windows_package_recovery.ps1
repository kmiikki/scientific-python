[CmdletBinding()]
param([string]$TempRoot=[IO.Path]::GetTempPath())
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
. (Join-Path $root 'windows/science-release.ps1')
. (Join-Path $root 'windows/science-launcher-common.ps1')
. (Join-Path $root 'windows/science-update.ps1')
$work=Join-Path $TempRoot ('windows-package-recovery-'+[Guid]::NewGuid().ToString('N'))
$prefix=Join-Path $work 'envs/science';$meta=Join-Path $prefix 'conda-meta';$tx='science-transaction-'+[Guid]::NewGuid().ToString('N')
$layout=[pscustomobject]@{Root=$work;Science=$prefix;State=(Join-Path $work 'state.json');Micromamba=(Join-Path $work 'inert-native');Mode='Home';Sid='fixture';Tmp=(Join-Path $work 'tmp')}
$dir=Join-Path $layout.Tmp $tx; $archives=Join-Path $dir 'channel/noarch'; $config=Join-Path $work 'test.json';$owner='a'*32
function Get-ScienceConfigurationPath {return $config}
function Assert-ScienceNotInUse {param($Layout)}
function Check {param($TrueValue,[string]$Message);if(-not $TrueValue){throw $Message}}
function Reject {param([scriptblock]$Body);$failed=$false;try{& $Body|Out-Null}catch{$failed=$true};Check $failed 'Unsafe operation was accepted.'}
function Row {param($Version,$Files,$Hash);return [pscustomobject]@{name='pkg';version=$Version;build='0';subdir='noarch';sha256=$Hash;files=@($Files|ForEach-Object {$_._path});paths_data=@{paths=$Files};url="https://example.test/noarch/pkg-$Version-0.conda";fn="pkg-$Version-0.conda"}}
function Entry {param($Rel,$Text);return [pscustomobject]@{_path=$Rel;sha256_in_prefix=(Get-ScienceTextDigest $Text);path_type='hardlink'}}
function Dump {param($Rel,$Text);$file=Join-Path $prefix $Rel;[void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file));[IO.File]::WriteAllText($file,$Text)}
try {
    foreach($d in @($meta,$archives)){[void][IO.Directory]::CreateDirectory($d)}
    [IO.File]::WriteAllText($layout.Micromamba,'inert');[IO.File]::WriteAllText($config,'config')
    Write-ScienceTransactionJson $layout.State @{user_sid=$layout.Sid;layout_mode='Home';root=$work;micromamba=$layout.Micromamba;science_owner_id=$owner;finalization_stage='package-commit'}
    Write-ScienceTransactionJson (Join-Path $prefix '.science-environment-owner') @{id=$owner;sid=$layout.Sid;prefix=$prefix}
    Dump 'conda-meta/history' 'after commit';Dump 'Library/bin/fixture.dll' 'fresh';Dump 'Lib/old.dist-info/METADATA' 'unused'
    $before=Row '1' @((Entry 'Library/bin/fixture.dll' 'old'),(Entry 'Lib/old.dist-info/METADATA' 'unused')) ('a'*64)
    $after=Row '2' @((Entry 'Library/bin/fixture.dll' 'fresh')) (Get-ScienceTextDigest 'archive')
    $committed=@{success=$true;prefix=$prefix;actions=@{LINK=@($after);UNLINK=@($before)}}
    [IO.File]::WriteAllText((Join-Path $archives $after.fn),'archive')
    Write-ScienceTransactionJson (Join-Path $dir 'approved-lock.json') @{schema=1;prefix=$prefix;config_sha256=(Get-ScienceFileSha256 $config);executable_sha256=(Get-ScienceFileSha256 $layout.Micromamba);before=@($before);after=@($after);approved=$committed}
    Write-ScienceTransactionJson (Join-Path $dir 'committed-plan.json') $committed
    Write-ScienceTransactionJson (Join-Path $meta 'pkg-1-0.json') $before;Write-ScienceTransactionJson (Join-Path $meta 'pkg-2-0.json') $after
    $baseline=Get-SciencePrefixDigest $prefix;$backup=Join-Path $work '.science-package-recovery'
    $deep=Get-ScienceDeepPayloadReport $prefix @{pkg=$after};Check ($deep.hashes_read -eq 1 -and $deep.differences -eq 0) 'Deep payload check did not verify the real file.'
    Dump 'Library/bin/fixture.dll' 'wrong';$deep=Get-ScienceDeepPayloadReport $prefix @{pkg=$after};Check ($deep.differences -eq 1) 'Deep check missed modified payload.';Dump 'Library/bin/fixture.dll' 'fresh'
    $preview=Invoke-SciencePackageRepair $layout $tx Preview;Check (-not $preview.receipt_verified) 'Unbound legacy evidence was trusted.'
    Reject {Invoke-SciencePackageRepair $layout $tx Apply {return $true}}
    $state=Read-ScienceJson $layout.State
    $state|Add-Member approved_transaction $tx
    $state|Add-Member approved_lock_sha256 ('c'*64)
    Write-ScienceTransactionJson $layout.State $state;Reject {Invoke-SciencePackageRepair $layout $tx Apply {return $true}}
    $state.approved_lock_sha256=Get-ScienceRecoveryDigest (Join-Path $dir 'approved-lock.json')
    Write-ScienceTransactionJson $layout.State $state
    $plan=Invoke-SciencePackageRepair $layout $tx Preview
    Check ($plan.files.Count -eq 2 -and -not [IO.Directory]::Exists($backup)) 'Preview changed target or missed a stale file.'
    Invoke-SciencePackageRepair $layout $tx Apply {return $false}
    Check ((Get-SciencePrefixDigest $prefix) -ceq $baseline -and -not [IO.Directory]::Exists($backup)) 'Cancellation changed package files.'
    $problems=New-Object 'Collections.Generic.List[string]';Dump 'conda-meta/bad.json' '{"token":"do-not-emit",';$null=Get-ScienceRecords $prefix $problems
    Check ($problems.Count -eq 2 -and ($problems -join ' ') -notmatch 'do-not-emit') 'Diagnostic inventory or redaction failed.'
    $diagnostic=@{}; Set-SciencePackageDiagnostics $diagnostic $layout $work -Deep
    Check ($diagnostic.package_database_status -ceq 'REPAIR_REQUIRED' -and $diagnostic.runtime_status -ceq 'UNAVAILABLE' -and $diagnostic.package_database_issues -contains 'invalid-record' -and @($diagnostic.package_database_issues|Where-Object {$_ -like 'duplicate:*'}).Count -eq 1) 'Corrupt environment prevented independent diagnostics.'
    Reject {Get-ScienceRecords $prefix};[IO.File]::Delete((Join-Path $meta 'bad.json'))
    Dump 'Lib/old.dist-info/METADATA' 'changed';Reject {Invoke-SciencePackageRepair $layout $tx Preview};Dump 'Lib/old.dist-info/METADATA' 'unused'
    foreach($rel in @('../outside','C:/other','a/../outside','foo:bar','NUL','file./test')){Reject {Get-SciencePayloadPath $prefix $rel}}
    Invoke-SciencePackageRepair $layout $tx Apply {return $true};Assert-ScienceRepairSettled $layout
    Check ((Get-ScienceRecords $prefix).Count -eq 1 -and -not [IO.File]::Exists((Join-Path $prefix 'Lib/old.dist-info/METADATA'))) 'Stale package state remains.'
    $again=Invoke-SciencePackageRepair $layout $tx Preview;Check ($again.status -ceq 'already-verified' -and $again.files.Count -eq 0) 'Repeated repair was not a no-op.'
    Invoke-SciencePackageRepair $layout $tx Apply {throw 'Already verified repair must not prompt.'}
    Dump 'python.exe' 'not an executable';$diagnostic=@{}
    function Get-ScienceSpyderPath {param($OriginalPath,$Science);return $OriginalPath}
    Set-SciencePackageDiagnostics $diagnostic $layout $work
    Check ($diagnostic.package_database_status -ceq 'PASS' -and $diagnostic.runtime_status -ceq 'PROBE_FAILED') 'An unusable Science Python prevented diagnostics.'
    Invoke-SciencePackageRepair $layout $tx Restore {return $true}
    Check ((Get-SciencePrefixDigest $prefix) -ceq $baseline -and (Get-ScienceRecoveryDigest (Join-Path $prefix 'Lib/old.dist-info/METADATA')) -ceq (Get-ScienceTextDigest 'unused')) 'Rollback failed to restore metadata or payload.'
    # Simulate process termination after the first rename. Restore must recover both locations.
    $plan=Invoke-SciencePackageRepair $layout $tx Preview;$plan.status='moving'
    [void][IO.Directory]::CreateDirectory($backup);Write-ScienceTransactionJson (Join-Path $backup 'journal.json') $plan
    $row=$plan.files[0];$source=Get-SciencePayloadPath $prefix $row.path;$copy=Get-SciencePayloadPath (Join-Path $backup 'files') $row.path
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($copy));[IO.File]::Move($source,$copy)
    Reject {Assert-ScienceRepairSettled $layout};Invoke-SciencePackageRepair $layout $tx Restore {return $true}
    Check ((Get-SciencePrefixDigest $prefix) -ceq $baseline -and (Get-ScienceRecoveryDigest $source) -ceq $row.sha256) 'Interrupted repair could not restore originals.'
    if([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT){
        $held=[IO.File]::Open($source,'Open','Read','None')
        try{Reject {Invoke-SciencePackageRepair $layout $tx Apply {return $true}}}finally{$held.Dispose()}
        Check ((Get-SciencePrefixDigest $prefix) -ceq $baseline -and -not [IO.Directory]::Exists($backup)) 'Locked payload changed the environment.'
    }
    $lease=[IO.File]::Open((Join-Path $work '.science-update.lock'),'Open','ReadWrite','None');try{Reject {Invoke-SciencePackageRepair $layout $tx Apply {return $true}}}finally{$lease.Dispose()}
    [void][IO.Directory]::CreateDirectory($backup);Write-ScienceTransactionJson (Join-Path $backup 'journal.json') @{status='moving'};Reject {Assert-ScienceRepairSettled $layout}
    [IO.File]::Delete((Join-Path $prefix 'Library/bin/fixture.dll'));Reject {Assert-ScienceNativePayload $prefix @{pkg=$after}}
    Write-Host 'PASS Windows package recovery: preview, cancellation, corrupt records, path containment, payload drift, apply, restore, exclusive lock, interrupted repair, missing DLL.'
}finally{if([IO.Directory]::Exists($work)){Remove-Item -LiteralPath $work -Recurse -Force}}
