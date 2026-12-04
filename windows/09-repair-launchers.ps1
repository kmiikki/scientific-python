[CmdletBinding()]
param(
    [ValidateSet('Auto','Home','Safe')][string]$Mode = 'Auto',
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot
. (Join-Path $PSScriptRoot 'science-common.ps1')
. (Join-Path $PSScriptRoot 'science-config.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')

function Get-ScienceLauncherRepairSignature {
    param($Layout, $Paths, [string]$ExpectedMicromambaHash)

    $state = Get-SciencePreparedInstallationState $Layout
    Assert-ScienceOwnedPrefix $Layout $state
    $python = Join-Path $Layout.Science 'python.exe'
    $spyder = Join-Path $Layout.Science 'Scripts/spyder.exe'
    foreach ($path in @($python, $spyder, $Layout.Micromamba)) {
        Assert-ScienceRegularPath $path
    }
    $micromambaHash = (Get-FileHash -LiteralPath $Layout.Micromamba -Algorithm SHA256).Hash
    if ($micromambaHash -ine $ExpectedMicromambaHash) {
        throw 'Micromamba does not match the verified executable hash.'
    }

    $support = Join-Path $Layout.Root 'science-launcher-common.ps1'
    foreach ($path in @($support, $Paths.Script, $Paths.Command)) {
        Assert-ScienceTransactionPath $path
        if (Test-Path -LiteralPath $path) { Assert-ScienceRegularPath $path }
    }
    if (-not $Paths.Shortcut) { throw 'Windows did not report an available user Desktop directory.' }
    Assert-ScienceUserIntegrationPath $Paths.Shortcut
    if ((Test-Path -LiteralPath $Paths.Shortcut) -and -not (Test-ScientificPythonSpyderShortcut -ShortcutPath $Paths.Shortcut -LauncherScript $Paths.Script)) {
        throw "A different shortcut already exists: $($Paths.Shortcut)"
    }
    $shortcutHash = if ([IO.File]::Exists($Paths.Shortcut)) {
        (Get-FileHash -LiteralPath $Paths.Shortcut -Algorithm SHA256).Hash
    }
    return @($state.science_owner_id, $Layout.Science, $micromambaHash,
        (Get-FileHash -LiteralPath $python -Algorithm SHA256).Hash,
        (Get-FileHash -LiteralPath $spyder -Algorithm SHA256).Hash,
        $support, $Paths.Script, $Paths.Command, $Paths.Shortcut, $shortcutHash) -join "`n"
}

$policy = Read-ScienceJson (Join-Path $PSScriptRoot 'science-installer-release.json')
$layout = if ($Mode -eq 'Auto') { Resolve-ExistingScienceLayout -Mode $Mode -Interactive } else { Get-ScienceLayoutByMode -Mode $Mode }
if (-not $layout) { throw 'No Science environment was found in the selected layout.' }
$paths = Get-ScientificPythonSpyderLauncherPaths -Layout $layout
try{$signature = Get-ScienceLauncherRepairSignature $layout $paths $policy.MicromambaSha256}
catch{
    if(Write-SciencePreflightFailure $_.Exception 'REPAIR'){exit 1}
    throw
}
$summary = [ordered]@{
    mode = $layout.Mode
    prefix = $layout.Science
    support = Join-Path $layout.Root 'science-launcher-common.ps1'
    script = $paths.Script
    command = $paths.Command
    shortcut = $paths.Shortcut
}
$summary | ConvertTo-Json
if (-not $Apply) {
    Write-Host 'Check only. Re-run with -Apply to repair the displayed Spyder launchers.'
    exit 0
}
if (-not (Test-ScienceInteractiveConfiguration)) { throw 'Launcher repair requires an interactive console.' }
Assert-ScienceNotInUse $layout
if ((Read-Host 'Create/repair these Spyder launchers? [y/N]').Trim() -notmatch '^(?i:y|yes)$') {
    Write-Host 'Launcher repair cancelled.'
    exit 0
}

$lockPath = Join-Path $layout.Root '.science-update.lock'
Assert-ScienceTransactionPath $lockPath
try{$lock = Open-ScienceInstallerLock $lockPath}
catch{
    if(Write-SciencePreflightFailure $_.Exception 'REPAIR'){exit 1}
    throw
}
try {
    Assert-ScienceNotInUse $layout
    $paths = Get-ScientificPythonSpyderLauncherPaths -Layout $layout
    if ((Get-ScienceLauncherRepairSignature $layout $paths $policy.MicromambaSha256) -cne $signature) {
        throw 'The launcher repair inputs changed during review.'
    }

    Assert-ScienceBundle $PSScriptRoot
    $tokens = $null
    $errors = $null
    $installer = Join-Path $PSScriptRoot '02-install-science.ps1'
    $ast = [Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw 'Installer source could not be parsed.' }
    $functions = @($ast.FindAll({
        param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Install-SpyderLauncher'
    }, $true))
    if ($functions.Count -ne 1) { throw 'Expected one verified launcher function.' }
    function Stop-Install { param([string]$Message) throw $Message }
    . ([scriptblock]::Create($functions[0].Extent.Text))
    Install-SpyderLauncher -Layout $layout -SourceDirectory $PSScriptRoot
    Write-Host 'Spyder launchers repaired.'
} finally {
    $lock.Dispose()
}
