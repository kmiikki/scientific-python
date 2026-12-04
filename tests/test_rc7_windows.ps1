param([string]$TempRoot=[IO.Path]::GetTempPath())
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'windows/science-integrity.ps1')
Assert-ScienceBundle (Join-Path $root 'windows')
. (Join-Path $root 'windows/science-config.ps1')
. (Join-Path $root 'windows/science-update.ps1')
$work=Join-Path $TempRoot ('science-rc7-windows-'+[Guid]::NewGuid().ToString('N'))
$previousLocal=$env:LOCALAPPDATA
$env:LOCALAPPDATA=$work
function Check {
    param([bool]$Condition,[string]$Message)
    if(-not $Condition){throw $Message}
}
function Test-ScienceInteractiveConfiguration {return $true}
function Read-Host {param($Prompt); return $answers.Dequeue()}
function notepad.exe { param($Path); $editor.Path=$Path }
function Invoke-ScienceNative {throw 'The package manager was reached despite unsafe preflight.'}
try{
    $path=Get-ScienceConfigurationPath
    $list=Get-SciencePackageListPath
    $former=Get-ScienceDefaultConfiguration
    $former.Channels+=@('synthetic')
    $former.ScientificPackages=@($former.ScientificPackages | Where-Object {$_ -cne 'reportlab'})
    $former.ScientificPackages+=@('synthetic::sample-lib>=2,<3',"pytorch[build='cuda*']")
    Set-ScienceConfigBytes -Path $path -Bytes ([Text.Encoding]::UTF8.GetBytes(($former|ConvertTo-Json -Depth 10)))
    $split=Initialize-SciencePackageList
    Check ((($split.ScientificPackages | Sort-Object) -join '|') -ceq (($former.ScientificPackages | Sort-Object) -join '|')) 'Migration lost requests.'
    Check ($split.Channels -ccontains 'synthetic') 'Migration changed the channel order or choices.'
    Check (-not @((Read-ScienceJson $path).ScientificPackages -match 'sample-lib').Count) 'The ordinary request was left in both lists.'
    $settings=[IO.File]::ReadAllText($path)
    [IO.File]::WriteAllText($list,"# example`n`nsynthetic::sample-lib>=3`n")
    $next=Initialize-SciencePackageList
    Check ($next.ScientificPackages -ccontains 'synthetic::sample-lib>=3') 'A repeat migration ignored the edited list.'
    Check ($next.ScientificPackages -cnotcontains 'reportlab') 'A removed default returned.'
    Check ([IO.File]::ReadAllText($path) -ceq $settings) 'A repeat migration rewrote the installer settings.'
    [IO.File]::WriteAllText($list,"python=3.12`n")
    $rejected=$false
    try{$null=Get-ScienceEffectiveRelease}catch{$rejected=$_.Exception.Message -like '*packages.txt:1:*managed*'}
    Check $rejected 'An ordinary package file accepted a managed Python request.'
    $answers=[Collections.Generic.Queue[string]]::new()
    foreach($answer in '2','3','yes','1','q'){$answers.Enqueue($answer)}
    $editor=@{Path=$null}
    Show-SciencePackageListMenu
    Check ($editor.Path -ceq $list) 'The editor did not receive the absolute, editable path.'
    $restored=Get-ScienceEffectiveRelease
    Check ($restored.ScientificPackages -ccontains 'reportlab' -and $restored.ScientificPackages -ccontains "pytorch[build='cuda*']") 'Ordinary restore altered installer-managed requests.'
    Write-Host 'PASS Windows package-list migration, editor and explicit defaults restore'

    $selected=Join-Path $work 'selected'
    $null=[IO.Directory]::CreateDirectory($selected)
    $cache=Join-Path $selected 'pkgs'
    $binary=Join-Path $selected 'micromamba.exe'
    [IO.File]::WriteAllText($cache, 'foreign fixture')
    $null=[IO.Directory]::CreateDirectory($binary)
    $layout=[pscustomobject]@{Root=$selected;Pkgs=$cache;Tmp=(Join-Path $selected 'tmp');
        Envs=(Join-Path $selected 'envs');Science=(Join-Path $selected 'envs/science');
        State=(Join-Path $selected 'state.json');Micromamba=$binary}
    $blocked=$null
    try{$null=Invoke-ScienceEnvironmentSync $layout $restored.ScientificPackages}
    catch{$blocked=$_.Exception}
    Check ($blocked.Data['ScienceIssues'].Count -eq 2) 'The preflight did not aggregate both resources.'
    $console=Write-SciencePreflightFailure $blocked 6>&1 | Out-String
    foreach($text in 'UPDATE BLOCKED','Required action','Package transaction: NOT STARTED',$cache,$binary){
        Check ($console.Contains($text)) "Missing local report content: $text"
    }
    $report=Get-ChildItem (Join-Path $env:LOCALAPPDATA 'ScientificPython/logs') -Filter '*.preflight.json'
    Check ($report.Count -eq 1) 'No local report was written.'
    $value=Read-ScienceJson $report.FullName
    Check ($value.issues.Count -eq 2 -and -not $value.issues[0].modified) 'Unexpected preflight report.'
    Check ([IO.File]::ReadAllText($cache) -ceq 'foreign fixture') 'Preflight changed a blocked resource.'
    Check (-not [IO.File]::Exists((Join-Path $selected '.science-update.lock'))) 'Preflight started package operations.'
    Write-Host 'PASS Windows actionable local preflight with two blockers'
}finally{
    $env:LOCALAPPDATA=$previousLocal
    if([IO.Directory]::Exists($work)){[IO.Directory]::Delete($work,$true)}
}
