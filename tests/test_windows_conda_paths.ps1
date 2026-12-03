[CmdletBinding()]
param([string]$TempRoot = [IO.Path]::GetTempPath())

$ErrorActionPreference = 'Stop'
$windows = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows'
. (Join-Path $windows 'science-common.ps1')
. (Join-Path $windows 'science-release.ps1')
. (Join-Path $windows 'science-update.ps1')

$root = Join-Path $TempRoot ('science-conda-paths-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($root)
try {
    $subdir = Join-Path $root 'Lib/site-packages/sample'
    [void][IO.Directory]::CreateDirectory($subdir)
    $payload = Join-Path $subdir 'a.py'
    [IO.File]::WriteAllText($payload, 'fixture')
    $record = [pscustomobject]@{
        name='sample'; noarch='python'; files=@('Lib/site-packages/sample/a.py')
        paths_data=@{paths=@(@{_path='site-packages/sample/a.py'; path_type='hardlink';
                              sha256_in_prefix=(Get-ScienceFileSha256 $payload)})}
    }
    $original = $record | ConvertTo-Json -Depth 8
    $report = Get-ScienceDeepPayloadReport $root @{sample=$record}
    if ($report.hashes_read -ne 1 -or $report.differences) { throw 'Installed Conda Python path was not resolved.' }
    if (($record | ConvertTo-Json -Depth 8) -cne $original) { throw 'Validation modified the package record.' }
    [IO.File]::WriteAllText($payload, 'modified')
    $report = Get-ScienceDeepPayloadReport $root @{sample=$record}
    if ($report.differences -ne 1) { throw 'Payload content changes went undetected.' }
    $record.files = @('Scripts/other.py')
    $report = Get-ScienceDeepPayloadReport $root @{sample=$record}
    if ($report.hashes_read -or $report.differences -ne 1) { throw 'An unverified mapping reached the file reader.' }
    Write-Host 'PASS Windows Conda installed-path interpretation and payload verification'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
