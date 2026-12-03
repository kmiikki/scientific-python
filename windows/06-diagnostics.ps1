[CmdletBinding()]
param([ValidateSet('Auto','Home','Safe')][string]$Mode='Auto',[string]$OutputDirectory,[switch]$Deep,[switch]$Graphical)
if ($Deep) {
    $validationClock=[Diagnostics.Stopwatch]::StartNew()
    Write-Host 'Validation starting. Verifying installer files and selecting an environment.'
} elseif (-not $Graphical) {
    Write-Host 'Diagnostics starting. Verifying installer files.'
}
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot


$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'science-common.ps1')
. (Join-Path $PSScriptRoot 'science-release.ps1')
. (Join-Path $PSScriptRoot 'science-launcher-common.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')
if ($Graphical) {
    if ($Deep) { throw 'Choose Validation or Graphical validation.' }
    $layout=Resolve-ExistingScienceLayout -Mode $Mode -Interactive
    if (-not $layout) { Write-Host 'No Science environment was found.'; exit 2 }
    Assert-ScienceOwnedPrefix $layout (Get-SciencePreparedInstallationState $layout)
    $python=Join-Path $layout.Science 'python.exe'
    Assert-ScienceRegularPath $python
    Assert-ScienceRegularPath $layout.Micromamba
    if ((Get-ScienceFileSha256 $layout.Micromamba) -cne $ScienceRelease.MicromambaSha256) {
        throw 'Graphical validation requires the verified Micromamba executable for the selected prefix.'
    }
    $output=Join-Path $layout.Root 'science-graphical-validation.json'
    Assert-ScienceTransactionPath $output
    $values=@{PATH=(Get-ScienceSpyderPath -OriginalPath $env:Path -Science $layout.Science)
        MAMBA_ROOT_PREFIX=$layout.Root; CONDA_PKGS_DIRS=$layout.Pkgs
        MAMBA_EXE=$layout.Micromamba; CONDA_EXE=$layout.Micromamba}
    $original=@{}
    try {
        foreach ($name in $values.Keys) {
            $original[$name]=[Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $values[$name], 'Process')
        }
        $script=Join-Path (Get-ScienceSharedDirectory) 'science_graphical.py'
        & $python -IB $script --prefix $layout.Science --output $output
        exit $LASTEXITCODE
    } finally {
        foreach ($name in $original.Keys) { [Environment]::SetEnvironmentVariable($name, $original[$name], 'Process') }
    }
}
if ($Deep) {
    . (Join-Path $PSScriptRoot 'science-validation.ps1')
    exit (Invoke-ScienceValidation $Mode $OutputDirectory $validationClock)
}
if (-not $OutputDirectory) { $OutputDirectory=Join-Path $PSScriptRoot ('diagnostics-'+(Get-Date -Format 'yyyyMMdd-HHmmss')) }
[IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
$layout=Resolve-ExistingScienceLayout -Mode $Mode -Interactive
$report=@{schema=12;os_version=[Environment]::OSVersion.Version.ToString();powershell=$PSVersionTable.PSVersion.ToString();release=$ScienceRelease.InstallerVersion;environment_found=[bool]$layout}
Write-Host 'Diagnostics: environment inventory.'
$inventory=Get-ScienceCleanupInventory $ScienceRelease.MicromambaSha256
$report.micromamba_inventory=@($inventory.Roots|ForEach-Object {
    @{layout=$_.Mode;exe_hash_verified=$_.VerifiedExecutable;environment_count=$_.Environments.Count;unknown_count=$_.Unknown.Count}
})
$report.external_registration_count=@($inventory.External).Count
$report.inventory_problem_count=@($inventory.Problems).Count
if ($layout) {
    $report.mode=$layout.Mode
    $report.cuda_fallback=Get-ScienceCudaToolStatus $layout
    $report.safe_paths=[bool](Test-SafeMicromambaPath $layout.Root)
    $report.context='isolated diagnostic child with supported launcher PATH; run the Python probe in Spyder to verify its kernel'
    Write-Host 'Diagnostics: package metadata and runtime probe.'
    Set-SciencePackageDiagnostics $report $layout $OutputDirectory
    $report.gtk=@()
    foreach ($relative in @('Library\bin\glib-2.0-0.dll','Library\bin\gdk-pixbuf-query-loaders.exe','Scripts\.librsvg-pre-unlink.bat','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders.cache','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders\libpixbufloader-svg.dll','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders\libpixbufloader_svg.dll')) {
        $target=Join-Path $layout.Science $relative
        $item=@{file=$relative.Replace('\','/');present=[IO.File]::Exists($target)}
        if ($item.present) { try {$item.sha256=Get-ScienceRecoveryDigest $target}catch{$item.unreadable=$true} }
        $report.gtk += $item
    }
    Write-Host ('OpenCV OpenCL: ' + ($report.opencl | ConvertTo-Json -Compress))
}
$report.collection_status='SUCCESS'
$report.report_exit=0
# Allowlist only: no username, SID, hostname, full PATH, environment dump or raw logs.
[IO.File]::WriteAllText((Join-Path $OutputDirectory 'diagnostics.json'),($report | ConvertTo-Json -Depth 8),(New-Object Text.UTF8Encoding($false)))
Write-Host "Redacted diagnostic files saved to: $OutputDirectory"

exit $report.report_exit
