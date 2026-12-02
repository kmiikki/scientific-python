[CmdletBinding()]
param([ValidateSet('Auto','Home','Safe')][string]$Mode='Auto',[ValidateSet('Preview','Apply','Restore')][string]$Action='Preview',[string]$Transaction)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'science-common.ps1')
. (Join-Path $PSScriptRoot 'science-release.ps1')
. (Join-Path $PSScriptRoot 'science-update.ps1')
$layout=Resolve-ExistingScienceLayout -Mode $Mode -Interactive
if(-not $layout){throw 'No existing Science installation found.'}
if($Action -cne 'Restore' -and -not $Transaction){$Transaction=(Read-Host 'Approved science-transaction directory name from the failed update').Trim()}
if($Action -ceq 'Preview'){
    $plan=Invoke-SciencePackageRepair $layout $Transaction Preview
    if($plan.status -ceq 'already-verified'){return}
    Write-Host ('Verified duplicate packages: '+($plan.packages -join ', '))
    foreach($row in $plan.files){Write-Host ('Would back up and remove '+$row.path)}
    if(-not $plan.receipt_verified){Write-Host 'Legacy evidence only. Apply is unavailable without an independently recorded approval digest.';return}
    Write-Host 'Run with -Action Apply to review and approve this repair, or -Action Restore to restore the retained backup.'
}else{Invoke-SciencePackageRepair $layout $Transaction $Action}
