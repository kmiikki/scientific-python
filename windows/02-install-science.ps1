[CmdletBinding()]
param(
    [ValidateSet('Auto', 'Home', 'Safe')]
    [string]$Mode = 'Auto',

    [switch]$SkipReleaseDefaultOffer,
    [switch]$PyTorchSelectionReviewed,
    [switch]$Repair,
    [switch]$RemovePyTorch,
    [switch]$FinalizeOnly
)
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot



$ErrorActionPreference = 'Stop'

# Normal install/update must not inherit Spyder debug-output settings.
# Option 1 runs in its own child PowerShell process, so these process-scope
# assignments do not alter the parent shell or persistent User/Machine values.
$env:SPYDER_DEBUG = $null
$env:SPYDER_DEBUG_FILE = $null


. (Join-Path $PSScriptRoot 'science-release.ps1') -PolicyOnly
$MicromambaRelease = $ScienceRelease.MicromambaRelease
$MicromambaVersion = $ScienceRelease.MicromambaVersion
$PythonSpec = $ScienceRelease.Python
$SpyderSpec = $ScienceRelease.Spyder

$common = Join-Path $PSScriptRoot 'science-common.ps1'
if (-not (Test-Path -LiteralPath $common -PathType Leaf)) {
    Write-Host "ERROR: Missing required file: $common" -ForegroundColor Red
    exit 1
}
. $common
. (Join-Path $PSScriptRoot 'science-launcher-common.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')
. (Join-Path $PSScriptRoot 'science-opencl-migration.ps1')

function Stop-Install {
    param([string]$Message,[Exception]$Failure)
    if($Failure -and (Write-SciencePreflightFailure $Failure)){exit 1}

    Write-Host ''
    Write-Host "ERROR: $Message" -ForegroundColor Red
    Write-Host 'Use menu D for diagnostics or menu R to review an interrupted operation.'
    exit 1
}

function Add-UserPathEntry {
    param([string]$Entry)

    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $parts = @()

    if ($userPath) {
        $parts = @(
            $userPath -split ';' |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
        )
    }

    $exists = $false
    foreach ($part in $parts) {
        if ((Get-NormalizedPathText $part) -ieq (Get-NormalizedPathText $Entry)) {
            $exists = $true
            break
        }
    }

    if (-not $exists) {
        [Environment]::SetEnvironmentVariable(
            'Path',
            ((@($Entry) + $parts) -join ';'),
            'User'
        )
    }

    $processParts = @($env:Path -split ';')
    $processHasEntry = $false
    foreach ($part in $processParts) {
        if ((Get-NormalizedPathText $part) -ieq (Get-NormalizedPathText $Entry)) {
            $processHasEntry = $true
            break
        }
    }

    if (-not $processHasEntry) {
        $env:Path = "$Entry;$env:Path"
    }
}

function Install-PowerShellHook {
    param([string]$ProfilePath = [string]$PROFILE.CurrentUserAllHosts)

    if (-not $ProfilePath) { throw 'Windows PowerShell did not report CurrentUserAllHosts.' }
    Assert-ScienceUserIntegrationPath $profilePath
    $profileDir = Split-Path -Parent $profilePath

    if (-not (Test-Path -LiteralPath $profileDir -PathType Container)) {
        New-Item -ItemType Directory -Force -Path $profileDir | Out-Null
    }

    $startMarker = '# >>> scientific-python micromamba initialize >>>'
    $endMarker = '# <<< scientific-python micromamba initialize <<<'

    $profileExisted = [IO.File]::Exists($profilePath)
    $original = if ($profileExisted) { [IO.File]::ReadAllText($profilePath) } else { '' }

    # Do not remove or rewrite a pre-existing standard "#region mamba
    # initialize" block. The setup's own block is appended at the end and
    # therefore takes precedence while this setup is installed. Removing this
    # setup later removes only its own marked block.
    $existing = [regex]::Replace(
        $original,
        '(?ms)^[ \t]*# >>> scientific-python micromamba initialize >>>.*?^[ \t]*# <<< scientific-python micromamba initialize <<<[ \t]*(?:\r?\n)?',
        ''
    )

    $block = @'
# >>> scientific-python micromamba initialize >>>
$Env:MAMBA_ROOT_PREFIX = [Environment]::GetEnvironmentVariable('MAMBA_ROOT_PREFIX', 'User')
$Env:CONDA_PKGS_DIRS = [Environment]::GetEnvironmentVariable('CONDA_PKGS_DIRS', 'User')
$Env:MAMBA_EXE = [Environment]::GetEnvironmentVariable('MAMBA_EXE', 'User')
if (
    -not [string]::IsNullOrWhiteSpace($Env:MAMBA_EXE) -and
    (Test-Path -LiteralPath $Env:MAMBA_EXE -PathType Leaf)
) {
    (& $Env:MAMBA_EXE 'shell' 'hook' '-s' 'powershell' '-r' $Env:MAMBA_ROOT_PREFIX) |
        Out-String |
        Invoke-Expression
}
# <<< scientific-python micromamba initialize <<<
'@

    $newContent = if ([string]::IsNullOrWhiteSpace($existing)) {
        $block.TrimEnd() + [Environment]::NewLine
    }
    else {
        $existing.TrimEnd() +
            [Environment]::NewLine +
            [Environment]::NewLine +
            $block.TrimEnd() +
            [Environment]::NewLine
    }

    $encoding = New-Object System.Text.UTF8Encoding($true)
    Assert-ScienceUserIntegrationPath $profilePath
    if ($profileExisted -ne [IO.File]::Exists($profilePath) -or
        ($profileExisted -and $original -cne [IO.File]::ReadAllText($profilePath))) {
        throw 'PowerShell profile changed during setup. Retry finalization.'
    }
    if ($newContent -cne $original) {
        Set-ScienceAtomicBytes $profilePath ($encoding.GetPreamble() + $encoding.GetBytes($newContent))
    }

    $verify = [System.IO.File]::ReadAllText($profilePath)
    if (-not $verify.Contains($startMarker) -or -not $verify.Contains($endMarker)) {
        throw "Could not verify the PowerShell hook in $profilePath"
    }

    Write-Host "PowerShell hook installed: $profilePath"
}

function Install-SpyderLauncher {
    param(
        [Parameter(Mandatory=$true)]
        $Layout,
        [ValidateNotNullOrEmpty()]
        [string]$SourceDirectory = $PSScriptRoot
    )

    $template = Join-Path $SourceDirectory 'spyder-launcher.ps1'
    if (-not (Test-Path -LiteralPath $template -PathType Leaf)) {
        throw "Spyder launcher template is missing: $template"
    }

    $paths = Get-ScientificPythonSpyderLauncherPaths -Layout $Layout
    if (-not $paths.Shortcut -or -not [IO.Directory]::Exists((Split-Path -Parent $paths.Shortcut))) {
        throw 'Windows did not report an available user Desktop directory. Use Repair Spyder launchers in the original user session.'
    }
    Assert-ScienceUserIntegrationPath $paths.Shortcut
    $alreadyInstalled = Test-ScientificPythonSpyderShortcut -ShortcutPath $paths.Shortcut -LauncherScript $paths.Script
    if ([IO.File]::Exists($paths.Shortcut) -and -not $alreadyInstalled) {
        throw "A different shortcut already exists: $($paths.Shortcut)"
    }

    $support = Join-Path $Layout.Root 'science-launcher-common.ps1'
    foreach ($path in @($support, $paths.Script, $paths.Command)) {
        Assert-ScienceTransactionPath $path
        if (Test-Path -LiteralPath $path) { Assert-ScienceRegularPath $path }
    }
    Set-ScienceAtomicBytes $support ([IO.File]::ReadAllBytes((Join-Path $SourceDirectory 'science-launcher-common.ps1')))
    Set-ScienceAtomicBytes $paths.Script ([IO.File]::ReadAllBytes($template))

    $scriptText = [System.IO.File]::ReadAllText($paths.Script)
    if (
        $scriptText -notmatch 'micromamba-run kernel launch' -or
        -not $scriptText.Contains('Get-ScienceSpyderPath')
    ) {
        throw "Could not verify the Spyder launcher script: $($paths.Script)"
    }

    $escapedLauncher = $paths.Script.Replace('%', '%%').Replace('"', '""')
    $cmdText = @"
@echo off
chcp 65001 >nul
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "$escapedLauncher" %*
"@

    Set-ScienceAtomicBytes $paths.Command ([Text.Encoding]::UTF8.GetBytes($cmdText))

    if (-not (Test-Path -LiteralPath $paths.Command -PathType Leaf)) {
        throw "Could not verify the Spyder command launcher: $($paths.Command)"
    }

    if (-not $alreadyInstalled) {
        $shortcutStage = Join-Path (Split-Path -Parent $paths.Shortcut) ('.science-' + [Guid]::NewGuid().ToString('N') + '.lnk')
        try {
            Assert-ScienceUserIntegrationPath $shortcutStage
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut($shortcutStage)
            $shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
            $shortcut.Arguments = Get-ScientificPythonSpyderShortcutArguments $paths.Script
            $shortcut.WorkingDirectory = $HOME
            $spyderExe = Join-Path $Layout.Science 'Scripts\spyder.exe'
            if ([IO.File]::Exists($spyderExe)) { $shortcut.IconLocation = "$spyderExe,0" }
            $shortcut.Description = 'Scientific Python science environment - Spyder'
            $shortcut.Save()
            if (-not (Test-ScientificPythonSpyderShortcut -ShortcutPath $shortcutStage -LauncherScript $paths.Script)) {
                throw 'Could not verify the staged Spyder Desktop shortcut.'
            }
            Assert-ScienceUserIntegrationPath $paths.Shortcut
            # Move fails if another application created the destination after the review.
            [IO.File]::Move($shortcutStage, $paths.Shortcut)
        } finally {
            if ([IO.File]::Exists($shortcutStage)) { [IO.File]::Delete($shortcutStage) }
        }
    }

    if (
        -not (Test-ScientificPythonSpyderShortcut `
            -ShortcutPath $paths.Shortcut `
            -LauncherScript $paths.Script)
    ) {
        throw "Could not verify the Spyder Desktop shortcut: $($paths.Shortcut)"
    }

    Write-Host ''
    Write-Host 'Spyder launcher installed:'
    Write-Host "  Desktop shortcut : $($paths.Shortcut)"
    Write-Host "  Command          : science-spyder"
    Write-Host "  Launcher script  : $($paths.Script)"
    Write-Host ''
    Write-Host 'The launcher filters non-ASCII PATH components only for the Spyder'
    Write-Host 'process tree. The user PATH is not changed.'
}


function Set-ScienceFinalizationStage {
    param($Layout,$State,[string]$Stage)
    $State | Add-Member -NotePropertyName finalization_stage -NotePropertyValue $Stage -Force
    Write-ScienceTransactionJson $Layout.State $State
}

function Complete-ScienceInstallation {
    param($Layout,$State)

    $pythonExe = Join-Path $layout.Science 'python.exe'
    if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
        throw "Python was not found in $($layout.Science)."
    }

    Write-Host ''
    Write-Host 'Scientific imports are validated by science-runtime-check.py using the active configuration.'

    Set-ScienceFinalizationStage $layout $state 'powershell-hook'
    Install-PowerShellHook

    Set-ScienceFinalizationStage $layout $state 'opencl'
    Restore-ScienceLegacyOpenCL $layout

    Set-ScienceFinalizationStage $layout $state 'launchers'
    Install-SciencePythonIsolation $Layout.Science
    Install-SpyderLauncher -Layout $layout -SourceDirectory $PSScriptRoot

    # Keep verified support available independently of the extracted installer.
    Set-ScienceFinalizationStage $layout $state 'installer-support'
    $manifestPath=Join-Path $PSScriptRoot 'SHA256SUMS.txt'
    foreach ($line in [IO.File]::ReadAllLines($manifestPath)) {
        $name=($line -split '  ',2)[1]
        $source=Join-Path $PSScriptRoot $name
        if($name.StartsWith('shared/')){$source=Join-Path (Get-ScienceSharedDirectory) $name.Substring(7)}
        $destination=Join-Path $Layout.Root $name
        if([IO.Path]::GetFullPath($source) -ieq [IO.Path]::GetFullPath($destination)){continue}
        Assert-ScienceTransactionPath $destination
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $destination))
        Set-ScienceAtomicBytes $destination ([IO.File]::ReadAllBytes($source))
    }
    $installedManifest=Join-Path $Layout.Root 'SHA256SUMS.txt'
    if($installedManifest -ine $manifestPath){
        Assert-ScienceTransactionPath $installedManifest
        Set-ScienceAtomicBytes $installedManifest ([IO.File]::ReadAllBytes($manifestPath))
    }
    Assert-ScienceBundle $Layout.Root
    $obsoleteSupport=@{
        'science-transaction.ps1'='7bac48c8cad0792b90ea7405e36d204dd76ff856cdf37a3215cf115bb1de2b74'
        'science-package-recovery.ps1'='95be57d05a8caf2f191ab002af8033bd983ee1f56a7b1098c1e0c39d6ed098f4'
        'science-package-progress.cs'='311edb1060337ade78efe5b13487999ecc367d35e454308151ce0aa4478bcdbb'
        'patch-opencl.ps1'='4caaf0ba47ad0d447e440a41a03f1cbfbf8e8b09ad8376d813e6e8d673b0b2df'
        'opencl/activate.bat'='bebe6277956b904f49300248939a835b1a16c1b808a19e7b452838bfa8071100'
        'opencl/deactivate.bat'='6ef06724ea8deca031f7fc353f08200c28fc733f3cd2fa9835e625d4c72c5fc0'
        'opencl/helper.bat'='4f2e94e62afa9d2208d2b62f6c51814579e6efeecea5bb720051fdc9f6df0829'
        'opencl/science-opencl-worker.ps1'='cc7c2bea3ef2ca64e3a2d582c4b33062667b28477da883dca7ed3c3e9950a542'
    }
    foreach($name in $obsoleteSupport.Keys){
        $obsolete=Join-Path $Layout.Root $name
        if([IO.File]::Exists($obsolete)){
            Assert-ScienceRegularPath $obsolete
            if((Get-ScienceFileSha256 $obsolete) -ceq $obsoleteSupport[$name]){[IO.File]::Delete($obsolete)}
        }
    }
    $obsoleteOpenCL=Join-Path $Layout.Root 'opencl'
    if ([IO.Directory]::Exists($obsoleteOpenCL)) {
        Assert-ScienceTransactionPath $obsoleteOpenCL
        if (-not @([IO.Directory]::EnumerateFileSystemEntries($obsoleteOpenCL)).Count) {
            [IO.Directory]::Delete($obsoleteOpenCL, $false)
        }
    }
    Set-ScienceFinalizationStage $layout $state 'runtime'
    $pathBeforeRuntime = $env:Path
    try {
        . (Join-Path $PSScriptRoot 'science-launcher-common.ps1')
        $env:Path = Get-ScienceSpyderPath -OriginalPath $env:Path -Science $layout.Science
        Write-Host 'Running Quick Check, including the selected CUDA runtime when requested. No user input is required.'
        & $pythonExe -EsB (Join-Path $PSScriptRoot 'science-runtime-check.py') --quick --prefix $layout.Science --output (Join-Path $layout.Root 'science-runtime.json')
        if ($LASTEXITCODE -ne 0) { throw 'Runtime Quick Check failed. Run menu D for a redacted report.' }
        $runtimeResult=Read-ScienceJson (Join-Path $layout.Root 'science-runtime.json')
        Write-Host ('Requested packages/imports: '+$runtimeResult.package_selection.status)
        Write-Host ('Release defaults not requested: '+($runtimeResult.package_selection.release_not_requested -join ', '))
        Write-Host ('Release defaults not installed: '+($runtimeResult.package_selection.release_not_installed -join ', '))
    } finally { $env:Path = $pathBeforeRuntime }
    if ($state) {
        $state | Add-Member -NotePropertyName layout_mode -NotePropertyValue $layout.Mode -Force
        $state | Add-Member -NotePropertyName micromamba_version -NotePropertyValue $MicromambaVersion -Force
        $state | Add-Member -NotePropertyName python_spec -NotePropertyValue $PythonSpec -Force
        $state | Add-Member -NotePropertyName spyder_version -NotePropertyValue $SpyderSpec -Force
        $nowUtc = [DateTime]::UtcNow.ToString('o')

        if (
            -not ($state.PSObject.Properties.Name -contains 'installed_utc') -or
            [string]::IsNullOrWhiteSpace([string]$state.installed_utc) -or
            $State.installed_utc -le $State.science_removed_utc
        ) {
            $state | Add-Member -NotePropertyName installed_utc -NotePropertyValue $nowUtc -Force
        }

        $state | Add-Member -NotePropertyName last_sync_utc -NotePropertyValue $nowUtc -Force
        $state | Add-Member -NotePropertyName package_policy -NotePropertyValue 'latest-compatible-unless-pinned' -Force
        $launcherPaths = Get-ScientificPythonSpyderLauncherPaths -Layout $layout
        $state | Add-Member -NotePropertyName installer_version -NotePropertyValue $ScienceRelease.InstallerVersion -Force
        $state | Add-Member -NotePropertyName installer_revision -NotePropertyValue $ScienceRelease.Revision -Force
        $state | Add-Member -NotePropertyName spyder_launcher_version -NotePropertyValue 2 -Force
        $state | Add-Member -NotePropertyName spyder_launcher_script -NotePropertyValue $launcherPaths.Script -Force
        $state | Add-Member -NotePropertyName spyder_launcher_command -NotePropertyValue $launcherPaths.Command -Force
        $state | Add-Member -NotePropertyName spyder_launcher_shortcut -NotePropertyValue $launcherPaths.Shortcut -Force
        $state.PSObject.Properties.Remove('finalization_error')
        Set-ScienceFinalizationStage $layout $state 'complete'
    }
}

try {
    if ($Mode -eq 'Auto') {
        $layout = Select-ScienceInstallLayout -Mode Auto -Interactive
    }
    else {
        $layout = Get-ScienceLayoutByMode -Mode $Mode
    }
}
catch {
    Stop-Install $_.Exception.Message $_.Exception
}

$finalize = {
    param($PreparedState)
    Complete-ScienceInstallation -Layout $layout -State $PreparedState
}
if ($FinalizeOnly) {
    try {
        $packages = @(Get-SciencePackageSpecs)
        $null = Invoke-ScienceEnvironmentSync -Layout $layout -Packages $packages -FinalizeOnly -AfterSync $finalize
        Write-Host 'Scientific Python installation finalization completed.'
        exit 0
    } catch { Stop-Install $_.Exception.Message $_.Exception }
}

try {
    $interactive=Test-ScienceInteractiveConfiguration
    $configReview=@{}
    if($interactive){$configReview.UseExistingReviewer={param($prompt) Read-Host $prompt}}
    Assert-ScienceUpdatePaths $layout
    $null=Initialize-ScienceConfiguration -Root $layout.Root @configReview
    $null=Initialize-SciencePackageList
    if(-not $SkipReleaseDefaultOffer -and -not $Repair -and -not $RemovePyTorch){
        $null=Update-ScienceReleasePackages -Interactive $interactive -ManagedOnly
        Add-ScienceDataDefaults -Interactive $interactive
    }
    if(-not $PyTorchSelectionReviewed -and -not $Repair -and -not $RemovePyTorch -and $interactive -and -not (Test-Path -LiteralPath $layout.Science)){
        if(-not (Select-ScienceOptionalPackages -Fresh)){exit 0}
    }
    $script:ScienceRelease=Get-ScienceEffectiveRelease
    Assert-ScienceWorkflowConfiguration $script:ScienceRelease
    $packages=@(Get-SciencePackageSpecs)
    Write-Host ('Package list: ' + (Get-SciencePackageListPath))
    Write-Host ('Validated requests: ' + $packages.Count)
} catch {
    # Migration failures must not launch probes in an existing environment.
    if($_.Exception.Data['ScienceIssues']){Stop-Install $_.Exception.Message $_.Exception}
    try{Throw-SciencePreflight (New-ScienceBlockingIssue (Get-SciencePackageListPath) 'Package requests' 'invalid_configuration' $_.Exception.Message 'Review the package list in menu C or restore the original settings.')}
    catch{Stop-Install $_.Exception.Message $_.Exception}
}

Write-Host ''
Write-ScienceInstallerHeading $ScienceRelease.InstallerVersion
Write-Host ''
Write-Host "Mode        : $($layout.Mode)"
Write-Host "Root prefix : $($layout.Root)"
Write-Host "micromamba  : $MicromambaVersion"
Write-Host "Python      : $PythonSpec"
Write-Host "Spyder      : $SpyderSpec"
Write-Host ''

if (-not (Test-Path -LiteralPath $layout.Root -PathType Container)) {
    Stop-Install 'The selected micromamba root does not exist. Run Windows preparation first.'
}

try { $null=Get-SciencePreparedInstallationState $layout }
catch { Stop-Install $_.Exception.Message $_.Exception }

Write-Host 'Checking write access...'
Write-Host ''

foreach ($dir in @($layout.Bin, $layout.Pkgs, $layout.Envs, $layout.Tmp)) {
    try {Assert-ScienceTransactionPath $dir} catch {Stop-Install $_.Exception.Message $_.Exception}
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
        try {
            New-Item -ItemType Directory -Force -Path $dir -ErrorAction Stop | Out-Null
        }
        catch {
            Stop-Install "Could not create directory '$dir': $($_.Exception.Message)"
        }
    }

    $probe = Join-Path $dir ('.write-test-' + [guid]::NewGuid().ToString('N') + '.tmp')

    try {
        [System.IO.File]::WriteAllText($probe, 'ok', [Text.Encoding]::ASCII)
        Remove-Item -LiteralPath $probe -Force -ErrorAction Stop
        Write-Host "  writable: $dir"
    }
    catch {
        Stop-Install "Permission/write test failed for '$dir': $($_.Exception.Message)"
    }
}

[Environment]::SetEnvironmentVariable('MAMBA_ROOT_PREFIX', $layout.Root, 'User')
[Environment]::SetEnvironmentVariable('CONDA_PKGS_DIRS', $layout.Pkgs, 'User')
[Environment]::SetEnvironmentVariable('MAMBA_EXE', $layout.Micromamba, 'User')

$env:MAMBA_ROOT_PREFIX = $layout.Root
$env:CONDA_PKGS_DIRS = $layout.Pkgs
$env:MAMBA_EXE = $layout.Micromamba

# Process-scoped only. The user's normal Windows TEMP/TMP settings are not
# changed. Safe mode therefore keeps installer temp files inside the ASCII tree.
$env:TEMP = $layout.Tmp
$env:TMP = $layout.Tmp

$arch = if (
    $env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or
    $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64'
) {
    Stop-Install 'V12 supports Windows x64 only; ARM64 is not qualified.'
}
else {
    '64'
}

$downloadUrl = "https://github.com/mamba-org/micromamba-releases/releases/download/$MicromambaRelease/micromamba-win-$arch"
$tempExe=Join-Path $layout.Bin ('micromamba-download-'+[Guid]::NewGuid().ToString('N')+'.exe')
$hadExecutable=[IO.File]::Exists($layout.Micromamba)
$needDownload=$true
try {
    Assert-ScienceTransactionPath $layout.Micromamba
    if($hadExecutable){
        Assert-ScienceRegularPath $layout.Micromamba
        $needDownload=(Get-ScienceFileSha256 $layout.Micromamba) -cne $ScienceRelease.MicromambaSha256
        if($needDownload){
            Write-Host "Micromamba at $($layout.Micromamba) differs from this bundle's verified executable."
            $state=Get-SciencePreparedInstallationState $layout
            if($state.micromamba_existed_before -ne $false -or -not $state.micromamba_file_signature){
                throw 'An unverified executable predates this installation. Preserve it and select another layout or verify and update it manually.'
            }
            . (Join-Path $PSScriptRoot 'science-root-removal.ps1')
            Initialize-ScienceRootNative
            if([ScienceRootNative]::Inspect($layout.Micromamba,$false) -cne $state.micromamba_file_signature){
                throw 'The previously recorded executable has changed. It was preserved.'
            }
            $answer=([string](Read-Host "Update it to verified Micromamba $MicromambaVersion? [y/N]")).Trim()
            if($answer -notmatch '^(?i:y|yes|j|ja)$'){throw 'Micromamba update cancelled.'}
        } else {Write-Host "Verified Micromamba $MicromambaVersion is already installed."}
    }
    if($needDownload){
        Write-Host "Downloading Micromamba $MicromambaVersion..."
        & curl.exe -L --fail --silent --show-error -o $tempExe $downloadUrl
        if($LASTEXITCODE -ne 0 -or -not [IO.File]::Exists($tempExe)){throw 'Micromamba download failed.'}
        if((Get-ScienceFileSha256 $tempExe) -cne $ScienceRelease.MicromambaSha256){
            throw 'Micromamba SHA256 does not match the pinned Windows standalone artifact.'
        }
        . (Join-Path $PSScriptRoot 'science-root-removal.ps1')
        Initialize-ScienceRootNative
        $downloadedSignature=[ScienceRootNative]::Inspect($tempExe,$false)
        if($hadExecutable){
            Assert-ScienceRegularPath $layout.Micromamba
            if([ScienceRootNative]::Inspect($layout.Micromamba,$false) -cne $state.micromamba_file_signature){
                throw 'Micromamba changed during download. The existing executable was preserved.'
            }
            [IO.File]::Replace($tempExe,$layout.Micromamba,[NullString]::Value)
        } else {[IO.File]::Move($tempExe,$layout.Micromamba)}
        if((Get-ScienceFileSha256 $layout.Micromamba) -cne $ScienceRelease.MicromambaSha256){
            throw 'The installed Micromamba did not match the verified download.'
        }
        $state=Get-SciencePreparedInstallationState $layout
        $installedSignature=[ScienceRootNative]::Inspect($layout.Micromamba,$false)
        if($state.micromamba_existed_before -eq $false -and ($hadExecutable -or $installedSignature -ceq $downloadedSignature)){
            $state | Add-Member -NotePropertyName micromamba_file_signature -NotePropertyValue $installedSignature -Force
            Write-ScienceTransactionJson $layout.State $state
        }
    }
} catch {Stop-Install $_.Exception.Message $_.Exception}
finally {if([IO.File]::Exists($tempExe)){[IO.File]::Delete($tempExe)}}

$actualVersion = (& $layout.Micromamba --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $actualVersion -ne $MicromambaVersion) {
    Stop-Install "Expected micromamba $MicromambaVersion but found '$actualVersion'."
}

Add-UserPathEntry -Entry $layout.Bin

try {
    $completed=Invoke-ScienceEnvironmentSync -Layout $layout -Packages $packages -Repair:$Repair -RemovePyTorch:$RemovePyTorch -AfterSync $finalize
    if(-not $completed){exit 20}
} catch {Stop-Install $_.Exception.Message $_.Exception}

Write-Host ''
Write-ScienceInstallerHeading $ScienceRelease.InstallerVersion
Write-Host ''
Write-Host 'Scientific Python installation/update completed successfully.' -ForegroundColor Green
Write-Host ''
Write-Host "Mode       : $($layout.Mode)"
Write-Host "micromamba : $actualVersion"
Write-Host "science    : $($layout.Science)"
Write-Host ''
Write-Host 'IMPORTANT:'
Write-Host '1. Close all PowerShell windows.'
Write-Host '2. For command-line Python, open a new Windows PowerShell and run:'
Write-Host '     micromamba activate science'
Write-Host '     python --version'
Write-Host '3. Start Spyder with the Desktop shortcut:'
Write-Host '     Scientific Python science - Spyder'
Write-Host '   or run: science-spyder'
Write-Host 'Automated installation checks completed. This development release still requires native Windows/Spyder acceptance testing.'
Write-Host ''
Write-Host 'Do not use "micromamba activate science" followed by plain "spyder" as'
Write-Host 'the recommended Spyder launch path. On Unicode Windows accounts,'
Write-Host 'The Windows toolchain can mis-handle a non-ASCII PATH during Spyder''s'
Write-Host 'nested micromamba-run kernel launch.'

exit 0
