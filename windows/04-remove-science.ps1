[CmdletBinding()]
param(
    [ValidateSet('Auto', 'Home', 'Safe')]
    [string]$Mode = 'Auto'
)
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot


$ErrorActionPreference = 'Stop'

$common = Join-Path $PSScriptRoot 'science-common.ps1'
if (-not (Test-Path -LiteralPath $common -PathType Leaf)) {
    Write-Host "ERROR: Missing required file: $common" -ForegroundColor Red
    exit 1
}
. $common
. (Join-Path $PSScriptRoot 'science-release.ps1') -PolicyOnly
. (Join-Path $PSScriptRoot 'science-update.ps1')

. (Join-Path $PSScriptRoot 'science-root-removal.ps1')

function Remove-SciencePrefixRegistration {
    param([string]$Prefix, [string]$RegistryHome = $HOME)
    $registry = Join-Path $RegistryHome '.conda/environments.txt'
    if (-not (Test-Path -LiteralPath $registry)) { return }
    Assert-ScienceRegularPath $registry
    if ([IO.FileInfo]::new($registry).Length -gt 256KB) {
        throw 'The Conda environment registry exceeds its inspection limit.'
    }
    $bytes = [IO.File]::ReadAllBytes($registry)
    $encoding = [Text.UTF8Encoding]::new($false, $true)
    $text = $encoding.GetString($bytes)
    $bom = if ($text.StartsWith([string][char]0xfeff)) { [string][char]0xfeff } else { '' }
    $text = $text.Substring($bom.Length)
    $retained = ($text -split '(?<=\n)' | Where-Object { $_.TrimEnd("`r", "`n") -ine $Prefix }) -join ''
    if ($retained -cne $text) {
        Set-ScienceConfigBytes $registry ($encoding.GetBytes($bom + $retained)) -ExpectedBytes $bytes
    }
}

try {
    $layout = Resolve-ExistingScienceLayout -Mode $Mode -Interactive
    if (-not $layout) {
        Write-Host 'No Science environment was found in the selected layout.'
        exit 0
    }

    Assert-ScienceTransactionPath $layout.Science
    $state = Get-SciencePreparedInstallationState $layout
    Assert-ScienceOwnedPrefix $layout $state
    Assert-ScienceNotInUse $layout
    if (-not (Test-ScienceInteractiveConfiguration)) { throw 'Science removal requires an interactive console.' }

    Write-Host "Selected environment: $($layout.Science)"
    if ((Read-Host 'Remove Science, its shortcuts and its optional CUDA fallback? [y/N]').Trim() -notmatch '^(?i:y|yes|j|ja)$') {
        Write-Host 'Science removal cancelled.'
        exit 0
    }

    $lockPath = Join-Path $layout.Root '.science-update.lock'
    Assert-ScienceTransactionPath $lockPath
    $lease = (Open-ScienceInstallerLock $lockPath)
    try {
        $state = Get-SciencePreparedInstallationState $layout
        Assert-ScienceOwnedPrefix $layout $state
        Assert-ScienceNotInUse $layout
        $null = Get-ScienceOwnedCudaToolDirectory $layout
        Remove-ScienceOwnedTree $layout.Science -LastFile (Join-Path $layout.Science '.science-environment-owner')

        try { Remove-SciencePrefixRegistration $layout.Science }
        catch { Write-Warning ('Science was removed. Its Conda registration needs review. ' + $_.Exception.Message) }
        Remove-ScienceCudaTool $layout
        Remove-ScientificPythonSpyderLauncher -Layout $layout
        foreach ($field in @('science_owner_id','native_operation')) { $state.PSObject.Properties.Remove($field) }
        $state | Add-Member -NotePropertyName finalization_stage -NotePropertyValue 'removed' -Force
        $state | Add-Member -NotePropertyName science_removed_utc -NotePropertyValue ([DateTime]::UtcNow.ToString('o')) -Force
        Write-ScienceTransactionJson $layout.State $state
    } finally { $lease.Dispose() }

    Write-Host 'The Science environment was removed.' -ForegroundColor Green
    exit 0
} catch {
    if(Write-SciencePreflightFailure $_.Exception 'REMOVE'){exit 1}
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
