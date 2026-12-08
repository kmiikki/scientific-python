param([string]$TempRoot=[IO.Path]::GetTempPath())
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$work=Join-Path $TempRoot ('windows-native-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($work)
. (Join-Path $root 'windows/science-integrity.ps1')
. (Join-Path $root 'windows/science-config.ps1')
. (Join-Path $root 'windows/science-update.ps1')
. (Join-Path $root 'windows/science-opencl-migration.ps1')

$realNative=(Get-Command Invoke-ScienceNative).ScriptBlock
$nativeWindows=[Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
$shell=if($nativeWindows){(Get-Process -Id $PID).Path}else{Join-Path $PSHOME 'pwsh'}
$tokens=$null
$parseErrors=$null
$launcher=[Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $root 'windows/science-launcher-common.ps1'),[ref]$tokens,[ref]$parseErrors)
$quote=@($launcher.FindAll({
    param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -ceq 'ConvertTo-ScienceWindowsArgument'
},$true))
. ([scriptblock]::Create($quote[0].Extent.Text))

function Check($condition,$message) {
    if(-not $condition){throw $message}
}
function Get-ScienceFileSha256($Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Test-ScienceInteractiveConfiguration {return $true}
function Assert-ScienceNotInUse {}
function Get-SciencePrefixIdentity($Layout) {
    if([IO.Directory]::Exists($Layout.Science)){return '00000000:0000000000000000'}
}
function Get-ScienceConfigurationPath {return $fixture.ConfigPath}
function Get-ScienceEffectiveRelease {return $fixture.Configuration}
function Update-SciencePixbufCache {}
function Remove-ScienceCudaTool {}
function New-Fixture {
    $base=Join-Path $work ([Guid]::NewGuid().ToString('N'))
    $layout=[pscustomobject]@{Mode='Home';Sid='test-sid';Root=$base
        Science=(Join-Path $base 'envs/science');Pkgs=(Join-Path $base 'pkgs')
        Tmp=(Join-Path $base 'tmp');Micromamba=(Join-Path $base 'test-micromamba')
        State=(Join-Path $base 'installer.json')}
    foreach($path in @((Join-Path $base 'envs'),$layout.Pkgs,$layout.Tmp)){[void][IO.Directory]::CreateDirectory($path)}
    [IO.File]::WriteAllText($layout.Micromamba,'synthetic executable')
    $configPath=Join-Path $base 'config.json'
    $config=Get-ScienceDefaultConfiguration
    Write-ScienceTransactionJson $configPath $config
    $config | Add-Member MicromambaSha256 (Get-ScienceFileSha256 $layout.Micromamba)
    $config | Add-Member InstallerVersion '0.9.6'
    Write-ScienceTransactionJson $layout.State @{
        root=$layout.Root;user_sid=$layout.Sid;layout_mode=$layout.Mode;micromamba=$layout.Micromamba
    }
    return @{Layout=$layout;Configuration=$config;ConfigPath=$configPath;Calls=[Collections.Generic.List[object]]::new()
        Exit=0;Apply=$true;History=$true;Finalize=0}
}
function Set-Records($Layout,$Names) {
    $metadata=Join-Path $Layout.Science 'conda-meta'
    [void][IO.Directory]::CreateDirectory($metadata)
    foreach($name in $Names){
        $record=@{name=$name;version='1.0';build='0';subdir='noarch'}
        Write-ScienceTransactionJson (Join-Path $metadata "$name-1.0-0.json") $record
    }
}
function Add-TestHistory($Layout) {
    [IO.File]::AppendAllText((Join-Path $Layout.Science 'conda-meta/history'),"native event`n")
}
function Assert-TestConsoleOperation($Arguments,$Environment,$Console,$TimeoutSeconds) {
    Check ($Console -and -not $TimeoutSeconds) 'The ordinary package operation must inherit the console without a timeout.'
    Check (-not @($Arguments | Where-Object {$_ -in @('-y','--yes','--json','--quiet','--offline','--file')}).Count) 'Conflicting package option.'
    Check ($Environment.CONDA_PKGS_DIRS -ceq $fixture.Layout.Pkgs) 'Shared package cache missing.'
}
function Invoke-ScienceNative {
    param($Executable,[string[]]$Arguments,$Environment,[switch]$Console,$TimeoutSeconds,$Status,$StatusPath,$OnWait)
    $fixture.Calls.Add(@{Arguments=$Arguments;Console=[bool]$Console;Timeout=$TimeoutSeconds;Environment=$Environment})
    if($fixture.TestCuda -and -not $Console){
        Check ($Arguments -ccontains '--dry-run' -and $Arguments -ccontains 'cuda-arch<=12.0') 'Hardware constraints absent from the CEP probe.'
        return @{ExitCode=1;Stdout='{"success":false,"solver_problems":["missing __cuda_arch"]}';Stderr=''}
    }
    if($Arguments[0] -ceq 'remove' -and -not $Console){
        return @{ExitCode=0;Stdout='{"success":true,"actions":{"UNLINK":[{"name":"pytorch"}]}}';Stderr=''}
    }
    Assert-TestConsoleOperation $Arguments $Environment $Console $TimeoutSeconds
    if($fixture.Exit){return @{ExitCode=$fixture.Exit}}
    if($fixture.Apply){
        if($Arguments[0] -ceq 'remove'){
            [IO.File]::Delete((Join-Path $fixture.Layout.Science 'conda-meta/pytorch-1.0-0.json'))
        } else {
            $names=@($fixture.Configuration.ScientificPackages | ForEach-Object {Get-ScienceSpecName $_})
            Set-Records $fixture.Layout $names
        }
    }
    if($fixture.History){Add-TestHistory $fixture.Layout}
    return @{ExitCode=0}
}
function Get-ScienceCudaSolverSettings {
    return @{Driver='13.0';Architecture='12.0';RuntimeLimit='13.1';MinorLimit='14.0';NativeArch=$false;Overrides=@{}}
}
function Initialize-ScienceCudaTool {
    param($Layout)
    $fixture.Condas++
    if($fixture.NoConda){throw 'Isolated CUDA fallback is unavailable.'}
    return (Join-Path $Layout.Root 'conda-tool')
}
function Invoke-ScienceCudaBridge {
    param($Layout,$Fallback,$Request,[switch]$Console)
    $bound=@($Request.specs | Where-Object {$_ -like 'cuda-version*'})
    Check ($bound.Count -eq 1 -and $bound[0] -cin @('cuda-version<13.1','cuda-version<14.0') -and
        $Request.specs -ccontains 'cuda-arch<=12.0') 'Native Conda hardware constraints missing.'
    $fixture.CondaModes.Add([bool]$Console)
    if($fixture.CudaConflict){
        $fixture.CudaAttempts.Add("$Console|$([bool]$Request.update_all)|$($bound[0])")
        if($fixture.CudaConflict -eq 'always' -or -not $Request.update_all -or $bound[0] -cne 'cuda-version<14.0'){
            Check (-not $Console) 'A rejected solve reached native approval.'
            return @{ExitCode=1;Stdout='{"exception_name":"LibMambaUnsatisfiableError","message":"cuda-version conflict"}';Stderr=''}
        }
    }
    if(-not $Console){
        $names=@($fixture.Configuration.ScientificPackages | ForEach-Object {Get-ScienceSpecName $_})+@('cuda-nvcc')
        $rows=@(foreach($name in $names){@{name=$name;version='1.0';build_string='0'}})
        $rows+=@(@{name='cuda-version';version='13.0';build_string='0'},@{name='cuda-arch';version='12.0';build_string='0'})
        $output=@{success=$true;actions=@{LINK=$rows}} | ConvertTo-Json -Depth 8
        return @{ExitCode=0;Stdout=$output;Stderr=''}
    }
    $names=@($fixture.Configuration.ScientificPackages | ForEach-Object {Get-ScienceSpecName $_})+@('cuda-nvcc')
    Set-Records $Layout $names
    foreach($row in @(@{name='cuda-version';version='13.0';build='0'},@{name='cuda-arch';version='12.0';build='0'})){
        Write-ScienceTransactionJson (Join-Path $Layout.Science "conda-meta/$($row.name)-$($row.version)-0.json") $row
    }
    Add-TestHistory $Layout
    return @{ExitCode=0}
}
function Set-TestConfiguration($Fixture,[string[]]$Requests) {
    $fixture.Configuration.ScientificPackages=$Requests
    Write-ScienceTransactionJson $Fixture.ConfigPath @{
        SchemaVersion=1;Channels=$Fixture.Configuration.Channels;ScientificPackages=$Requests
    }
}
$expectedProfilePath=[string]$PROFILE.CurrentUserAllHosts
$finalize={
    param($State)
    if($env:OS -eq 'Windows_NT'){
        Check ($expectedProfilePath -and [string]$PROFILE.CurrentUserAllHosts -ceq $expectedProfilePath) 'Native sync shadowed the PowerShell profile in the finalization callback.'
        $null=Split-Path -Parent ([string]$PROFILE.CurrentUserAllHosts)
    }
    $fixture.Finalize++
    Install-SciencePythonIsolation $fixture.Layout.Science
    $State | Add-Member finalization_stage 'complete' -Force
    $State | Add-Member installer_version $fixture.Configuration.InstallerVersion -Force
    $State.PSObject.Properties.Remove('finalization_error')
    Write-ScienceTransactionJson $fixture.Layout.State $State
}
try {
    $fixture=New-Fixture
    $layout=$fixture.Layout
    $argsBefore=[Environment]::GetEnvironmentVariable('MAMBA_ALWAYS_YES')
    $env:MAMBA_ALWAYS_YES='true'
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Create failed.'
    Check ($fixture.Calls.Count -eq 1 -and $fixture.Calls[0].Arguments[0] -eq 'create') 'Expected exactly one native create.'
    Check ($fixture.Calls[0].Environment.MAMBA_ALWAYS_YES -ceq 'false') 'Inherited approval bypass was not overridden.'
    $ids=Get-ScienceRecords $layout.Science
    Check ($ids.Count -eq $fixture.Configuration.ScientificPackages.Count -and $ids.ContainsKey('reportlab') -and $ids.ContainsKey('pypdf')) 'First create missed defaults.'
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'managed') 'Successful ownership not recorded.'
    Write-Host 'PASS fresh create, all release defaults, known ownership, native approval and shared cache'

    Set-Records $layout @('manual-user-module')
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'No-op update failed.'
    Check ($fixture.Calls[1].Arguments[0] -ceq 'update' -and $fixture.Calls[1].Arguments -ccontains '--no-prune-deps' -and $fixture.Calls[1].Arguments -ccontains '--no-allow-uninstall') 'Update could unexpectedly prune packages.'
    Check ($fixture.Calls[1].Arguments -ccontains "numpy[build_number='>=0']") 'A bare direct request did not reach the required native Update path.'
    Check ($fixture.Calls[1].Arguments -cnotcontains '--dry-run') 'A normal CPU Update used a separate solve.'
    Check ($fixture.Finalize -eq 1) 'No-op update repeated launcher installation.'
    Check ((Get-ScienceRecords $layout.Science).ContainsKey('manual-user-module')) 'Manually added module disappeared.'
    Write-Host 'PASS no-op update skips finalization and preserves manually added package'

    $oldFixture=$fixture
    $fixture=New-Fixture
    $migrationLayout=$fixture.Layout
    $fixture.Configuration.InstallerVersion='0.9.4'
    Check (Invoke-ScienceEnvironmentSync $migrationLayout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Fixture RC9 create failed.'
    $before=Get-SciencePackageIdentities (Get-ScienceRecords $migrationLayout.Science)
    $stateBefore=Get-SciencePreparedInstallationState $migrationLayout
    $fixture.Configuration.InstallerVersion='0.9.6'
    $fixture.Apply=$false
    Check (Invoke-ScienceEnvironmentSync $migrationLayout $fixture.Configuration.ScientificPackages -AfterSync $finalize) '0.9.6 support refresh failed.'
    $stateAfter=Get-SciencePreparedInstallationState $migrationLayout
    Check ($fixture.Calls.Count -eq 2 -and $fixture.Calls[1].Arguments[0] -ceq 'update' -and
           $fixture.Calls[1].Arguments -cnotcontains '--force-reinstall' -and $fixture.Finalize -eq 2) 'The version refresh must use one ordinary Update and finalize once.'
    Check ($stateAfter.installer_version -ceq '0.9.6' -and $stateAfter.science_owner_id -ceq $stateBefore.science_owner_id -and
           $before -ceq (Get-SciencePackageIdentities (Get-ScienceRecords $migrationLayout.Science))) 'Version refresh changed the package identities or prefix ownership.'
    $fixture=$oldFixture
    Write-Host 'PASS RC9 to 0.9.6 support refresh with unchanged Science package identities'

    $fixtureWithoutChanges=New-Fixture
    $oldFixture=$fixture
    $fixture=$fixtureWithoutChanges
    $resumeLayout=$fixture.Layout
    $failHook={
        param($PreparedState)
        $PreparedState | Add-Member finalization_stage 'powershell-hook' -Force
        Write-ScienceTransactionJson $resumeLayout.State $PreparedState
        throw 'Fixture finalization failure'
    }
    try { Invoke-ScienceEnvironmentSync $resumeLayout $fixture.Configuration.ScientificPackages -AfterSync $failHook }
    catch { Check ($_.Exception.Message -ceq 'Fixture finalization failure') "Unexpected finalization error: $_" }
    $saved=Get-SciencePreparedInstallationState $resumeLayout
    Check ((Get-ScienceRecoveryStatus $resumeLayout $saved) -ceq 'finalization-pending') 'Recovery did not distinguish verified packages from installer setup.'
    Check ($saved.finalization_error.phase -ceq 'powershell-hook' -and
        $saved.finalization_error.script -ceq 'test_windows_native.ps1' -and $saved.finalization_error.line -gt 0) 'Missing finalization error location.'
    $fixture.Apply=$false
    $fixture.History=$false
    Check (Invoke-ScienceEnvironmentSync $resumeLayout $fixture.Configuration.ScientificPackages -FinalizeOnly -AfterSync $finalize) 'Finalization-only recovery failed.'
    Check ($fixture.Calls.Count -eq 1 -and $fixture.Finalize -eq 1) 'Finalization-only recovery called the package manager.'
    $saved=Get-SciencePreparedInstallationState $resumeLayout
    $saved.finalization_stage='powershell-hook'
    Write-ScienceTransactionJson $resumeLayout.State $saved
    Check (Invoke-ScienceEnvironmentSync $resumeLayout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Ordinary no-change update could not finalize setup.'
    Check ($fixture.Finalize -eq 2 -and $fixture.Calls.Count -eq 2) 'The no-change update skipped pending finalization.'
    Check (-not (Invoke-ScienceEnvironmentSync $resumeLayout $fixture.Configuration.ScientificPackages -AfterSync $finalize)) 'Declined Update reported a completed transaction.'
    Check ($fixture.Finalize -eq 2) 'Declined Update reran finalization.'
    $fixture=$oldFixture
    Write-Host 'PASS pending failure location, explicit recovery without packages and no-change Update finalization'

    Set-TestConfiguration $fixture ($fixture.Configuration.ScientificPackages+@('custom-optional-package=1.0'))
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Optional add failed.'
    Check ($fixture.Calls[2].Arguments[0] -ceq 'install') 'New package requests need native install.'
    Check ((Get-ScienceRecords $layout.Science).ContainsKey('custom-optional-package')) 'New request was not installed.'
    Write-Host 'PASS updated config adds a missing optional package in place'

    $fixture.Exit=2
    try {Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages;throw 'Expected native failure.'}
    catch {Check ($_.Exception.Message -like '*exited with code 2*') "Unexpected error: $_"}
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'interrupted-update') 'Interrupted update not detected.'
    Check ([IO.Directory]::Exists($layout.Science)) 'Interrupted update removed the prefix.'
    Write-Host 'PASS native failure preserves managed update state and data'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    $fixture.Exit=2
    try {Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages;throw 'Expected native failure.'}
    catch {Check ($_.Exception.Message -like '*exited with code 2*') "Unexpected error: $_"}
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'interrupted-create') 'Interrupted create not detected.'
    Check (-not [IO.File]::Exists((Join-Path $layout.Science '.science-environment-owner'))) 'The test unexpectedly has an in-prefix receipt.'
    Write-Host 'PASS interrupted fresh installation is owned before a final receipt exists'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    $fixture.Apply=$false
    $fixture.History=$false
    Check (-not (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages)) 'Declined fresh transaction was reported as installed.'
    Check (-not [IO.Directory]::Exists($layout.Science)) 'Declined create left a reserved prefix.'
    Write-Host 'PASS native decline cleans the unused empty reserved prefix'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    [void][IO.Directory]::CreateDirectory($layout.Science)
    try {Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages;throw 'Expected foreign prefix to be refused.'}
    catch {Check ($_.Exception.Message -like '*lacks verified ownership*') "Unexpected error: $_"}
    Check ($fixture.Calls.Count -eq 0) 'Unowned prefix entered native package management.'
    Write-Host 'PASS unknown prefix preserved'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    Set-TestConfiguration $fixture ($fixture.Configuration.ScientificPackages+@("pytorch[build='cpu*']"))
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'CPU create failed.'
    $unchanged=Get-ScienceFileSha256 $fixture.ConfigPath
    $fixture.Apply=$false
    $fixture.History=$false
    Check (-not (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -RemovePyTorch -AfterSync $finalize)) 'Declined optional removal reported success.'
    Check ((Get-ScienceFileSha256 $fixture.ConfigPath) -ceq $unchanged) 'Declined optional removal changed saved requests.'
    Check ((Get-ScienceRecords $layout.Science).ContainsKey('pytorch')) 'Declined optional removal changed the prefix.'
    $fixture.Apply=$true
    $fixture.History=$true
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -RemovePyTorch -AfterSync $finalize) 'Native optional removal failed.'
    Check (-not ((Get-ScienceRecords $layout.Science).ContainsKey('pytorch'))) 'Approved optional removal left PyTorch installed.'
    Check ((Get-SciencePyTorchBackend (Read-ScienceJson $fixture.ConfigPath).ScientificPackages) -ceq 'none') 'Approved optional removal retained the active request.'
    Write-Host 'PASS optional native removal preserves requests on decline and updates them after success'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    Set-TestConfiguration $fixture ($fixture.Configuration.ScientificPackages+@("pytorch[build='cuda*']"))
    $fixture.TestCuda=$true
    $fixture.Condas=0
    $fixture.CondaModes=[Collections.Generic.List[bool]]::new()
    Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'CEP fallback install failed.'
    Check ($fixture.Calls.Count -eq 1 -and $fixture.Condas -eq 1 -and ($fixture.CondaModes -join ',') -ceq 'False,True') 'Unexpected CEP fallback invocation sequence.'
    Write-Host 'PASS CEP failure selects one hardware-constrained Conda probe and interactive native operation'

    foreach($conflict in 'recoverable','always'){
        $fixture=New-Fixture
        $layout=$fixture.Layout
        Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Baseline Science fixture could not be created.'
        Set-TestConfiguration $fixture ($fixture.Configuration.ScientificPackages+@("pytorch[build='cuda*']"))
        $fixture.TestCuda=$true
        $fixture.Condas=0
        $fixture.CudaConflict=$conflict
        $fixture.CudaAttempts=[Collections.Generic.List[string]]::new()
        $fixture.CondaModes=[Collections.Generic.List[bool]]::new()
        if($conflict -eq 'recoverable'){
            Check (Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages -AfterSync $finalize) 'Flexible Conda solve failed.'
            Check (($fixture.CudaAttempts -join ',') -ceq
                'False|False|cuda-version<13.1,False|True|cuda-version<13.1,False|False|cuda-version<14.0,False|True|cuda-version<14.0,True|True|cuda-version<14.0') 'The approved native action did not match the successful retry.'
        }else{
            $before=Get-ScienceFileSha256 $layout.State
            try {Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages;throw 'Expected an unsatisfiable solve.'}
            catch {Check ($_.Exception.Message -like '*No compatible CUDA package plan*') "Unexpected error: $_"}
            Check (($fixture.CondaModes -notcontains $true) -and (Get-ScienceFileSha256 $layout.State) -ceq $before) 'An impossible CUDA solve modified the Science transaction state.'
        }
    }
    Write-Host 'PASS CUDA normal and flexible solves keep older runtime series eligible and preserve native approval'

    $scriptText='Start-Sleep -Milliseconds 2300; [Console]::WriteLine(''{"success":true}'')'
    $encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($scriptText))
    $messages=@(& $realNative $shell @('-NoProfile','-EncodedCommand',$encoded) @{} -Status 'Synthetic CUDA solve' 6>&1)
    Check (($messages[-1].Stdout.Trim() -ceq '{"success":true}') -and $messages[-1].ExitCode -eq 0) 'Progress corrupted the captured native JSON.'
    Check ((($messages | ForEach-Object {$_.ToString()}) -join '|') -match 'Synthetic CUDA solve\. No user input is required\..*elapsed') 'The slow native solve did not show a start and periodic elapsed time.'
    Write-Host 'PASS captured native solve reports progress without changing its JSON'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    Set-TestConfiguration $fixture ($fixture.Configuration.ScientificPackages+@("pytorch[build='cuda*']"))
    $fixture.TestCuda=$true
    $fixture.NoConda=$true
    try {Invoke-ScienceEnvironmentSync $layout $fixture.Configuration.ScientificPackages;throw 'Expected unavailable CEP fallback.'}
    catch {Check ($_.Exception.Message -like '*fallback is unavailable*') "Unexpected error: $_"}
    Check (-not [IO.Directory]::Exists($layout.Science)) 'Unavailable fallback reserved a user environment.'
    Write-Host 'PASS unavailable CEP fallback stops before prefix creation'

    $fixture=New-Fixture
    $layout=$fixture.Layout
    $loader='khronos-opencl-icd-loader'
    Set-Records $layout @($loader)
    $paths=@{
        activate=Join-Path $layout.Science 'etc/conda/activate.d/khronos-opencl-icd-loader_activate.bat'
        deactivate=Join-Path $layout.Science 'etc/conda/deactivate.d/khronos-opencl-icd-loader_deactivate.bat'
        helper=Join-Path $layout.Science 'Library/etc/OpenCL/vendors/opencl-helper.bat'
    }
    $policy=@{package=@{name=$loader;version='1.0';build='0'};stock=@{};v11=@{};v12=@{}}
    foreach ($key in $paths.Keys) {
        $target=$paths[$key]
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $target))
        [IO.File]::WriteAllText($target, "patch fixture $key")
        [IO.File]::WriteAllText($target + '.orig', "stock fixture $key")
        $policy.stock[$key]=Get-ScienceFileSha256 ($target + '.orig')
        $policy.v12[$key]=Get-ScienceFileSha256 $target
    }
    $linked=Join-Path $layout.Pkgs 'linked-hook.bat'
    [void](New-Item -ItemType HardLink -Path $linked -Target $paths.activate)
    [IO.File]::WriteAllText($paths.helper + '.orig', 'wrong stock backup')
    try { Restore-ScienceLegacyOpenCL $layout $policy; throw 'Expected unverified originals to block.' }
    catch { Check ($_.Exception.Message -like '*matching loader build and verified original*') "Unexpected migration result: $_" }
    Check ((Get-ScienceFileSha256 $paths.activate) -ceq $policy.v12.activate) 'Refused migration changed the hooks.'
    [IO.File]::WriteAllText($paths.helper + '.orig', 'stock fixture helper')
    Restore-ScienceLegacyOpenCL $layout $policy
    Restore-ScienceLegacyOpenCL $layout $policy
    foreach ($key in $paths.Keys) {
        Check ((Get-ScienceFileSha256 $paths[$key]) -ceq $policy.stock[$key] -and
            -not [IO.File]::Exists($paths[$key] + '.orig')) "OpenCL migration did not restore $key."
    }
    Check ((Get-ScienceFileSha256 $linked) -ceq $policy.v12.activate) 'OpenCL migration modified an external hard link.'
    Check ((Get-ScienceRecords $layout.Science).ContainsKey($loader)) 'OpenCL migration removed a package record.'
    Write-Host 'PASS OpenCL stock migration validates originals before any write, preserves cache links and is repeatable'

    $child=Join-Path $work 'process smoke.ps1'
    $resultFile=Join-Path $work 'process result.json'
    [IO.File]::WriteAllText($child,@'
param([string]$Result,[string]$MatchSpec)
[IO.File]::WriteAllText($Result,(@{
    MatchSpec=$MatchSpec;Yes=$env:MAMBA_ALWAYS_YES;Json=$env:MAMBA_JSON
    ErrorRedirected=[Console]::IsErrorRedirected
} | ConvertTo-Json -Compress))
Write-Host 'Visible native child output'
exit 14
'@)
    $oldJson=$env:MAMBA_JSON
    try {
        $env:MAMBA_JSON='true'
        $spec="example[build='value*']"
        $result=& $realNative $shell @('-NoLogo','-NoProfile','-File',$child,$resultFile,$spec) @{} -Console
        Check ($result.ExitCode -eq 14 -and -not $result.ContainsKey('Stdout')) 'Console output was captured or native exit was lost.'
        $seen=Read-ScienceJson $resultFile
        Check ($seen.MatchSpec -ceq $spec -and -not $seen.Yes -and -not $seen.Json) 'Quoted MatchSpec or environment isolation changed in the real subprocess.'
        Check ($seen.ErrorRedirected -eq [Console]::IsErrorRedirected) 'Native stderr did not inherit the parent stream.'
        Write-Host 'PASS real subprocess inherits streams, preserves a quoted MatchSpec, and clears approval bypass variables'
    } finally {$env:MAMBA_JSON=$oldJson}
} finally {
    $env:MAMBA_ALWAYS_YES=$argsBefore
    [IO.Directory]::Delete($work,$true)
}
