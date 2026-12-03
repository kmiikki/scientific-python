[CmdletBinding()]
param([string]$TempRoot=[IO.Path]::GetTempPath())
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$work=Join-Path $TempRoot ('science-optional-tests-'+[Guid]::NewGuid().ToString('N'))
$previousLocalAppData=$env:LOCALAPPDATA
$env:LOCALAPPDATA=Join-Path $work 'local'
[void][IO.Directory]::CreateDirectory($env:LOCALAPPDATA)
. (Join-Path $root 'windows/science-release.ps1')
. (Join-Path $root 'windows/science-update.ps1')

$fixture=@{Answers=$null;Cuda=$false;Interactive=$true;Steps=@();Passed=0}
function Test-ScienceInteractiveConfiguration {return $fixture.Interactive}
function Test-ScienceNvidiaDevice {
    $fixture.Events.Add('probe')
    return $fixture.Cuda
}
function Read-Host {
    $answer=$fixture.Answers.Dequeue()
    $fixture.Events.Add("choice:$answer")
    return $answer
}
function Check {
    param([bool]$Condition,[string]$Message)
    if(-not $Condition){throw $Message}
}
function Reject {
    param([scriptblock]$Operation,[string]$Pattern)
    $message=''
    try {$null=& $Operation}catch{$message=$_.Exception.Message}
    Check ($message -match $Pattern) "Expected a rejection matching '$Pattern'; received '$message'."
}
function Put-Json {
    param([string]$Path,$Value)
    Set-ScienceConfigBytes $Path ([Text.Encoding]::UTF8.GetBytes(($Value|ConvertTo-Json -Depth 16)))
}
function Answers {
    param([string[]]$Value)
    $fixture.Answers=New-Object 'Collections.Generic.Queue[string]'
    foreach($answer in $Value){$fixture.Answers.Enqueue($answer)}
}
function Case {
    param([string]$Name,[scriptblock]$Body)
    $fixture.Cuda=$false
    $fixture.Events=New-Object 'Collections.Generic.List[string]'
    $fixture.Interactive=$true
    Put-Json $path (Get-ScienceDefaultConfiguration)
    & $Body
    $fixture.Passed++
    Write-Host "PASS $Name"
}
try {
    $path=Get-ScienceConfigurationPath
    Case 'cpu-selection-saves-exact-backup-and-repeat-is-noop' {
        $before=Get-ScienceFileSha256 $path
        $value=Read-ScienceJson $path
        Answers @('1')
        Check (Select-ScienceOptionalPackages) 'CPU selection did not continue to install.'
        $withCpu=Read-ScienceJson $path
        Check ($withCpu.ScientificPackages[-1] -ceq "pytorch[build='cpu*']") 'CPU build constraint is missing.'
        Check (($withCpu.ScientificPackages[0..($value.ScientificPackages.Count-1)] -join '|') -ceq ($value.ScientificPackages -join '|')) 'Other requests changed.'
        $backup=Join-Path (Split-Path -Parent $path) "science-release.optional-$before.json"
        Check ((Get-ScienceFileSha256 $backup) -ceq $before) 'Backup differs from the original configuration.'
        $timestamp=[IO.File]::GetLastWriteTimeUtc($path)
        Answers @('1')
        Check (Select-ScienceOptionalPackages) 'Repeated CPU selection did not continue.'
        Check ([IO.File]::GetLastWriteTimeUtc($path) -eq $timestamp) 'Repeated CPU selection rewrote configuration.'
    }
    Case 'fresh-menu-probes-only-after-cuda-selection' {
        $fixture.Cuda=$true
        foreach($selection in @('', '0', '1', '2')){
            Put-Json $path (Get-ScienceDefaultConfiguration)
            $fixture.Events.Clear()
            Answers @($selection)
            $output=Select-ScienceOptionalPackages -Fresh 6>&1
            Check ($output[-1] -eq $true) 'Fresh option did not proceed to installation.'
            $label=switch($selection){'1'{'PyTorch CPU selected.'} '2'{'PyTorch CUDA selected.'} default{'No PyTorch selected.'}}
            Check ($output[-2].ToString() -ceq $label) 'The selection confirmation was not the last message.'
            $messages=(@($output) -join "`n")
            Check ($messages -match '0  No PyTorch \(default\)') 'Fresh menu omitted the default.'
            $expected=switch($selection){'1'{'cpu'} '2'{'cuda'} default{'none'}}
            Check ((Get-SciencePyTorchBackend (Read-ScienceJson $path).ScientificPackages) -ceq $expected) 'Saved backend differs from the choice.'
            if($selection -eq '2'){
                Check (($fixture.Events -join '|') -ceq 'choice:2|probe') 'CUDA detection did not follow selection.'
                Check ($messages -match 'NVIDIA CUDA device detected') 'CUDA detection result was not shown.'
            }else{
                Check ($fixture.Events.Count -eq 1) 'No PyTorch or CPU ran GPU detection.'
                Check ($messages -notmatch 'NVIDIA CUDA device|working NVIDIA driver') 'A non-CUDA choice displayed a detection message.'
            }
        }
    }
    Case 'fresh-root-ignores-old-snapshot-and-existing-prefix-can-recover-it' {
        $target=Join-Path $work 'snapshot-root'
        [void][IO.Directory]::CreateDirectory($target)
        $value=Get-ScienceDefaultConfiguration
        $value.ScientificPackages+=@("pytorch[build='cuda*']")
        $snapshot=Join-Path $target 'science-release.json'
        Put-Json $snapshot $value
        $saved=Join-Path $work 'snapshot-active.json'
        $fresh=Initialize-ScienceConfiguration -Path $saved -Root $target
        Check ((Get-SciencePyTorchBackend $fresh.ScientificPackages) -ceq 'none') 'Fresh root restored CUDA from an old snapshot.'
        Check ((Get-SciencePyTorchBackend (Read-ScienceJson $snapshot).ScientificPackages) -ceq 'cuda') 'Old snapshot was overwritten.'
        [void][IO.Directory]::CreateDirectory((Join-Path $target 'envs/science'))
        $recovered=Initialize-ScienceConfiguration -Path (Join-Path $work 'snapshot-recovered.json') -Root $target
        Check ((Get-SciencePyTorchBackend $recovered.ScientificPackages) -ceq 'cuda') 'Existing prefix lost its saved request.'
    }
    Case 'cuda-switch-preserves-version-channel-and-other-requests' {
        $value=Read-ScienceJson $path
        $value.Channels+=@('my-lab')
        $value.ScientificPackages+=@('my-lab::package=1','conda-forge::pytorch>=2.13,<=2.14','torchvision')
        Put-Json $path $value
        Answers @('1')
        Check (Select-ScienceOptionalPackages) 'CPU selection failed.'
        $fixture.Cuda=$true
        Answers @('2')
        Check (Select-ScienceOptionalPackages) 'CUDA selection failed.'
        $after=Read-ScienceJson $path
        Check (($after.Channels -join '|') -ceq ($value.Channels -join '|')) 'Channels changed.'
        Check ($after.ScientificPackages[-2] -ceq "conda-forge::pytorch>=2.13,<=2.14[build='cuda*']") 'PyTorch version constraint changed.'
        Check ($after.ScientificPackages[-1] -ceq 'torchvision') 'Other optional request changed.'
        Check ((Get-SciencePyTorchBackend $after.ScientificPackages) -ceq 'cuda') 'Selected CUDA backend was not detected.'
    }
    Case 'unavailable-cuda-back-and-noninteractive-preserve-the-configuration' {
        $before=Get-ScienceFileSha256 $path
        Answers @('2','q')
        Check (-not (Select-ScienceOptionalPackages)) 'Unavailable CUDA entered install.'
        $fixture.Interactive=$false
        Reject {Select-ScienceOptionalPackages} 'interactive console'
        Check ((Get-ScienceFileSha256 $path) -ceq $before) 'Unavailable CUDA or redirected input changed configuration.'
    }
    Case 'optional-removal-leaves-configuration-for-native-approval' {
        $value=Read-ScienceJson $path
        $value.ScientificPackages+=@("pytorch[build='cpu*']", 'torchvision=1')
        Put-Json $path $value
        $before=Get-ScienceFileSha256 $path
        $remove=$false
        Answers @('r','')
        Check (-not (Select-ScienceOptionalPackages -RemovePyTorch ([ref]$remove))) 'Removal decline entered install.'
        Check (-not $remove) 'Removal decline armed the native action.'
        Answers @('r','y')
        Check (Select-ScienceOptionalPackages -RemovePyTorch ([ref]$remove)) 'Configuration review did not route to native removal.'
        Check $remove 'Removal intent did not reach the caller.'
        Check ((Get-ScienceFileSha256 $path) -ceq $before) 'The menu changed the configuration ahead of the native prompt.'
        Check ((Read-ScienceJson $path).ScientificPackages[-1] -ceq 'torchvision=1') 'Torchvision request changed.'
    }
    Case 'pinned-build-and-stale-configuration-are-preserved' {
        $value=Read-ScienceJson $path
        $value.ScientificPackages+=@("pytorch[version='2.13.0',build='cpu_mkl_py314_0']")
        Put-Json $path $value
        $before=Get-ScienceFileSha256 $path
        $fixture.Cuda=$true
        Answers @('2')
        Reject {Select-ScienceOptionalPackages} 'explicit build constraint'
        Reject {Set-SciencePyTorchRequest -Choice cpu -ExpectedBytes ([byte[]]@(1,2,3))} 'changed during review'
        Check ((Get-ScienceFileSha256 $path) -ceq $before) 'Pinned or stale requests were overwritten.'
    }
    Case 'new-root-reset-preserves-shared-config-and-backs-up-on-explicit-reset' {
        $target=Join-Path $work 'new-reset-root'
        $old=Join-Path $work 'other-config-root'
        $layout=[pscustomobject]@{Root=$target;Science=(Join-Path $target 'envs/science')}
        $value=Read-ScienceJson $path
        $value.ScientificPackages+=@("pytorch[build='cpu*']")
        Put-Json $path $value
        $before=Get-ScienceFileSha256 $path
        function Get-ScienceLayoutStatuses {return @()}
        Set-ScienceConfigurationOrigin $path $old
        $receipt=(Get-ScienceConfigurationOrigins $path $target).Path
        Answers @()
        Show-ScienceNewRootConfiguration $layout $path
        Check ((Get-ScienceFileSha256 $path) -ceq $before) 'A configuration used by another root was reset.'
        Remove-Item -LiteralPath $receipt
        Answers @('')
        Show-ScienceNewRootConfiguration $layout $path
        Check ((Get-ScienceFileSha256 $path) -ceq $before) 'Default answer did not preserve the saved configuration.'
        Answers @('yes')
        Show-ScienceNewRootConfiguration $layout $path
        Check ((Get-SciencePyTorchBackend (Read-ScienceJson $path).ScientificPackages) -ceq 'none') 'Reset did not remove saved optional requests.'
        $backup=Join-Path (Split-Path -Parent $path) "science-release.pre-reset-$before.json"
        Check ((Get-ScienceFileSha256 $backup) -ceq $before) 'Reset backup did not preserve exact bytes.'
    }
    Case 'normal-menu-dispatches-optional-packages-and-camera-independently' {
        $menu=Join-Path $root 'windows/00-menu.ps1'
        $tokens=$null;$errors=$null
        $ast=[Management.Automation.Language.Parser]::ParseFile($menu,[ref]$tokens,[ref]$errors)
        Check (-not $errors.Count) 'Menu did not parse.'
        $dispatch=$ast.Find({param($node) $node -is [Management.Automation.Language.SwitchStatementAst]},$true)
        $stepper=[scriptblock]::Create('foreach($iteration in @(1)) {'+[Environment]::NewLine+$dispatch.Extent.Text+[Environment]::NewLine+'}')
        $target=Join-Path $work 'menu-mamba'
        $layout=[pscustomobject]@{Mode='Home';Root=$target;Science=(Join-Path $target 'envs/science')}
        function Select-ScienceInstallLayout {return $layout}
        function Initialize-ScienceConfiguration {}
        function Show-ScienceNewRootConfiguration {}
        function Show-OtherInstallationSummary {}
        function Pause-Menu {}
        function Invoke-Step {
            param($ScriptName,$ExtraCommand,$AllowedExitCode)
            $fixture.Steps+=("$ScriptName $ExtraCommand")
            if ($ScriptName -eq '07-usb-camera-test.ps1') {return $AllowedExitCode}
            return 0
        }
        $Mode='Auto'
        $choice='1'
        $fixture.Steps=@()
        Answers @('')
        & $stepper
        Check ($fixture.Answers.Count -eq 0 -and $fixture.Steps.Count -eq 2 -and
            $fixture.Steps[1] -match '02-install-science.ps1.*-PyTorchSelectionReviewed') 'Install option 1 did not review fresh PyTorch selection.'
        Check ($fixture.Steps[1] -notmatch '-SkipReleaseDefaultOffer') 'Option 1 skipped release request review.'
        [void][IO.Directory]::CreateDirectory($layout.Science)
        $fixture.Steps=@()
        Answers @()
        & $stepper
        Check ($fixture.Steps.Count -eq 2 -and $fixture.Steps[1] -notmatch '-PyTorchSelectionReviewed') 'Normal update unexpectedly prompted for a backend.'
        $choice='O'
        $fixture.Steps=@()
        Answers @('1')
        & $stepper
        Check ($fixture.Steps.Count -eq 2) 'Optional CPU selection did not run the standard installer.'
        Check ($fixture.Steps[0] -match '01-prepare-windows.ps1' -and $fixture.Steps[1] -match '02-install-science.ps1.*-SkipReleaseDefaultOffer') 'Optional selection bypassed the standard installer.'
        $fixture.Steps=@()
        Answers @('r','y')
        & $stepper
        Check (@($fixture.Steps | Where-Object { $_ -match '02-install-science.ps1.*-RemovePyTorch' }).Count -eq 1) 'The menu did not route to native removal.'
        $fixture.Steps=@()
        $choice='U'
        $Mode='Safe'
        & $stepper
        Check ($fixture.Steps.Count -eq 1 -and $fixture.Steps[0] -ceq "07-usb-camera-test.ps1 -Mode 'Safe'") 'Camera test bypassed its standalone launcher or invoked another workflow.'
    }
    Case 'cuda-probes-verified-overrides-and-rejects-hardware-mismatch' {
        $fixture.Seen=@()
        $fixture.Architecture='12.0'
        function Get-ScienceNvidiaCudaHardware {
            return [pscustomobject]@{Driver='13.2';Architecture='12.0';DriverRelease='595.99.02'}
        }
        function Get-ScienceCudaVirtualPackages {
            param($Layout,[hashtable]$Overrides=@{})
            $fixture.Seen+=@($Overrides.Clone())
            if(-not $Overrides.Count){return @{'__cuda'='12.9';'__cuda_arch'='12.0'}}
            return @{'__cuda'='13.2';'__cuda_arch'=$fixture.Architecture}
        }
        $settings=Get-ScienceCudaSolverSettings @{}
        Check ($settings.Overrides['CONDA_OVERRIDE_CUDA'] -ceq '13.2' -and
               $settings.NativeArch -and -not $settings.Overrides.ContainsKey('CONDA_OVERRIDE_CUDA_ARCH')) 'Verified subprocess overrides missing.'
        Check ($fixture.Seen[0].Count -eq 0) 'Initial probe received an override.'
        $fixture.Architecture='12.1'
        Reject {Get-ScienceCudaSolverSettings @{}} 'different from the verified hardware'
    }
    Case 'cuda-same-major-compatibility-and-hardware-validation' {
        $cuda=[pscustomobject]@{Architecture='12.0';RuntimeLimit='13.3';MinorLimit='14.0'}
        $cap=@{'cuda-arch'=@{version='7.5'}; 'cuda-version'=@{
            version='13.5';url='https://conda.anaconda.org/conda-forge/noarch/cuda-version-fixture.conda'
            constrains=@('__cuda >=13')
        }}
        Check (Assert-ScienceCudaSolution $cap $cuda) 'Official minor-version compatibility was not recognized.'
        $cap['cuda-arch'].version='12.1'
        Reject {Assert-ScienceCudaSolution $cap $cuda} 'GPU compute capability'
        $cap['cuda-arch'].version='7.5'
        $cap['cuda-version'].version='14.0'
        Reject {Assert-ScienceCudaSolution $cap $cuda} 'exceeds the verified driver'
    }
    Write-Host ('RESULT tests='+$fixture.Passed+' failed=0')
} finally {
    $env:LOCALAPPDATA=$previousLocalAppData
    Remove-Item -LiteralPath $work -Force -Recurse
}
