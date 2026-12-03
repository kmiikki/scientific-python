[CmdletBinding()]
param([ValidateSet('Auto','Home','Safe')][string]$Mode='Auto',[switch]$Apply)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot
. (Join-Path $PSScriptRoot 'science-common.ps1')
. (Join-Path $PSScriptRoot 'science-release.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')
. (Join-Path $PSScriptRoot 'science-root-removal.ps1')

function Get-ScienceLegacyDisposables {
    param($Layout, $State)
    if ($State.approved_transaction -cnotmatch '^science-transaction-[0-9a-f]{32}$' -or
        $State.approved_lock_sha256 -cnotmatch '^[a-f0-9]{64}$') { return }
    $base = Join-Path $Layout.Tmp $State.approved_transaction
    $receipt = Join-Path $base 'approved-lock.json'
    if (-not [IO.File]::Exists($receipt)) { return }
    Assert-ScienceRegularPath $receipt
    if ((Get-ScienceFileSha256 $receipt) -cne $State.approved_lock_sha256) { return }
    $legacy = Read-ScienceJson $receipt
    if ($legacy.schema -ne 1 -or $legacy.prefix -ine $Layout.Science) { return }
    foreach ($entry in @('cache','download-prefix')) {
        $path = Join-Path $base $entry
        Assert-ScienceTransactionPath $path
        if ([IO.Directory]::Exists($path)) { $path }
    }
}

$layout = Resolve-ExistingScienceLayout -Mode $Mode -Interactive
if (-not $layout) {
    Write-Host 'No Science environment was found in the selected layout.'
    return
}

try {
    $state = Get-SciencePreparedInstallationState $layout
    $status = Get-ScienceRecoveryStatus $layout $state
    Write-Host "Selected environment: $($layout.Science)"
    Write-Host "Recovery status: $status"
    if (Test-Path -LiteralPath $layout.Tmp -PathType Container) {
        Assert-ScienceTransactionPath $layout.Tmp
        $legacy = @(Get-ChildItem -LiteralPath $layout.Tmp -Directory -Force |
            Where-Object { $_.Name -cmatch '^science-transaction-[0-9a-f]{32}$' })
        foreach ($entry in $legacy) { Write-Host ('Retained legacy evidence: ' + $entry.FullName) }
    }
    switch ($status) {
        { $_ -in 'interrupted-create','legacy-incomplete' } {
            Write-Host 'Remove the owned incomplete prefix and use Install/update to create its replacement.'
            if ($Apply) { & (Join-Path $PSScriptRoot '04-remove-science.ps1') -Mode $layout.Mode }
        }
        'interrupted-update' {
            Write-Host 'Review an in-place native reinstallation of the configured packages.'
            if ($Apply) {
                if (-not (Test-ScienceInteractiveConfiguration)) { throw 'Native recovery requires an interactive console.' }
                & (Join-Path $PSScriptRoot '02-install-science.ps1') -Mode $layout.Mode -Repair
            }
        }
        'corrupt' {
            Write-Host 'Save the configuration and user files. Restore from a verified backup, or remove the owned prefix and reinstall.'
        }
        'unmanaged' {
            Write-Host 'Ownership is unverified. Review Diagnostics and identify a backup before rebuilding.'
        }
        default {
            Write-Host 'Use Install/update to restore configured packages or Validation to check the installed environment.'
        }
    }
    if ($status -ceq 'managed') {
        $disposable = @(Get-ScienceLegacyDisposables $layout $state)
        if ($disposable.Count) {
            foreach ($path in $disposable) { Write-Host "Disposable legacy work directory: $path" }
            if ($Apply -and (Test-ScienceInteractiveConfiguration) -and
                (Read-Host 'Remove the listed legacy work directories? [y/N]').Trim() -match '^(?i:y|yes)$') {
                $leasePath = Join-Path $layout.Root '.science-update.lock'
                Assert-ScienceTransactionPath $leasePath
                $lease = [IO.File]::Open($leasePath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
                try {
                    $state = Get-SciencePreparedInstallationState $layout
                    if ((Get-ScienceRecoveryStatus $layout $state) -cne 'managed' -or
                        ((Get-ScienceLegacyDisposables $layout $state) -join '|') -cne ($disposable -join '|')) {
                        throw 'Legacy work changed after inventory. Review the current paths before retrying.'
                    }
                    Assert-ScienceNotInUse $layout
                    foreach ($path in $disposable) { Remove-ScienceOwnedTree $path }
                } finally { $lease.Dispose() }
                Write-Host 'The listed legacy work directories were removed. The transaction records and archive channel were retained.'
            }
        }
    }
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
