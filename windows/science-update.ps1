# Native package management and state for the selected Windows Science prefix.
function New-ScienceBlockingIssue {
    param([string]$Path,[string]$Purpose,[string]$Code,[string]$Problem,[string]$Action,[switch]$Access)
    $owner=$null;$permissions=$null;$expected=$null
    if($Access){
        $expected='The current user needs the access required for this operation under the existing Windows ACL.'
        try{
            $acl=Get-Acl -LiteralPath $Path -ErrorAction Stop
            $owner=$acl.Owner
            $permissions=@($acl.Access | ForEach-Object {"$($_.IdentityReference) $($_.AccessControlType) $($_.FileSystemRights)"})
        }catch{}
    }
    return [pscustomobject]@{path=[IO.Path]::GetFullPath($Path);purpose=$Purpose;code=$Code;problem=$Problem;
        action=$Action;owner=$owner;permissions=$permissions;expected_permissions=$expected;
        repair_reason='The installer could not safely resolve this condition.';modified=$false}
}

function Throw-SciencePreflight {
    param([object[]]$Issues)
    $errorRecord=[InvalidOperationException]::new((@($Issues | ForEach-Object {"$($_.problem) ($($_.path))"}) -join '; '))
    $errorRecord.Data['ScienceIssues']=$Issues
    throw $errorRecord
}

function Write-SciencePreflightFailure {
    param([Exception]$Failure,[string]$Operation='UPDATE')
    $issues=$Failure.Data['ScienceIssues']
    if(-not $issues){return $false}
    $preTransaction=$Operation -eq 'UPDATE' -and -not $Failure.Data['ScienceNativeStarted']
    Write-Host "`n$Operation BLOCKED"
    Write-Host ('=' * 60)
    Write-Host "`nBlocking issues: $($issues.Count)"
    $index=0
    foreach($issue in $issues){
        $index++
        Write-Host "`n[$index/$($issues.Count)] $($issue.purpose)"
        Write-Host ('-' * 60)
        Write-Host "Path:`n  $($issue.path)`n`nProblem:`n  $($issue.problem)"
        if($issue.owner){Write-Host "Current owner: $($issue.owner)"}
        if($issue.permissions){Write-Host ('Current permissions: '+($issue.permissions -join '; '))}
        if($issue.expected_permissions){Write-Host "Expected access: $($issue.expected_permissions)"}
        Write-Host "`nAutomatic repair: No change made.`n  $($issue.repair_reason)"
        Write-Host "`nRequired action:`n  $($issue.action)`n`nFile modified: No"
    }
    Write-Host ('=' * 60)
    if($preTransaction){
        Write-Host "Package transaction: NOT STARTED`nExisting environment: PRESERVED"
    }
    try{
        $folder=Join-Path $env:LOCALAPPDATA 'ScientificPython/logs'
        Assert-ScienceTransactionPath $folder
        $null=[IO.Directory]::CreateDirectory($folder)
        $report=Join-Path $folder ([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')+'.preflight.json')
        $value=@{operation=$Operation;status='BLOCKED';issues=@($issues)}
        if($preTransaction){$value.package_transaction='NOT STARTED';$value.existing_environment='PRESERVED'}
        Write-ScienceTransactionJson $report $value
        Write-Host "`nLocal diagnostic report:`n  $report"
    }catch{Write-Host "`nCould not save the local diagnostic report: $($_.Exception.Message)"}
    Write-Host ('=' * 60)
    return $true
}

function Assert-ScienceTransactionPath {
    param([string]$Path,[string]$Purpose='Installer path')
    $absolute=[IO.Path]::GetFullPath($Path)
    $paths=[Collections.Generic.Stack[string]]::new()
    $cursor=$absolute
    while($cursor){
        $paths.Push($cursor)
        $cursor=[IO.Path]::GetDirectoryName($cursor)
    }
    foreach($cursor in $paths){
        if(-not (Test-Path -LiteralPath $cursor)){return}
        $item=Get-Item -LiteralPath $cursor -Force -ErrorAction Stop
        if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){
            Throw-SciencePreflight (New-ScienceBlockingIssue $cursor $Purpose 'redirected_path' 'Redirected installer path or reparse point.' 'Select the original local path. Use menu D to review the selected installation.')
        }
        if($cursor -ine $absolute -and -not $item.PSIsContainer){
            Throw-SciencePreflight (New-ScienceBlockingIssue $cursor $Purpose 'wrong_file_type' 'A path component must be a directory.' 'Use menu D to verify the selected path. Keep the existing file.')
        }
    }
}

function Assert-ScienceUpdatePaths {
    param($Layout,[string]$Configuration=(Get-ScienceConfigurationPath))
    $resources=@(
        @{path=$Layout.Root;purpose='Micromamba root';directory=$true},
        @{path=$Layout.Pkgs;purpose='Micromamba package cache';directory=$true},
        @{path=$Layout.Envs;purpose='Micromamba environments directory';directory=$true},
        @{path=$Layout.Tmp;purpose='Micromamba temporary directory';directory=$true},
        @{path=$Layout.Bin;purpose='Micromamba executables directory';directory=$true},
        @{path=$Layout.Science;purpose='Science environment';directory=$true},
        @{path=$Layout.State;purpose='Installer preparation state';directory=$false},
        @{path=$Layout.Micromamba;purpose='Micromamba executable';directory=$false},
        @{path=(Join-Path $Layout.Root '.science-update.lock');purpose='Installer lock';directory=$false},
        @{path=$Configuration;purpose='Installer package settings';directory=$false},
        @{path=(Get-SciencePackageListPath $Configuration);purpose='Editable package list';directory=$false}
    )
    $issues=@()
    foreach($resource in $resources){
        if(-not $resource.path){continue}
        try{
            Assert-ScienceTransactionPath $resource.path $resource.purpose
            if(Test-Path -LiteralPath $resource.path){
                $item=Get-Item -LiteralPath $resource.path -Force -ErrorAction Stop
                if([bool]$item.PSIsContainer -ne $resource.directory){
                    $type=if($resource.directory){'directory'}else{'file'}
                    $issues+=New-ScienceBlockingIssue $resource.path $resource.purpose 'wrong_file_type' "Expected a $type." 'Verify the original resource using menu D. Keep the existing entry.'
                }
            }
        }catch{
            if($_.Exception.Data['ScienceIssues']){$issues+=@($_.Exception.Data['ScienceIssues'])}
            else{$issues+=New-ScienceBlockingIssue $resource.path $resource.purpose 'inaccessible_path' $_.Exception.Message 'Review access to the selected resource and retry.' -Access}
        }
    }
    if($issues.Count){
        Throw-SciencePreflight @($issues | Group-Object path,code | ForEach-Object {$_.Group[0]})
    }
}

function Open-ScienceInstallerLock {
    param([string]$Path,[IO.FileMode]$Mode=[IO.FileMode]::OpenOrCreate)
    Assert-ScienceTransactionPath $Path 'Installer lock'
    try{return [IO.File]::Open($Path,$Mode,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)}
    catch{
        $cause=$_.Exception.GetBaseException()
        $active=($cause.HResult -band 0xffff) -in @(32,33)
        $action=if($active){'Wait for the other installer to finish and retry. Leave its lock file in place.'}
                else{'Review access to this lock and its directory using menu D. Keep the existing file.'}
        $code=if($active){'installer_lock_active'}else{'installer_lock_open_failed'}
        $problem=if($active){'The installer lock is already held.'}else{$cause.Message}
        Throw-SciencePreflight (New-ScienceBlockingIssue $Path 'Installer lock' $code $problem $action -Access:(-not $active))
    }
}
function Get-ScienceTextDigest {
    param([string]$Text)
    $sha=[Security.Cryptography.SHA256]::Create()
    try {return [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Text))).Replace('-','').ToLowerInvariant()} finally {$sha.Dispose()}
}

function Write-ScienceTransactionJson {
    param([string]$Path,$Value)
    Assert-ScienceTransactionPath $Path
    Set-ScienceAtomicBytes $Path ((New-Object Text.UTF8Encoding($false)).GetBytes(($Value|ConvertTo-Json -Depth 64)+"`n"))
}

function Get-SciencePreparedInstallationState {
    param($Layout)
    Assert-ScienceTransactionPath $Layout.State 'Installer preparation state'
    try{$state=Read-ScienceJson $Layout.State}
    catch{
        Throw-SciencePreflight (New-ScienceBlockingIssue $Layout.State 'Installer preparation state' 'invalid_state' $_.Exception.Message 'Use menu D or run Windows preparation for the original layout.')
    }
    if(-not $state.user_sid -or $state.user_sid -cne $Layout.Sid -or $state.layout_mode -cne $Layout.Mode -or
        $state.root -ine $Layout.Root -or $state.micromamba -ine $Layout.Micromamba){
        Throw-SciencePreflight (New-ScienceBlockingIssue $Layout.State 'Installer preparation state' 'state_scope' 'The preparation state does not identify this user, layout and Micromamba root.' 'Select the original prepared layout or run Windows preparation from menu 1.')

    }
    return $state
}

function Set-ScienceAtomicBytes {
    param([string]$Path,[byte[]]$Bytes)
    $stage=$Path+'.science-stage-'+[Guid]::NewGuid().ToString('N')
    try {
        [IO.File]::WriteAllBytes($stage,$Bytes)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($stage,$Path,[NullString]::Value) }
        else { [IO.File]::Move($stage,$Path) }
    } finally { if ([IO.File]::Exists($stage)) { [IO.File]::Delete($stage) } }
}
function Get-SciencePythonIsolationFiles {
    param([string]$Prefix)
    $shared=Get-ScienceSharedDirectory
    $file=Join-Path $Prefix 'etc/conda/env_vars.d/scientific-python.json'
    $source=Join-Path $shared 'science-python-env.json'
    $state=Join-Path $Prefix 'conda-meta/state'
    $policy=Read-ScienceJson $source
    $files=@(
        @{Path=(Join-Path $Prefix 'pyvenv.cfg');Source=(Join-Path $shared 'science-pyvenv.cfg')}
        @{Path=$file;Source=$source}
    )
    foreach($row in $files){
        Assert-ScienceTransactionPath $row.Path
        if(Test-Path -LiteralPath $row.Path){
            Assert-ScienceRegularPath $row.Path
            if((Get-ScienceFileSha256 $row.Path) -cne (Get-ScienceFileSha256 $row.Source)){
                throw ('Foreign Python isolation file is preserved: '+$row.Path)
            }
        }
    }
    $folder=Split-Path -Parent $file
    $inputs=@(if(Test-Path -LiteralPath $folder){
        Get-ChildItem -LiteralPath $folder -Filter '*.json' -File -ErrorAction Stop |
            Where-Object {$_.FullName -ine $file} | ForEach-Object {$_.FullName}
    })
    Assert-ScienceTransactionPath $state
    if(Test-Path -LiteralPath $state){$inputs+=,$state}
    foreach($path in $inputs){
        $data=Read-ScienceJson $path
        if($path -ieq $state){$data=$data.env_vars}
        foreach($var in $data.PSObject.Properties){
            $expected=$policy.PSObject.Properties[$var.Name]
            if($expected -and ($var.Value -cne $expected.Value -or $var.Value -isnot [string])){
                throw ('Conflicting Science Python isolation variable in '+$path)
            }
        }
    }
    return $files
}
function Install-SciencePythonIsolation {
    param([string]$Prefix)
    foreach($row in Get-SciencePythonIsolationFiles $Prefix){
        if([IO.File]::Exists($row.Path)){continue}
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $row.Path))
        Set-ScienceAtomicBytes $row.Path ([IO.File]::ReadAllBytes($row.Source))
    }
}
function Start-ScienceGtkGuard {
    param($Layout,$Records)
    $hook=Join-Path $Layout.Science 'Scripts/.librsvg-pre-unlink.bat'
    $backup=Join-Path $Layout.Tmp 'librsvg-hook.science-original'
    if(-not [IO.File]::Exists($hook) -and -not [IO.File]::Exists($backup)){return}
    $disable=[Text.Encoding]::ASCII.GetBytes("@echo off`r`nrem Scientific Python: rebuild the legacy pixbuf cache after linking.`r`nexit /b 0`r`n")
    $guardHash=Get-ScienceTextDigest ([Text.Encoding]::ASCII.GetString($disable))
    $approved=@((Read-ScienceJson (Join-Path $PSScriptRoot 'gtk-hooks-approved.json')) | ForEach-Object {$_.sha256})
    if([IO.File]::Exists($backup)){
        Assert-ScienceRegularPath $backup
        if($approved -cnotcontains (Get-ScienceFileSha256 $backup)){
            throw 'The retained GTK hook copy needs manual review.'
        }
        if([IO.File]::Exists($hook)){
            Assert-ScienceRegularPath $hook
            if((Get-ScienceFileSha256 $hook) -ceq $guardHash){
                Set-ScienceAtomicBytes $hook ([IO.File]::ReadAllBytes($backup))
            }
        }
        [IO.File]::Delete($backup)
    }
    if(-not [IO.File]::Exists($hook) -or -not $Records.ContainsKey('librsvg')){return}
    Assert-ScienceRegularPath $hook
    $hash=Get-ScienceFileSha256 $hook
    if($approved -cnotcontains $hash){
        Write-Warning 'The current GTK unlink hook is outside the legacy workaround. Micromamba will run the package hook normally.'
        return
    }
    Assert-ScienceTransactionPath $backup
    $original=[IO.File]::ReadAllBytes($hook)
    Set-ScienceAtomicBytes $backup $original
    Set-ScienceAtomicBytes $hook $disable
    return @{Path=$hook;Original=$original;GuardHash=$guardHash;Backup=$backup}
}

function Stop-ScienceGtkGuard {
    param($Guard,$Layout)
    if([IO.File]::Exists($Guard.Path)){
        Assert-ScienceRegularPath $Guard.Path
        if((Get-ScienceFileSha256 $Guard.Path) -ceq $Guard.GuardHash){
            Set-ScienceAtomicBytes $Guard.Path $Guard.Original
        }
    }
    [IO.File]::Delete($Guard.Backup)
}
function Update-SciencePixbufCache {
    param($Layout)
    $exe=Join-Path $Layout.Science 'Library\bin\gdk-pixbuf-query-loaders.exe'
    if (-not [IO.File]::Exists($exe)) {
        if ((Get-ScienceRecords $Layout.Science).ContainsKey('gdk-pixbuf')) { throw 'Registered GDK Pixbuf executable is missing.' }
        return
    }
    $moduleRoot=Join-Path $Layout.Science 'Library\lib\gdk-pixbuf-2.0\2.10.0'
    $result=Invoke-ScienceNative $exe @('--update-cache') @{Path=((Join-Path $Layout.Science 'Library\bin')+';'+$env:Path);GDK_PIXBUF_MODULEDIR=(Join-Path $moduleRoot 'loaders');GDK_PIXBUF_MODULE_FILE=(Join-Path $moduleRoot 'loaders.cache')}
    if ($result.ExitCode -ne 0 -or -not [IO.File]::Exists((Join-Path $moduleRoot 'loaders.cache'))) { throw 'GDK Pixbuf cache validation failed after linking; no DLLs were copied.' }
    foreach ($svg in @(Get-ChildItem -LiteralPath (Join-Path $moduleRoot 'loaders') -Filter '*svg.dll' -File -ErrorAction SilentlyContinue)) {
        if (-not [IO.File]::ReadAllText((Join-Path $moduleRoot 'loaders.cache')).Contains($svg.Name)) { throw 'SVG loader was not registered in the final cache.' }
    }
}
function Assert-ScienceNotInUse {
    param($Layout)
    $prefix=[IO.Path]::GetFullPath($Layout.Science).TrimEnd('')
    if($env:CONDA_PREFIX -and [IO.Path]::GetFullPath($env:CONDA_PREFIX).TrimEnd('') -ieq $prefix){
        throw 'Deactivate Science before installing or updating.'
    }
    foreach($process in @(Get-CimInstance Win32_Process -ErrorAction Stop)){
        if($process.ExecutablePath -and ([string]$process.ExecutablePath).StartsWith($prefix+'',[StringComparison]::OrdinalIgnoreCase)){
            throw 'Close Science/Spyder/Python processes before installing or updating.'
        }
        if($process.CommandLine -and $process.Name -match '^(micromamba|conda|_conda|python)\.exe$' -and
            ($process.CommandLine.IndexOf($prefix,[StringComparison]::OrdinalIgnoreCase) -ge 0 -or
             $process.CommandLine.IndexOf((Join-Path $Layout.Root '.science-cuda-solver/work'),[StringComparison]::OrdinalIgnoreCase) -ge 0)){
            throw 'Another package manager is using the selected Science prefix. Wait for it to finish.'
        }
    }
}

function Get-ScienceNvidiaCudaHardware {
    $nvidia=Get-Command nvidia-smi.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if(-not $nvidia){throw 'PyTorch CUDA requires nvidia-smi and a working NVIDIA driver.'}
    $driver=Invoke-ScienceNative $nvidia.Source @('--query','-u','-x') -Status 'Checking the NVIDIA driver CUDA capability'
    $devices=Invoke-ScienceNative $nvidia.Source @('--query-gpu=compute_cap','--format=csv,noheader') -Status 'Checking GPU compute capability'
    $versionMatches=[regex]::Matches($driver.Stdout,'<cuda_version>\s*([1-9]\d*\.\d+)\s*</cuda_version>')
    $releaseMatches=[regex]::Matches($driver.Stdout,'<driver_version>\s*([1-9]\d*(?:\.\d+){1,3})\s*</driver_version>')
    $capabilities=@($devices.Stdout.Trim() -split '\r?\n' | ForEach-Object {$_.Trim()})
    if($driver.ExitCode -ne 0 -or $devices.ExitCode -ne 0 -or $versionMatches.Count -ne 1 -or $releaseMatches.Count -ne 1 -or
        -not $capabilities.Count -or @($capabilities|Where-Object {$_ -cnotmatch '^[1-9]\d*\.\d+$'}).Count){
        throw 'The NVIDIA driver capability and GPU compute capability could not be verified.'
    }
    $architecture=$capabilities|Sort-Object {[version]$_}|Select-Object -First 1
    return [pscustomobject]@{
        Driver=$versionMatches[0].Groups[1].Value;Architecture=$architecture
        DriverRelease=$releaseMatches[0].Groups[1].Value
    }
}
function Get-ScienceCudaVirtualPackages {
    param($Layout,[hashtable]$Overrides=@{})
    $environment=@{MAMBA_ROOT_PREFIX=$Layout.Root;CONDA_PKGS_DIRS=$Layout.Pkgs}
    foreach($name in $Overrides.Keys){$environment[$name]=$Overrides[$name]}
    $info=Invoke-ScienceNative $Layout.Micromamba @('info','--no-rc','-r',$Layout.Root,'--json') $environment -Status 'Checking Micromamba CUDA virtual packages and CEP 46 support'
    if($info.ExitCode -ne 0){throw 'Could not verify CUDA compatibility in Micromamba.'}
    $result=@{}
    foreach($row in (ConvertFrom-ScienceTransactionJson $info.Stdout).'virtual packages'){
        if($row -cmatch '^(__cuda|__cuda_arch)=([1-9]\d*\.\d+)=0$'){
            $name=$Matches[1]
            if($result.ContainsKey($name)){throw 'Micromamba reported ambiguous CUDA virtual packages.'}
            $result[$name]=$Matches[2]
        }
    }
    return $result
}
function Get-ScienceCudaSolverSettings {
    param($Layout)
    $hardware=Get-ScienceNvidiaCudaHardware
    $driver=$hardware.Driver
    $architecture=$hardware.Architecture
    $native=Get-ScienceCudaVirtualPackages $Layout
    $overrides=@{}
    if($native['__cuda'] -cne $driver){$overrides['CONDA_OVERRIDE_CUDA']=$driver}
    if($native.ContainsKey('__cuda_arch') -and $native['__cuda_arch'] -cne $architecture){
        throw 'Micromamba GPU architecture disagrees with the detected hardware.'
    }
    if($overrides.Count){
        $verified=Get-ScienceCudaVirtualPackages $Layout $overrides
        if($verified['__cuda'] -cne $driver){throw 'Micromamba could not verify the NVIDIA driver CUDA capability.'}
        if($verified['__cuda_arch'] -cne $native['__cuda_arch']){
            throw 'Micromamba returned a CUDA architecture different from the verified hardware.'
        }
    }
    $driverVersion=[version]$driver
    # NVIDIA documents CUDA 13 minor compatibility for R580 and newer.
    $minorLimit=if($driverVersion.Major -eq 13 -and ([version]$hardware.DriverRelease).Major -ge 580){'14.0'}else{$null}
    Write-Host "NVIDIA driver CUDA $driver; minimum detected GPU compute capability $architecture."
    if($overrides.Count){
        $detail=@($overrides.Keys|Sort-Object|ForEach-Object {"$_=$($overrides[$_])"}) -join ', '
        Write-Host "Using verified hardware values in Micromamba subprocesses: $detail"
    }
    return [pscustomobject]@{
        Driver=$driver;Architecture=$architecture
        RuntimeLimit="$($driverVersion.Major).$($driverVersion.Minor+1)";MinorLimit=$minorLimit;Overrides=$overrides
        NativeArch=$native.ContainsKey('__cuda_arch')
    }
}
function ConvertTo-ScienceVersion {
    param([string]$Text)
    if ($Text -notmatch '^\d+\.\d+(?:\.\d+)?(?:\.\d+)?$') { throw 'Unreviewed non-stable package version.' }
    $parts=@($Text.Split('.')); while ($parts.Count -lt 4) { $parts += '0' }
    return [version]($parts -join '.')
}

function Assert-ScienceCudaSolution {
    param($After,$Cuda,[switch]$Probe)
    $runtime=$After['cuda-version']
    $minimum=$After['cuda-arch'].version
    if(-not $minimum -or (ConvertTo-ScienceVersion $minimum) -gt (ConvertTo-ScienceVersion $Cuda.Architecture)){
        throw 'The planned CUDA packages lack a verified compatible GPU compute capability.'
    }
    if(-not $runtime.version){throw 'The planned CUDA packages lack a runtime version record.'}
    if((ConvertTo-ScienceVersion $runtime.version) -lt (ConvertTo-ScienceVersion $Cuda.RuntimeLimit)){return $false}
    if(-not $Cuda.MinorLimit -or (ConvertTo-ScienceVersion $runtime.version) -ge (ConvertTo-ScienceVersion $Cuda.MinorLimit)){
        throw 'The planned CUDA runtime exceeds the verified driver capability.'
    }
    $condaForge='^https://conda\.anaconda\.org/conda-forge'
    $known=$runtime.url -cmatch ($condaForge+'/(?:win-64|noarch)/cuda-version-[^/?#]+$') -and
        $runtime.constrains -ccontains '__cuda >=13'
    $knownCached=$Probe -and -not $runtime.url -and
        $runtime.base_url -cmatch ($condaForge+'(?:/(?:win-64|noarch))?$')
    if(-not $known -and -not $knownCached){throw 'The CUDA runtime lacks verified conda-forge minor-version compatibility.'}
    return $true
}

function Format-ScienceElapsed([TimeSpan]$Elapsed){
    return ('{0:00}:{1:00}:{2:00}' -f [Math]::Floor($Elapsed.TotalHours),$Elapsed.Minutes,$Elapsed.Seconds)
}

function Invoke-ScienceNative {
    param([string]$Executable, [string[]]$Arguments, [hashtable]$Environment=@{},
        [switch]$Console, [int]$TimeoutSeconds=0, [string]$Status, [string]$StatusPath, [scriptblock]$OnWait)
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName=$Executable
    $info.Arguments=(@($Arguments | ForEach-Object { ConvertTo-ScienceWindowsArgument $_ }) -join ' ')
    $info.UseShellExecute=$false
    $info.CreateNoWindow=-not $Console
    $info.RedirectStandardOutput=-not $Console
    $info.RedirectStandardError=-not $Console
    foreach($name in @($info.EnvironmentVariables.Keys)){
        if($name -match '^(CONDA_|MAMBA_|CONDARC$|MAMBARC$|PYTHONHOME$|PYTHONPATH$|PYTHONUSERBASE$)'){
            $info.EnvironmentVariables.Remove([string]$name)
        }
    }
    foreach($name in $Environment.Keys){$info.EnvironmentVariables[$name]=[string]$Environment[$name]}
    $info.EnvironmentVariables['PYTHONNOUSERSITE']='1'
    $process=[Diagnostics.Process]::new()
    $process.StartInfo=$info
    $started=$false
    $clock=[Diagnostics.Stopwatch]::StartNew()
    $nextPulse=2
    if($Status){Write-Host "$Status. No user input is required."}
    try {
        $started=$process.Start()
        if(-not $started){throw "Could not start $Executable."}
        if(-not $Console){
            $out=$process.StandardOutput.ReadToEndAsync()
            $err=$process.StandardError.ReadToEndAsync()
        }
        while(-not $process.WaitForExit(250)){
            if($OnWait){& $OnWait}
            if($TimeoutSeconds -gt 0 -and $clock.Elapsed.TotalSeconds -ge $TimeoutSeconds){
                throw "Diagnostic process timed out: $Executable"
            }
            if($StatusPath -and [IO.File]::Exists($StatusPath)){
                try{
                    $share=[IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
                    $stream=[IO.File]::Open($StatusPath,'Open','Read',$share)
                    try{$changed=([IO.StreamReader]::new($stream)).ReadToEnd()}finally{$stream.Dispose()}
                }catch [IO.IOException]{$changed=$null}
                if($changed -and $changed -cne $Status){
                    $Status=$changed
                    Write-Host "$Status. No user input is required."
                    $nextPulse=$clock.Elapsed.TotalSeconds+2
                }
            }
            if($Status -and $clock.Elapsed.TotalSeconds -ge $nextPulse){
                Write-Host ("  {0} | elapsed {1}" -f $Status,(Format-ScienceElapsed $clock.Elapsed))
                $nextPulse=$clock.Elapsed.TotalSeconds+2
            }
        }
        if($Status){
            $outcome=if($process.ExitCode -eq 0){'done'}else{"exit $($process.ExitCode)"}
            Write-Host ("{0}: {1} ({2})" -f $Status,$outcome,(Format-ScienceElapsed $clock.Elapsed))
        }
        if($Console){return @{ExitCode=$process.ExitCode}}
        return @{ExitCode=$process.ExitCode;Stdout=$out.GetAwaiter().GetResult();Stderr=$err.GetAwaiter().GetResult()}
    } finally {
        if($started -and -not $process.HasExited){
            try {$process.Kill();$process.WaitForExit()} catch {Write-Warning 'The native subprocess could not be stopped.'}
        }
        $process.Dispose()
    }
}

function ConvertFrom-ScienceTransactionJson {
    param([string]$Output)
    return ConvertFrom-Json -InputObject $Output -ErrorAction Stop
}

function Get-ScienceMambaEnvironment {
    param($Layout, [hashtable]$Overrides=@{})
    $environment=@{MAMBA_ROOT_PREFIX=$Layout.Root; CONDA_PKGS_DIRS=$Layout.Pkgs;
        TEMP=$Layout.Tmp; TMP=$Layout.Tmp; MAMBA_ALWAYS_YES='false'; CONDA_ALWAYS_YES='false'}
    if($Layout.Mode -ceq 'Safe'){$environment.MAMBA_USE_SHARDED_REPODATA='false'}
    foreach($name in $Overrides.Keys){$environment[$name]=$Overrides[$name]}
    return $environment
}

function Get-ScienceRecords {
    param([string]$Prefix, $Problems=$null, [scriptblock]$Progress)
    $records=@{}
    if(-not [IO.Directory]::Exists($Prefix)){return $records}
    $meta=Join-Path $Prefix 'conda-meta'
    Assert-ScienceTransactionPath $meta
    if(-not [IO.Directory]::Exists($meta)){throw 'Science has no conda-meta directory.'}
    foreach($file in Get-ChildItem -LiteralPath $meta -Filter '*.json' -File -Force -ErrorAction Stop){
        try {
            $record=Read-ScienceJson $file.FullName
            if($record.name -cnotmatch '^[a-z0-9_][a-z0-9_.-]*$' -or
                $record.version -isnot [string] -or $record.build -isnot [string] -or
                $file.Name -cne "$($record.name)-$($record.version)-$($record.build).json" -or
                $records.ContainsKey($record.name)){
                throw 'Malformed or duplicate package record.'
            }
            $records[$record.name]=$record
        } catch {
            if($null -eq $Problems){throw ('Invalid or duplicate installed package record: '+$file.Name)}
            $Problems.Add('invalid-or-duplicate-record')
        }
        if($Progress){& $Progress $records.Count}
    }
    if(-not $records.Count){throw 'Science has no installed package records.'}
    return $records
}

function Get-SciencePrefixIdentity {
    param($Layout)
    Assert-ScienceTransactionPath $Layout.Science
    if(-not [IO.Directory]::Exists($Layout.Science)){return}
    . (Join-Path $PSScriptRoot 'science-root-removal.ps1')
    Initialize-ScienceRootNative
    return [ScienceRootNative]::Inspect($Layout.Science,$false).Substring(0,25)
}

function Get-ScienceLegacyFreshApproval {
    param($Layout,$State)
    if($State.finalization_stage -cne 'package-commit' -or $State.science_owner_id -or
        $State.approved_transaction -cnotmatch '^science-transaction-[0-9a-f]{32}$' -or
        $State.approved_lock_sha256 -cnotmatch '^[a-f0-9]{64}$'){
        return
    }
    $receipt=Join-Path (Join-Path $Layout.Tmp $State.approved_transaction) 'approved-lock.json'
    if(-not [IO.File]::Exists($receipt)){return}
    Assert-ScienceRegularPath $receipt
    if((Get-ScienceFileSha256 $receipt) -cne $State.approved_lock_sha256){return}
    $old=Read-ScienceJson $receipt
    if($old.schema -ne 1 -or $old.prefix -ine $Layout.Science -or $old.before -isnot [array] -or $old.before.Count){
        return
    }
    return $old
}

function Test-ScienceLegacyEmptyPrefix {
    param($Layout,$State)
    if(-not (Get-ScienceLegacyFreshApproval $Layout $State)){return $false}
    $meta=Join-Path $Layout.Science 'conda-meta'
    Assert-ScienceTransactionPath $meta
    if(-not [IO.Directory]::Exists($meta)){return $false}
    if(@(Get-ChildItem -LiteralPath $Layout.Science -Force | Where-Object Name -cne 'conda-meta').Count){return $false}
    return -not @(Get-ChildItem -LiteralPath $meta -Force | Where-Object {
        $_.Name -cne 'history' -or $_.PSIsContainer -or $_.Length -gt 0 -or
        ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
    }).Count
}

function Test-ScienceLegacyIncomplete {
    param($Layout,$State)
    $approval=Get-ScienceLegacyFreshApproval $Layout $State
    if(-not $approval -or (Test-Path -LiteralPath (Join-Path $Layout.Science '.science-environment-owner'))){return $false}
    if(Test-ScienceLegacyEmptyPrefix $Layout $State){return $true}
    if($approval.after -isnot [array] -or -not $approval.after.Count){return $false}
    $verificationPath=Join-Path (Join-Path $Layout.Tmp $State.approved_transaction) 'commit-verification.json'
    if(-not [IO.File]::Exists($verificationPath)){return $false}
    Assert-ScienceRegularPath $verificationPath
    $verification=Read-ScienceJson $verificationPath
    return ($verification.completed -is [bool] -and -not $verification.completed -and
        $verification.transaction_state -cin @('started','state-uncertain','native-failed-state-uncertain','postcheck-failed'))
}

function Assert-ScienceOwnedPrefix {
    param($Layout,$State)
    Assert-ScienceTransactionPath $Layout.Science
    if(-not [IO.Directory]::Exists($Layout.Science)){throw 'Science prefix is absent.'}
    $marker=Join-Path $Layout.Science '.science-environment-owner'
    if(Test-Path -LiteralPath $marker){
        $ownership=Read-ScienceJson $marker
        if($State.science_owner_id -cnotmatch '^[0-9a-f]{32}$' -or $ownership.id -cne $State.science_owner_id -or
            $ownership.sid -cne $Layout.Sid -or $ownership.prefix -ine $Layout.Science){
            Throw-SciencePreflight (New-ScienceBlockingIssue $marker 'Science environment ownership marker' 'ownership_mismatch' 'The selected Science prefix lacks verified ownership. Matching environment ownership evidence is required.' 'Use menu R to review recovery for this environment.')

        }
        if($State.science_prefix_identity -and $State.science_prefix_identity -cne (Get-SciencePrefixIdentity $Layout)){
            Throw-SciencePreflight (New-ScienceBlockingIssue $Layout.Science 'Science environment' 'prefix_changed' 'The selected Science directory has changed identity.' 'Use menu R to review recovery for this environment.')

        }
        return
    }
    if($State.native_operation -ceq 'create' -and $State.science_owner_id -cmatch '^[a-f0-9]{32}$' -and
        $State.science_prefix_identity -cmatch '^[a-f0-9]{8}:[a-f0-9]{16}$' -and
        $State.science_prefix_identity -ceq (Get-SciencePrefixIdentity $Layout)){return}
    if(Test-ScienceLegacyEmptyPrefix $Layout $State){return}
    Throw-SciencePreflight (New-ScienceBlockingIssue $marker 'Science environment ownership marker' 'ownership_missing' 'The selected Science prefix lacks verified ownership. Matching environment ownership evidence is required.' 'Use menu R to review recovery for this environment.')
}

function Get-ScienceRecoveryStatus {
    param($Layout,$State)
    Assert-ScienceTransactionPath $Layout.Science
    if(-not [IO.Directory]::Exists($Layout.Science)){
        if(Test-Path -LiteralPath $Layout.Science){return 'unmanaged'}
        return 'new'
    }
    try {
        if(Test-ScienceLegacyIncomplete $Layout $State){return 'legacy-incomplete'}
        Assert-ScienceOwnedPrefix $Layout $State
    } catch {return 'unmanaged'}
    if($State.native_operation -ceq 'create'){return 'interrupted-create'}
    try {$null=Get-ScienceRecords $Layout.Science} catch {return 'corrupt'}
    if($State.native_operation -ceq 'update' -or $State.finalization_stage -ceq 'package-commit'){
        return 'interrupted-update'
    }
    if ($State.finalization_stage -in @('verified-packages','powershell-hook','opencl','launchers','installer-support','runtime')) {
        return 'finalization-pending'
    }
    return 'managed'
}

function Get-SciencePlannedCudaPackages {
    param($Actions,$Installed)
    $selected=@{}
    foreach($name in 'cuda-version','cuda-arch'){
        $linked=@($Actions.LINK | Where-Object {$_.name -ceq $name})
        if($linked.Count){
            $record=$linked[0]
            $build=if($record.build){$record.build}else{$record.build_string}
            $download=@($Actions.FETCH | Where-Object {
                $_.name -ceq $name -and $_.build -ceq $build -and $_.version -ceq $record.version
            })
            $selected[$name]=if($download.Count){$download[0]}else{$record}
        }elseif($Installed.ContainsKey($name) -and $name -cnotin @($Actions.UNLINK | ForEach-Object {$_.name})){
            $selected[$name]=$Installed[$name]
        }
    }
    return $selected
}

function Get-ScienceNativeResult {
    param($Layout,[string[]]$Arguments,[hashtable]$Environment,$Fallback,$Request,[switch]$Console)
    if($Fallback -and $Fallback.Tool){
        $Request.dry_run=-not $Console
        return Invoke-ScienceCudaBridge $Layout $Fallback $Request -Console:$Console
    }
    if($Arguments[0] -ceq 'update'){
        # An explicit MatchSpec gives Micromamba a mandatory Install job as
        # well as its targeted Update job. All valid build numbers are >= 0.
        $Arguments+=@($Request.specs | ForEach-Object {
            if($_ -ieq (Get-ScienceSpecName $_)){"${_}[build_number='>=0']"}else{$_}
        })
    }else{
        $Arguments+=@($Request.specs)
    }
    if(-not $Console){
        $Arguments+=@('--dry-run','--json')
        $status=if($Fallback){'Micromamba CUDA compatibility dry-run'}else{'Micromamba optional removal dry-run'}
        return Invoke-ScienceNative $Layout.Micromamba $Arguments $Environment -Status $status
    }
    return Invoke-ScienceNative $Layout.Micromamba $Arguments $Environment -Console:$Console
}

function Test-ScienceNativeUnsatisfiable($Result) {
    return ($Result.ExitCode -ne 0 -and
        ($Result.Stdout+$Result.Stderr) -match '\b(?:LibMambaUnsatisfiableError|UnsatisfiableError)\b')
}

function Get-ScienceHistoryStamp {
    param($Layout)
    $history=Join-Path $Layout.Science 'conda-meta/history'
    if([IO.File]::Exists($history)){
        Assert-ScienceRegularPath $history
        $file=[IO.FileInfo]::new($history)
        return "$($file.Length):$($file.LastWriteTimeUtc.Ticks)"
    }
}

function Get-SciencePackageIdentities {
    param($Records)
    return (@($Records.Keys | Sort-Object | ForEach-Object {
        $record=$Records[$_]
        "$($record.name)|$($record.version)|$($record.build)|$($record.subdir)"
    }) -join "`n")
}

function Assert-ScienceRequestedPackages {
    param($Records,[string[]]$Packages,$Configuration)
    foreach($spec in $Packages){
        $name=Get-ScienceSpecName $spec $Configuration.Channels
        if(-not $Records.ContainsKey($name)){throw "Requested package is missing: $name."}
    }
}

function Set-SciencePendingOperation {
    param($Layout,$State,[string]$Operation)
    if($Operation -ceq 'create'){
        [void](New-Item -ItemType Directory -Path $Layout.Science -ErrorAction Stop)
        $State | Add-Member -NotePropertyName science_prefix_identity -NotePropertyValue (Get-SciencePrefixIdentity $Layout) -Force
        $State | Add-Member -NotePropertyName science_owner_id -NotePropertyValue ([Guid]::NewGuid().ToString('N')) -Force
    }
    $State | Add-Member -NotePropertyName native_operation -NotePropertyValue $Operation -Force
    Write-ScienceTransactionJson $Layout.State $State
}

function Invoke-ScienceFinalization {
    param($Layout, $State, [scriptblock]$AfterSync, [switch]$RefreshPixbuf)
    try {
        if ($RefreshPixbuf) { Update-SciencePixbufCache $Layout }
        if ($AfterSync) { & $AfterSync $State }
    } catch {
        $failure = $_
        $location = $failure.InvocationInfo
        # A local PowerShell error can contain account names and paths. Save only its location and type.
        $State | Add-Member -NotePropertyName finalization_error -NotePropertyValue @{
            phase = $State.finalization_stage
            script = [IO.Path]::GetFileName($location.ScriptName)
            line = $location.ScriptLineNumber
            exception_type = $failure.Exception.GetType().Name
        } -Force
        try { Write-ScienceTransactionJson $Layout.State $State }
        catch { Write-Warning 'The finalization error could not be saved to the installer state.' }
        Write-Host ("Finalization phase: {0}`n{1}" -f $State.finalization_stage, $location.PositionMessage)
        throw $failure
    }
}

function Invoke-ScienceEnvironmentSync {
    param($Layout,[string[]]$Packages,[switch]$Repair,[switch]$RemovePyTorch,[switch]$FinalizeOnly,[scriptblock]$AfterSync)
    if(-not (Test-ScienceInteractiveConfiguration)){throw 'Package management requires an interactive console.'}
    Assert-ScienceUpdatePaths $Layout
    if([IO.Path]::GetFullPath($Layout.Science) -ine [IO.Path]::GetFullPath((Join-Path $Layout.Root 'envs/science'))){
        throw 'Unexpected Science prefix.'
    }
    Assert-ScienceRegularPath $Layout.Micromamba
    $configPath=Get-ScienceConfigurationPath
    Assert-ScienceRegularPath $configPath
    $configOriginal=[IO.File]::ReadAllBytes($configPath)
    $configHash=Get-ScienceFileSha256 $configPath
    $packageList=Get-SciencePackageListPath $configPath
    $listHash=if([IO.File]::Exists($packageList)){Get-ScienceFileSha256 $packageList}
    $configuration=Get-ScienceEffectiveRelease
    if(($Packages -join "`n") -cne ($configuration.ScientificPackages -join "`n")){
        throw 'The requested packages differ from the active configuration.'
    }
    Assert-ScienceWorkflowConfiguration $configuration
    if((Get-ScienceFileSha256 $Layout.Micromamba) -cne $configuration.MicromambaSha256){
        throw 'Unverified Micromamba executable.'
    }
    $lock=Join-Path $Layout.Root '.science-update.lock'
    $lease=Open-ScienceInstallerLock $lock
    $fallback=$null
    $nativeStarted=$false
    try {
        $state=Get-SciencePreparedInstallationState $Layout
        $status=Get-ScienceRecoveryStatus $Layout $state
        switch($status){
            'unmanaged' {Assert-ScienceOwnedPrefix $Layout $state; throw 'The selected Science prefix lacks verified ownership. It was preserved.'}
            'legacy-incomplete' {throw 'An incomplete 0.9.3 installation was found. Use menu R to review recovery.'}
            'interrupted-create' {throw 'An interrupted fresh installation was found. Use menu R before creating it again.'}
            'corrupt' {throw 'The package database cannot be read. Use Diagnostics and preserve any needed files before an explicit rebuild.'}
            'interrupted-update' {Write-Warning 'The prior update was interrupted. Micromamba will review the installed package state. Menu R can be used to retry direct requests.'}
        }
        $existing=$status -cne 'new'
        if(-not $existing -and ($Repair -or $RemovePyTorch)){throw 'This action requires an existing Science environment.'}
        Assert-ScienceNotInUse $Layout
        $isolated=$false
        if($existing){
            $isolated=-not @(Get-SciencePythonIsolationFiles $Layout.Science | Where-Object {-not [IO.File]::Exists($_.Path)}).Count
        }
        $before=Get-ScienceRecords $Layout.Science
        if ($FinalizeOnly) {
            if ($status -cne 'finalization-pending' -or -not $AfterSync -or $Repair -or $RemovePyTorch) {
                throw 'No verified package transaction is awaiting finalization.'
            }
            Assert-ScienceRequestedPackages $before $Packages $configuration
            Invoke-ScienceFinalization $Layout $state $AfterSync -RefreshPixbuf:($state.finalization_stage -ceq 'verified-packages')
            return $true
        }
        $torchNames=@('pytorch','pytorch-cpu','pytorch-gpu')
        if($RemovePyTorch){
            $Packages=@($Packages | Where-Object {$torchNames -cnotcontains (Get-ScienceSpecName $_ $configuration.Channels)})
        }
        $requested=@($Packages | ForEach-Object {Get-ScienceSpecName $_ $configuration.Channels})
        $missing=@($requested | Where-Object {-not $before.ContainsKey($_)})
        $solvePackages=@($Packages)
        $foundations=@('python','python_abi','spyder','apache-arrow-proc','opencv','ffmpeg')
        foreach($requiredSpec in (Get-ScienceDefaultConfiguration).ScientificPackages){
            if($foundations -ccontains (Get-ScienceSpecName $requiredSpec) -and $solvePackages -cnotcontains $requiredSpec){
                $solvePackages+=$requiredSpec
            }
        }
        $backend=Get-SciencePyTorchBackend $Packages
        $cuda=$null
        if($backend -ceq 'cuda'){
            $cuda=Get-ScienceCudaSolverSettings $Layout
            if($requested -cnotcontains 'cuda-nvcc'){$solvePackages+='cuda-nvcc'}
            if($existing -and -not $before.ContainsKey('cuda-nvcc')){$missing+='cuda-nvcc'}
        }
        $environment=Get-ScienceMambaEnvironment $Layout
        if($cuda){$environment=Get-ScienceMambaEnvironment $Layout $cuda.Overrides}
        $freeze=$existing -and -not $Repair -and -not $RemovePyTorch -and $missing.Count -and
                -not @($missing | Where-Object {$_ -cnotin @('h5py','structlog')}).Count
        $target=@('-r',$Layout.Root,'-p',$Layout.Science)
        $operation='install'
        if($RemovePyTorch){
            $operation='remove'
            $solvePackages=@($torchNames | Where-Object {$before.ContainsKey($_)})
            if(-not $solvePackages.Count){
                $null=Set-SciencePyTorchRequest -Choice remove -Path $configPath -ExpectedBytes $configOriginal
                Write-Host 'No PyTorch packages selected for removal are installed.'
                return $true
            }
            $arguments=@('remove','--no-rc','--no-prune-deps')+$target
        } else {
            $verb=if(-not $existing){'create'}elseif($missing.Count -or $Repair){'install'}else{'update'}
            $arguments=@($verb)+$target+@(Get-ScienceChannelArguments $configuration)+@('--no-shortcuts','--no-pyc')
            if($verb -ceq 'update'){$arguments+=@('--no-prune-deps','--allow-downgrade')}
            if($Repair){$arguments+='--force-reinstall'}
            if($freeze){$arguments+='--freeze-installed'}
            if($existing){
                $arguments+='--no-allow-uninstall'
            }
        }

        $solverSpecs=@($solvePackages)
        if($cuda){
            $solverSpecs+=@("cuda-version<$($cuda.RuntimeLimit)","cuda-arch<=$($cuda.Architecture)")
        }
        $request=@{existing=$existing;operation=$operation;channels=@($configuration.Channels)
            specs=$solverSpecs;repair=[bool]$Repair;freeze=[bool]$freeze}
        $requiresPackageApproval=$false
        if($cuda -or $RemovePyTorch){
            if($cuda){$fallback=@{Settings=$cuda;Tool=$null}}
            $probe=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request
            $conflict=$probe.Stdout+$probe.Stderr
            if($probe.ExitCode -ne 0 -and $cuda -and -not $cuda.NativeArch -and $conflict -cmatch '\b__cuda_arch\b'){
                Write-Host 'Micromamba could not satisfy CEP 46. Checking with the isolated hardware-verified Conda fallback.'
                $fallback.Tool=Initialize-ScienceCudaTool $Layout
                $probe=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request
                $conflict=$probe.Stdout+$probe.Stderr
            }
            $canRefresh=$cuda -and $existing -and $fallback.Tool
            if($canRefresh -and (Test-ScienceNativeUnsatisfiable $probe)){
                # The driver-native range takes priority over minor compatibility.
                $request.update_all=$true
                Write-Host "Conda is reconsidering installed dependencies with CUDA below $($cuda.RuntimeLimit). No user input is required."
                $probe=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request
                $conflict=$probe.Stdout+$probe.Stderr
            }
            if($probe.ExitCode -ne 0 -and $cuda -and $cuda.MinorLimit -and
                $configuration.Channels -ccontains 'conda-forge' -and $conflict -match '\bcuda-version\b'){
                # Expand the upper bound for a qualified driver. Keep older CUDA
                # series eligible, as the Linux solver does.
                $solverSpecs=$solvePackages+@("cuda-version<$($cuda.MinorLimit)","cuda-arch<=$($cuda.Architecture)")
                $request.specs=$solverSpecs
                $request.update_all=$false
                Write-Host "Trying the verified CUDA minor-compatibility range below $($cuda.MinorLimit), including earlier series. No user input is required."
                $probe=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request
                if($canRefresh -and (Test-ScienceNativeUnsatisfiable $probe)){
                    $request.update_all=$true
                    Write-Host "Conda is reconsidering installed dependencies with CUDA below $($cuda.MinorLimit). No user input is required."
                    $probe=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request
                }
            }
            if($probe.ExitCode -ne 0){
                if($cuda){
                    throw "No compatible CUDA package plan was found for the verified driver, GPU and requested packages. The solver returned exit $($probe.ExitCode) before any Science package transaction. $($probe.Stderr) $($probe.Stdout)"
                }
                throw "Native package solve failed (exit $($probe.ExitCode)). $($probe.Stderr) $($probe.Stdout)"
            }
            $plan=ConvertFrom-ScienceTransactionJson $probe.Stdout
            $requiresPackageApproval=[bool]@(@($plan.actions.LINK)+@($plan.actions.UNLINK) | Where-Object {$_}).Count
            if($plan.success -ne $true){throw 'The native tool did not report a successful plan.'}
            if($cuda){
                $selected=Get-SciencePlannedCudaPackages $plan.actions $before
                if(Assert-ScienceCudaSolution $selected $cuda -Probe){
                    Write-Warning 'CUDA 13 uses driver minor-version compatibility. New driver features and PTX JIT may require a newer NVIDIA driver.'
                }
            }else{
                $linked=@($plan.actions.LINK | ForEach-Object {$_.name})
                $lost=@($plan.actions.UNLINK | Where-Object {$_.name -cin $requested -and $_.name -cnotin $linked})
                if($lost.Count){throw "Optional removal would remove other requested packages: $($lost.name -join ', ')."}
            }
        }

        Assert-ScienceTransactionPath $packageList 'Editable package list'
        $currentListHash=if([IO.File]::Exists($packageList)){Get-ScienceFileSha256 $packageList}
        $changedIssues=@()
        if((Get-ScienceFileSha256 $configPath) -cne $configHash){
            $changedIssues+=New-ScienceBlockingIssue $configPath 'Installer package settings' 'configuration_changed' 'Package settings changed during planning.' 'Review the current requests and run Update again.'
        }
        if($currentListHash -cne $listHash){
            $changedIssues+=New-ScienceBlockingIssue $packageList 'Editable package list' 'configuration_changed' 'The package list changed during planning.' 'Review the current requests in menu C and run Update again.'
        }
        if($changedIssues.Count){Throw-SciencePreflight $changedIssues}
        $historyBefore=Get-ScienceHistoryStamp $Layout
        $priorOperation=$state.native_operation
        $phase=if($existing){'update'}else{'create'}
        Set-SciencePendingOperation $Layout $state $phase
        $guard=$null
        try {
            if($existing -and -not $RemovePyTorch){$guard=Start-ScienceGtkGuard $Layout $before}
            $start=[Diagnostics.Stopwatch]::StartNew()
            Write-Host 'Opening the native Science package plan. Review the plan and answer the package manager when prompted.'
            $nativeStarted=$true
            $result=Get-ScienceNativeResult $Layout $arguments $environment $fallback $request -Console
            Write-Host ('Package manager elapsed: {0:n1} seconds' -f $start.Elapsed.TotalSeconds)
        } finally {
            if($guard){Stop-ScienceGtkGuard $guard $Layout}
        }
        if($result.ExitCode -ne 0){
            throw "Package manager exited with code $($result.ExitCode). Use menu R to review the saved operation."
        }
        Write-Host 'Native Science package command finished. Verifying installed state before finalization.'
        if(-not $existing -and -not [IO.Directory]::Exists((Join-Path $Layout.Science 'conda-meta'))){
            if((Get-SciencePrefixIdentity $Layout) -ceq $state.science_prefix_identity -and
                -not @(Get-ChildItem -LiteralPath $Layout.Science -Force).Count){
                [IO.Directory]::Delete($Layout.Science,$false)
                $state.PSObject.Properties.Remove('native_operation')
                $state.PSObject.Properties.Remove('science_prefix_identity')
                $state.PSObject.Properties.Remove('science_owner_id')
                Write-ScienceTransactionJson $Layout.State $state
                Write-Host 'Package changes were cancelled.'
                return $false
            }
            throw 'The fresh operation was interrupted. Use menu R to review the selected prefix.'
        }
        $after=Get-ScienceRecords $Layout.Science
        $historyChanged=(Get-ScienceHistoryStamp $Layout) -cne $historyBefore
        $changed=(Get-SciencePackageIdentities $after) -cne (Get-SciencePackageIdentities $before)
        # A zero exit without history can also be a declined plan. A previously
        # verified finalization is independent of that ambiguous package outcome.
        $unverifiedNoChange=-not $cuda -and $status -cne 'finalization-pending'
        if(-not $changed -and -not $historyChanged -and ($RemovePyTorch -or $Repair -or $missing.Count -or
            $requiresPackageApproval -or $priorOperation -or $unverifiedNoChange)){
            $state.PSObject.Properties.Remove('native_operation')
            if($priorOperation){$state | Add-Member -NotePropertyName native_operation -NotePropertyValue $priorOperation -Force}
            Write-ScienceTransactionJson $Layout.State $state
            Write-Host 'No package changes were applied.'
            return $false
        }
        Assert-ScienceRequestedPackages $after $Packages $configuration
        if($cuda){$null=Assert-ScienceCudaSolution $after $cuda}
        if($RemovePyTorch){
            if(@($solvePackages | Where-Object {$after.ContainsKey($_)}).Count){
                throw 'Some selected PyTorch packages remain installed. Review Diagnostics.'
            }
            $null=Set-SciencePyTorchRequest -Choice remove -Path $configPath -ExpectedBytes $configOriginal
        }
        if(-not $existing){
            $marker=Join-Path $Layout.Science '.science-environment-owner'
            Assert-ScienceTransactionPath $marker
            Write-ScienceTransactionJson $marker @{id=$state.science_owner_id;sid=$Layout.Sid;prefix=$Layout.Science}
        }
        $state.PSObject.Properties.Remove('native_operation')
        if(-not $existing -or -not $isolated -or $changed -or $Repair -or $priorOperation -or $state.finalization_stage -cne 'complete' -or
            $state.installer_version -cne $configuration.InstallerVersion -or $state.installer_revision -ne $configuration.Revision){
            $refreshPixbuf=$changed -or -not $existing -or $state.finalization_stage -ceq 'verified-packages'
            $state | Add-Member -NotePropertyName finalization_stage -NotePropertyValue 'verified-packages' -Force
            Write-ScienceTransactionJson $Layout.State $state
            Invoke-ScienceFinalization $Layout $state $AfterSync -RefreshPixbuf:$refreshPixbuf
        } else {
            Write-ScienceTransactionJson $Layout.State $state
            Write-Host 'Science package state and installer support are current.'
        }
        if(-not $cuda -or $cuda.NativeArch){Remove-ScienceCudaTool $Layout}
        return $true
    } catch {
        if($nativeStarted){$_.Exception.Data['ScienceNativeStarted']=$true}
        throw
    } finally {
        try {
            if($fallback -and $fallback.Tool){Remove-ScienceCudaToolTree (Join-Path $fallback.Tool 'work')}
        } finally {$lease.Dispose()}
    }
}
. (Join-Path $PSScriptRoot 'science-cuda-solver.ps1')

function Get-ScienceRecoveryDigest {
    param([string]$Path)
    Assert-ScienceRegularPath $Path
    $stream=[IO.File]::Open($Path,'Open','Read','Read'); $sha=[Security.Cryptography.SHA256]::Create()
    try {return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}
    finally {$sha.Dispose(); $stream.Dispose()}
}
function Get-ScienceDeepPayloadReport {
    param([string]$Prefix,$Records,[scriptblock]$Progress,[ValidateRange(1,4)][int]$Readers=4)
    if(-not ('SciencePayload' -as [type])){
        Add-Type -Path (Join-Path $PSScriptRoot 'SciencePayload.cs') -ErrorAction Stop
    }
    $scanner=[SciencePayload]::new($Prefix,$Readers)
    $batchSize=if($Progress){64}else{128}
    try {
        foreach($r in ($Records.Values | Sort-Object name)){
            $scanner.BeginPackage([string]$r.name,$r)
            do {
                if($Progress){& $Progress $scanner $r.name}
                $complete=$scanner.ScanBatch($batchSize)
            } until($complete)
        }
        return (Get-SciencePayloadSnapshot $scanner $Records.Count)
    } finally {$scanner.Dispose()}
}

function Get-SciencePayloadSnapshot {
    param($Scanner,[int]$Total)
    return @{hashes_read=$Scanner.HashesRead;unverified_entries=$Scanner.Unverified;differences=$Scanner.Differences
        generated_caches=$Scanner.GeneratedCaches
        package_difference_counts=$Scanner.PackageDifferences; bytes_read=$Scanner.BytesRead
        packages_processed=$Scanner.PackagesProcessed; package_count=$Total}
}
function Set-SciencePackageDiagnostics {
    param([hashtable]$Report,$Layout,[string]$OutputDirectory)
    $problems=[Collections.Generic.List[string]]::new()
    $records=$null
    try {
        $state=Get-SciencePreparedInstallationState $Layout
        $Report.recovery_status=Get-ScienceRecoveryStatus $Layout $state
        $Report.finalization_stage=$state.finalization_stage
        $failure=$state.finalization_error
        if ($failure.phase -ceq $state.finalization_stage -and
            $failure.phase -in @('verified-packages','powershell-hook','opencl','launchers','installer-support','runtime') -and
            $failure.script -match '^[a-zA-Z0-9_-]+\.ps1$' -and $failure.exception_type -match '^[a-zA-Z0-9_]+$' -and
            ($failure.line -is [int] -or $failure.line -is [long])) {
            $Report.finalization_error=@{phase=$failure.phase;script=$failure.script;line=$failure.line;exception_type=$failure.exception_type}
        }
    } catch {$Report.recovery_status='unmanaged'}
    $Report.legacy_transaction_count=@(Get-ChildItem -LiteralPath $Layout.Tmp -Filter 'science-transaction-*' -Directory -ErrorAction SilentlyContinue).Count
    $Report.legacy_package_repair_backup=[IO.Directory]::Exists((Join-Path $Layout.Root '.science-package-recovery'))
    try {
        $records=Get-ScienceRecords $Layout.Science $problems
        $Report.packages=@(foreach($row in @($records.Values | Sort-Object name)){
            @{name=$row.name;version=$row.version;build=$row.build;subdir=$row.subdir}
        })
    } catch {$problems.Add('unreadable-package-metadata')}
    $Report.package_database_issues=@($problems.ToArray())
    $Report.package_database_status=if($problems.Count){'REPAIR_REQUIRED'}else{'PASS'}
    $Report.runtime_status='UNAVAILABLE'
    $Report.opencl=@{compiled=$null;available=$null;enabled=$null}
    $python=Join-Path $Layout.Science 'python.exe'
    if([IO.File]::Exists($python) -and $records){
        try {
            Assert-ScienceRegularPath $python
            $path=Get-ScienceSpyderPath -OriginalPath $env:Path -Science $Layout.Science
            $probe=@('-I','-B',(Join-Path $PSScriptRoot 'science-runtime-check.py'),
                '--prefix',$Layout.Science,'--output',(Join-Path $OutputDirectory 'runtime.json'))
            $probe+=@('--quick','--opencl')
            $start=[Diagnostics.Stopwatch]::StartNew()
            $result=Invoke-ScienceNative $python $probe @{PATH=$path} -TimeoutSeconds 900 -Status 'Running the diagnostic Quick Check'
            $Report.validation_seconds=[Math]::Round($start.Elapsed.TotalSeconds,1)
            $Report.runtime_probe_exit=$result.ExitCode
            $Report.runtime_status=if($result.ExitCode -eq 0){'PASS'}else{'FAIL'}
            $runtime=Read-ScienceJson (Join-Path $OutputDirectory 'runtime.json')
            foreach ($key in @('compiled','available','enabled')) {
                if ($runtime.opencl.$key -is [bool]) { $Report.opencl[$key]=$runtime.opencl.$key }
            }
        } catch {$Report.runtime_status='PROBE_FAILED'}
    }
}
