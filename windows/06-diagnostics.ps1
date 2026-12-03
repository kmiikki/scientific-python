[CmdletBinding()]
param([ValidateSet('Auto','Home','Safe')][string]$Mode='Auto',[string]$OutputDirectory,[switch]$Deep)
. (Join-Path $PSScriptRoot 'science-integrity.ps1')
Assert-ScienceBundle $PSScriptRoot


$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'science-common.ps1')
. (Join-Path $PSScriptRoot 'science-release.ps1')
. (Join-Path $PSScriptRoot 'science-launcher-common.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')
if (-not $OutputDirectory) { $OutputDirectory=Join-Path $PSScriptRoot ('diagnostics-'+(Get-Date -Format 'yyyyMMdd-HHmmss')) }
[IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
$layout=Resolve-ExistingScienceLayout -Mode $Mode -Interactive
$report=@{schema=12;os_version=[Environment]::OSVersion.Version.ToString();powershell=$PSVersionTable.PSVersion.ToString();release=$ScienceRelease.InstallerVersion;environment_found=[bool]$layout}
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
    Set-SciencePackageDiagnostics $report $layout $OutputDirectory -Deep:$Deep
    $report.gtk=@()
    foreach ($relative in @('Library\bin\glib-2.0-0.dll','Library\bin\gdk-pixbuf-query-loaders.exe','Scripts\.librsvg-pre-unlink.bat','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders.cache','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders\libpixbufloader-svg.dll','Library\lib\gdk-pixbuf-2.0\2.10.0\loaders\libpixbufloader_svg.dll')) {
        $target=Join-Path $layout.Science $relative
        $item=@{file=$relative.Replace('\','/');present=[IO.File]::Exists($target)}
        if ($item.present) { try {$item.sha256=Get-ScienceRecoveryDigest $target}catch{$item.unreadable=$true} }
        $report.gtk += $item
    }
    $report.opencl=@()
    foreach ($relative in @('etc\conda\activate.d\khronos-opencl-icd-loader_activate.bat','etc\conda\deactivate.d\khronos-opencl-icd-loader_deactivate.bat','Library\etc\OpenCL\vendors\opencl-helper.bat')) {
        $target=Join-Path $layout.Science $relative
        $item=@{file=[IO.Path]::GetFileName($relative);present=(Test-Path -LiteralPath $target)}
        if ($item.present) { try {$item.sha256=Get-ScienceRecoveryDigest $target}catch{$item.unreadable=$true} }
        $report.opencl += $item
    }
}
$report.collection_status='SUCCESS'
$report.report_exit=if($Deep -and ($report.package_database_status -cne 'PASS' -or $report.runtime_status -cne 'PASS')){1}else{0}
# Allowlist only: no username, SID, hostname, full PATH, environment dump or raw logs.
[IO.File]::WriteAllText((Join-Path $OutputDirectory 'diagnostics.json'),($report | ConvertTo-Json -Depth 8),(New-Object Text.UTF8Encoding($false)))
Write-Host "Redacted diagnostic files saved to: $OutputDirectory"

if($Deep){Write-Host ('Validation package database: '+$report.package_database_status+'; runtime: '+$report.runtime_status)}
exit $report.report_exit
