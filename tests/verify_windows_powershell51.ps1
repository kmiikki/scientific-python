# Run from Windows PowerShell 5.1 with the current execution policy unchanged.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
if($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1){throw 'Run this in Windows PowerShell 5.1 (powershell.exe).'}
Get-ExecutionPolicy -List
$repo=Split-Path -Parent $PSScriptRoot
foreach($file in Get-ChildItem -LiteralPath (Join-Path $repo 'windows'),$PSScriptRoot -Filter '*.ps1'){
    $tokens=$null;$parseErrors=$null
    $null=[Management.Automation.Language.Parser]::ParseFile($file.FullName,[ref]$tokens,[ref]$parseErrors)
    if($parseErrors){throw ($file.Name+': '+($parseErrors.Message -join '; '))}
}
$shell=Join-Path $PSHOME 'powershell.exe'
$tests = 'test_strict_json_performance.ps1', 'test_configuration.ps1',
    'test_optional_packages.ps1', 'test_windows_native.ps1', 'test_windows_long_path.ps1', 'test_windows_conda_paths.ps1',
    'test_launcher_repair.ps1', 'test_science_remove.ps1', 'test_removal_menu.ps1',
    'test_whole_root_windows.ps1'
foreach ($test in $tests) {
    Write-Host "Running $test in Windows PowerShell 5.1"
    & $shell -NoProfile -NonInteractive -File (Join-Path $PSScriptRoot $test)
    if($LASTEXITCODE -ne 0){throw "$test failed (exit $LASTEXITCODE). Capture this output for the maintainer."}
}
Write-Host 'PASS Windows PowerShell 5.1 installer fixture verification.'
