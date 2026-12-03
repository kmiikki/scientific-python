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
    $currentHash=Get-ScienceFileSha256 $payload
    $record.noarch=$null
    $record.files=$null
    $record.paths_data.paths=@(
        @{_path='Lib/site-packages/sample/a.py';path_type='hardlink';sha256_in_prefix=$currentHash;
          sha256=('0'*64);prefix_placeholder='replaced'}
        @{_path='missing.py';path_type='hardlink';sha256=$currentHash}
        @{_path='bad.py';path_type='hardlink';sha256='bad checksum'}
        @{_path='unverified.py';path_type='hardlink';prefix_placeholder='replaced';sha256=$currentHash}
        @{_path='../escape.py';path_type='hardlink';sha256=$currentHash}
        @{_path='bad-type.py';path_type='bad-type';sha256=$currentHash}
    )
    $report=Get-ScienceDeepPayloadReport $root @{sample=$record}
    if($report.hashes_read -ne 1 -or $report.unverified_entries -ne 1 -or $report.differences -ne 4){
        throw 'Missing, malformed, unsafe or rewritten manifest entries were misclassified.'
    }
    $junction=Join-Path $root 'junction'
    try {
        New-Item -ItemType Junction -Path $junction -Target $subdir | Out-Null
        $record.paths_data.paths=@(@{_path='junction/a.py';path_type='hardlink';sha256_in_prefix=$currentHash})
        $report=Get-ScienceDeepPayloadReport $root @{sample=$record}
        if($report.hashes_read -or $report.differences -ne 1){throw 'A redirected parent reached the file reader.'}
    } finally {if([IO.Directory]::Exists($junction)){[IO.Directory]::Delete($junction)}}
    $link=Join-Path $root 'alias.py'
    try {
        New-Item -ItemType SymbolicLink -Path $link -Target $payload -ErrorAction Stop | Out-Null
    } catch {Write-Host 'SKIP NTFS symbolic link creation requires local privilege.'}
    if(Test-Path -LiteralPath $link){
        $record.paths_data.paths=@(@{_path='alias.py';path_type='hardlink';sha256_in_prefix=$currentHash})
        $report=Get-ScienceDeepPayloadReport $root @{sample=$record}
        if($report.hashes_read -or $report.differences -ne 1){throw 'A redirected file reached the file reader.'}
    }
    $record.paths_data.paths=@(0..255 | ForEach-Object {
        @{_path="unknown-$_.py";path_type='hardlink'}
    })
    $script:partial=$null
    try {
        $null=Get-ScienceDeepPayloadReport $root @{sample=$record} -Progress {
            param($scanner,$package)
            if($scanner.Unverified -eq 128){
                $script:partial=Get-SciencePayloadSnapshot $scanner 1
                throw [OperationCanceledException]::new()
            }
        }
        throw 'Payload verification did not stop at the cancellation boundary.'
    } catch [OperationCanceledException]{
        if ($script:partial.unverified_entries -ne 128 -or $script:partial.packages_processed -ne 0){
            throw 'The cancelled batch was not reported accurately.'
        }
    }
    $cache=Join-Path $root 'Library/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache'
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $cache))
    [IO.File]::WriteAllText($cache,'generated for this prefix')
    $gtk=[pscustomobject]@{name='gdk-pixbuf';paths_data=@{paths=@(
        @{_path='Library/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache';path_type='hardlink';sha256=('0'*64)}
    )}}
    $report=Get-ScienceDeepPayloadReport $root @{'gdk-pixbuf'=$gtk}
    if($report.hashes_read -or $report.differences -or $report.generated_caches -ne 1){
        throw 'A generated GTK cache was not classified separately.'
    }
    [IO.File]::Delete($cache)
    if((Get-ScienceDeepPayloadReport $root @{'gdk-pixbuf'=$gtk}).differences -ne 1){
        throw 'A missing GTK cache went undetected.'
    }
    $launcher=Join-Path $root 'Scripts/spyder.exe'
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $launcher))
    [IO.File]::WriteAllText($launcher,'fixture copied GUI launcher')
    [IO.File]::WriteAllText((Join-Path $root 'Scripts/.spyder-base-post-link.bat'),'unqualified hook bytes')
    $spyder=[pscustomobject]@{name='spyder-base';paths_data=@{paths=@(
        @{_path='Scripts/.spyder-base-post-link.bat';path_type='hardlink';
          sha256='30a7571f05abc8733be0b4d1b64bdd3fc652be4b53e004234772df1926ef1895'}
        @{_path='Scripts/gui-64.exe';path_type='hardlink';sha256=(Get-ScienceFileSha256 $launcher)}
        @{_path='Scripts/spyder.exe';path_type='hardlink';sha256=('0'*64)}
    )}}
    $report=Get-ScienceDeepPayloadReport $root @{'spyder-base'=$spyder}
    if($report.hashes_read -ne 2 -or $report.differences -ne 1){
        throw 'The relocated launcher digest or the separate installer hook check was lost.'
    }
    [IO.File]::WriteAllText($launcher,'fixture launcher changed')
    if((Get-ScienceDeepPayloadReport $root @{'spyder-base'=$spyder}).differences -ne 2){
        throw 'An unexpected Spyder launcher change went undetected.'
    }
    Write-Host 'PASS Windows Conda installed-path interpretation and payload verification'
} finally {
    Remove-Item -LiteralPath $root -Recurse -Force
}
