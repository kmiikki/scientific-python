# Read-only validation with a native payload reader and isolated runtime children.
function Test-ScienceValidationPulse {
    param($State,[string]$Detail,[switch]$Deferred)
    if($State.KeysAvailable){
        while([Console]::KeyAvailable){
            $key=[Console]::ReadKey($true)
            if($key.Key -eq [ConsoleKey]::Escape -or
                ($key.Key -eq [ConsoleKey]::C -and ($key.Modifiers -band [ConsoleModifiers]::Control))){
                $State.Cancelled=$true
            }
        }
    }
    if($State.Cancelled -and -not $Deferred){throw [OperationCanceledException]::new()}
    if($State.Clock.Elapsed.TotalSeconds -ge $State.NextPulse){
        Write-Host ('  {0} | elapsed {1}' -f $Detail,(Format-ScienceElapsed $State.Clock.Elapsed))
        $State.NextPulse=$State.Clock.Elapsed.TotalSeconds+2
    }
}

function Set-ScienceValidationPhase {
    param($State,[string]$Name,[string]$Status)
    $now=$State.Clock.Elapsed.TotalSeconds
    $row=$State.Report.validation.stages[$Name]
    if($Status -eq 'RUNNING'){
        $State.Phase=$Name
        $State.Started=$now
        $State.NextPulse=$now+2
    }else{
        $row.elapsed_seconds=[Math]::Round($now-$State.Started,3)
    }
    $row.status=$Status
    $State.Report.validation.elapsed_seconds=[Math]::Round($now,3)
    Write-Host ("{0}: {1} (elapsed {2})" -f $Name,$Status,(Format-ScienceElapsed $State.Clock.Elapsed))
    Write-ScienceTransactionJson $State.Output $State.Report
}

function Invoke-ScienceValidationProbe {
    param($State,[string]$Python,[string[]]$Arguments,[hashtable]$Environment,[int]$Timeout)
    $shared=Get-ScienceSharedDirectory
    $cancel=Join-Path $State.Workspace 'cancel'
    $args=@('-IB',(Join-Path $shared 'science_validation.py'),'--cancel-file',$cancel,'--timeout',"$Timeout")+$Arguments
    $envMap=$Environment.Clone()
    $envMap.TEMP=$State.Workspace
    $envMap.TMP=$State.Workspace
    $envMap.PYTHONUNBUFFERED='1'
    $envMap.MPLCONFIGDIR=Join-Path $State.Workspace 'mpl'
    $envMap.IPYTHONDIR=Join-Path $State.Workspace 'ipython'
    $envMap.JUPYTER_RUNTIME_DIR=Join-Path $State.Workspace 'jupyter'
    $tick={
        Test-ScienceValidationPulse $State $State.Phase -Deferred
        if($State.Cancelled -and -not [IO.File]::Exists($cancel)){[IO.File]::WriteAllText($cancel,'cancel')}
    }
    $native=Invoke-ScienceNative $Python $args $envMap -Console -OnWait $tick
    if($native.ExitCode -eq 130){$State.Cancelled=$true}
    return $native.ExitCode
}

function Invoke-ScienceValidation {
    param([string]$Mode,[string]$OutputDirectory,[Diagnostics.Stopwatch]$Clock)
    if(-not $OutputDirectory){
        $OutputDirectory=Join-Path $PSScriptRoot ('diagnostics-'+(Get-Date -Format 'yyyyMMdd-HHmmssfff'))
    }
    Assert-ScienceTransactionPath $OutputDirectory
    [void][IO.Directory]::CreateDirectory($OutputDirectory)
    $stages=[ordered]@{}
    foreach($name in 'Environment inventory','Package metadata','Payload integrity','Runtime validation','Spyder automated desktop','Workspace cleanup','Diagnostic report'){
        $stages[$name]=@{status='NOT TESTED';elapsed_seconds=$null}
    }
    $report=@{schema=12;release=$ScienceRelease.InstallerVersion;environment_found=$false;runtime_status='NOT TESTED'
        os_version=[Environment]::OSVersion.Version.ToString();powershell=$PSVersionTable.PSVersion.ToString()
        package_database_status='NOT TESTED';collection_status='RUNNING'
        validation=@{status='RUNNING';elapsed_seconds=0;stages=$stages;interrupted_phase=$null}}
    $state=@{Report=$report;Output=(Join-Path $OutputDirectory 'diagnostics.json');Clock=$Clock;Phase=$null
        Started=0;NextPulse=0;NextCheckpoint=0;Workspace=$null;KeysAvailable=$false;Cancelled=$false}
    $restoreConsole=$false
    try {
        Set-ScienceValidationPhase $state 'Environment inventory' RUNNING
        $layout=Resolve-ExistingScienceLayout -Mode $Mode -Interactive
        if(-not $layout){throw 'No Science environment was found.'}
        try {
            if(-not [Console]::IsInputRedirected){
                $priorConsole=[Console]::TreatControlCAsInput
                [Console]::TreatControlCAsInput=$true
                $restoreConsole=$state.KeysAvailable=$true
                Write-Host 'Press Ctrl+C or Esc to cancel Validation and save its results.'
            }
        }catch [System.IO.IOException]{}
        $report.environment_found=$true
        $report.mode=$layout.Mode
        $report.safe_paths=[bool](Test-SafeMicromambaPath $layout.Root)
        Assert-ScienceTransactionPath $layout.Science
        Assert-ScienceRegularPath $layout.Micromamba
        if((Get-ScienceFileSha256 $layout.Micromamba) -cne $ScienceRelease.MicromambaSha256){
            throw 'The verified Micromamba executable is unavailable.'
        }
        $inventory=Get-ScienceCleanupInventory $ScienceRelease.MicromambaSha256
        $report.micromamba_inventory=@($inventory.Roots | ForEach-Object {
            @{layout=$_.Mode;exe_hash_verified=$_.VerifiedExecutable;environment_count=$_.Environments.Count;unknown_count=$_.Unknown.Count}
        })
        $report.external_registration_count=@($inventory.External).Count
        $report.inventory_problem_count=@($inventory.Problems).Count
        Test-ScienceValidationPulse $state 'Environment inventory'
        Set-ScienceValidationPhase $state 'Environment inventory' PASS
        Set-ScienceValidationPhase $state 'Package metadata' RUNNING
        $problems=[Collections.Generic.List[string]]::new()
        try {Assert-ScienceRegularPath (Join-Path $layout.Science 'conda-meta/history')}
        catch {$problems.Add('invalid-history')}
        $metadataPulse={param($count) Test-ScienceValidationPulse $state "Package metadata | records read $count"}
        $records=Get-ScienceRecords $layout.Science $problems -Progress $metadataPulse
        $report.packages=@(foreach($row in ($records.Values | Sort-Object name)){
            @{name=$row.name;version=$row.version;build=$row.build;subdir=$row.subdir}
        })
        $report.package_database_status=if($problems.Count){'REPAIR_REQUIRED'}else{'PASS'}
        $report.package_database_issues=@($problems.ToArray())
        Set-ScienceValidationPhase $state 'Package metadata' $(if($problems.Count){'FAIL'}else{'PASS'})
        Set-ScienceValidationPhase $state 'Payload integrity' RUNNING
        $state.NextCheckpoint=$state.Clock.Elapsed.TotalSeconds+10
        $payloadPulse={
            param($scanner,$package)
            # Keep partial counters even when cancellation is observed between batches.
            $save=$state.Clock.Elapsed.TotalSeconds -ge $state.NextPulse
            $detail="Payload integrity | $package | packages $($scanner.PackagesProcessed)/$($records.Count) | hashes $($scanner.HashesRead) | unverified $($scanner.Unverified) | differences $($scanner.Differences)"
            Test-ScienceValidationPulse $state $detail -Deferred
            if($save -or $state.Cancelled -or $state.Clock.Elapsed.TotalSeconds -ge $state.NextCheckpoint){
                $report.payload_audit=Get-SciencePayloadSnapshot $scanner $records.Count
            }
            if($state.Clock.Elapsed.TotalSeconds -ge $state.NextCheckpoint){
                $report.validation.elapsed_seconds=[Math]::Round($state.Clock.Elapsed.TotalSeconds,3)
                Write-ScienceTransactionJson $state.Output $report
                $state.NextCheckpoint=$state.Clock.Elapsed.TotalSeconds+10
            }
            if($state.Cancelled){throw [OperationCanceledException]::new()}
        }
        $report.payload_audit=Get-ScienceDeepPayloadReport $layout.Science $records -Progress $payloadPulse
        $payloadStatus=if($report.payload_audit.differences){'FAIL'}else{'PASS'}
        if($payloadStatus -eq 'FAIL'){
            $report.package_database_status='REPAIR_REQUIRED'
            $report.package_database_issues+=@('payload-differences-need-review')
        }
        Set-ScienceValidationPhase $state 'Payload integrity' $payloadStatus
        Test-ScienceValidationPulse $state 'Payload integrity'

        Set-ScienceValidationPhase $state 'Runtime validation' RUNNING
        $python=Join-Path $layout.Science 'python.exe'
        Assert-ScienceRegularPath $python
        $state.Workspace=Join-Path ([IO.Path]::GetTempPath()) ('science-validation-'+[Guid]::NewGuid().ToString('N'))
        Assert-ScienceTransactionPath $state.Workspace
        [void][IO.Directory]::CreateDirectory($state.Workspace)
        $path=Get-ScienceSpyderPath -OriginalPath $env:Path -Science $layout.Science
        $environment=@{PATH=$path;CONDA_PREFIX=$layout.Science
            MAMBA_EXE=$layout.Micromamba;CONDA_EXE=$layout.Micromamba
            MAMBA_ROOT_PREFIX=$layout.Root;CONDA_PKGS_DIRS=$layout.Pkgs}
        $runtimePath=Join-Path $OutputDirectory 'runtime.json'
        Write-ScienceTransactionJson $runtimePath @{success=$false;checks=@{};status='NOT TESTED'}
        $probe=Join-Path $PSScriptRoot 'science-runtime-check.py'
        $code=Invoke-ScienceValidationProbe $state $python @($probe,'--prefix',$layout.Science,'--output',$runtimePath,'--progress') $environment 900
        $report.runtime_probe_exit=$code
        $runtime=Read-ScienceJson $runtimePath
        $report.runtime_checks=$runtime.checks
        $report.opencl=$runtime.opencl
        if($runtime.optional.pytorch){
            $report.pytorch_runtime=$runtime.optional.pytorch
            $report.pytorch_runtime.PSObject.Properties.Remove('device_name')
        }
        if($runtime.optional.cuda_toolchain){$report.cuda_toolchain=$runtime.optional.cuda_toolchain}
        if($state.Cancelled){throw [OperationCanceledException]::new()}
        $report.runtime_status=if($code -eq 0 -and $runtime.success -eq $true){'PASS'}
            elseif($runtime.status -ceq 'BLOCKED'){'BLOCKED'}else{'FAIL'}
        if($report.runtime_status -eq 'BLOCKED'){
            Write-Host 'CUDA development validation is incomplete. See the blocked checks and their reasons in the report.'
        }
        Set-ScienceValidationPhase $state 'Runtime validation' $report.runtime_status
        $report.validation_seconds=$stages['Runtime validation'].elapsed_seconds

        Set-ScienceValidationPhase $state 'Spyder automated desktop' RUNNING
        $desktopPath=Join-Path $OutputDirectory 'spyder-desktop.json'
        Write-ScienceTransactionJson $desktopPath @{status='NOT TESTED'; checks=@{}}
        $desktop=Join-Path (Get-ScienceSharedDirectory) 'science_spyder_desktop.py'
        $code=Invoke-ScienceValidationProbe $state $python @($desktop,'--output',$desktopPath) $environment 210
        $report.spyder_desktop=Read-ScienceJson $desktopPath
        if($state.Cancelled){throw [OperationCanceledException]::new()}
        $desktopStatus=if($code -eq 0 -and $report.spyder_desktop.status -eq 'PASS'){'PASS'}
                       elseif($code -eq 2 -and $report.spyder_desktop.status -eq 'SKIP'){'SKIP'}else{'FAIL'}
        Set-ScienceValidationPhase $state 'Spyder automated desktop' $desktopStatus
    } catch [OperationCanceledException] {
        $report.validation.interrupted_phase=$state.Phase
        if($state.Phase -eq 'Runtime validation'){$report.runtime_status='INTERRUPTED'}
        Set-ScienceValidationPhase $state $state.Phase INTERRUPTED
    } catch {
        $report.validation.error_type=$_.Exception.GetType().Name
        if($state.Phase -eq 'Runtime validation'){$report.runtime_status='PROBE_FAILED'}
        Write-Warning $_.Exception.Message
        Set-ScienceValidationPhase $state $state.Phase FAIL
    } finally {
        if($restoreConsole){[Console]::TreatControlCAsInput=$priorConsole}
        Set-ScienceValidationPhase $state 'Workspace cleanup' RUNNING
        $cleanup='SKIP'
        if($state.Workspace){
            try{
                Assert-ScienceTransactionPath $state.Workspace
                if([IO.Directory]::Exists($state.Workspace)){[IO.Directory]::Delete($state.Workspace,$true)}
                $cleanup='PASS'
            }catch{
                $cleanup='FAIL'
                $report.validation.remaining_workspace=$state.Workspace
                Write-Warning "Could not remove the Validation workspace: $($state.Workspace)"
            }
        }
        Set-ScienceValidationPhase $state 'Workspace cleanup' $cleanup
    }
    Set-ScienceValidationPhase $state 'Diagnostic report' RUNNING
    $statuses=@($stages.Values | ForEach-Object {$_.status})
    $status=if('FAIL' -in $statuses){'FAIL'}elseif($state.Cancelled){'INTERRUPTED'}elseif('BLOCKED' -in $statuses){'BLOCKED'}
            elseif($stages['Spyder automated desktop'].status -eq 'PASS'){'PASS'}else{'MANUAL VERIFICATION REQUIRED'}
    $report.validation.status=$status
    $report.collection_status=if($state.Cancelled){'INTERRUPTED'}else{'SUCCESS'}
    $report.report_exit=switch($status){'PASS'{0} 'FAIL'{1} default{2}}
    Set-ScienceValidationPhase $state 'Diagnostic report' PASS
    if($report.payload_audit){
        $row=$report.payload_audit
        Write-Host "Packages processed: $($row.packages_processed)/$($row.package_count) | hashes read: $($row.hashes_read) | unverified: $($row.unverified_entries) | differences: $($row.differences)"
    }
    Write-Host ("Validation: {0} | total {1}" -f $status,(Format-ScienceElapsed $Clock.Elapsed))
    Write-Host "Report: $($state.Output)"
    return $report.report_exit
}
