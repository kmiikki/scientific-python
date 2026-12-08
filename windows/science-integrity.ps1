# Immutable verification bootstrap. No Python is required.
function Get-ScienceSharedDirectory {
    param([string]$Directory=$PSScriptRoot)
    $child=Join-Path $Directory 'shared'
    if (Test-Path -LiteralPath $child -PathType Container) { return $child }
    return Join-Path (Split-Path -Parent $Directory) 'shared'
}
function Assert-ScienceRegularPath {
    param([string]$Path)
    $nativePath=if ([IO.Path]::IsPathRooted($Path)) { $Path } else {
        $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    }
    $item=[IO.FileInfo]::new($nativePath)
    if (-not $item.Exists -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected regular file: $Path"
    }
    $parent=$item.Directory
    while ($parent) {
        if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Redirected path: $Path" }
        $parent=$parent.Parent
    }
}
function Assert-ScienceBundle {
    param([string]$Directory=$PSScriptRoot)
    $manifest=Join-Path $Directory 'SHA256SUMS.txt'; Assert-ScienceRegularPath $manifest
    $shared=Get-ScienceSharedDirectory $Directory
    $seen=New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    foreach ($line in [IO.File]::ReadAllLines($manifest)) {
        if ($line -cnotmatch '^([0-9a-f]{64})  ([A-Za-z0-9_. /-]+)$') { throw 'Invalid immutable manifest entry.' }
        $expected=$Matches[1];$name=$Matches[2]
        if (-not $seen.Add($name) -or $name -eq 'science-release.json' -or $name -match '(^|/)\.\.(/|$)' -or [IO.Path]::IsPathRooted($name)) { throw "Unsafe immutable entry: $name" }
        $base=$Directory;$relative=$name
        if ($name.StartsWith('shared/')) {$base=$shared;$relative=$name.Substring(7)}
        $path=Join-Path $base $relative;Assert-ScienceRegularPath $path
        $sha=[Security.Cryptography.SHA256]::Create()
        try {$actual=[BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($path))).Replace('-','').ToLowerInvariant()} finally {$sha.Dispose()}
        if ($actual -cne $expected) { throw "Installer SHA256 mismatch: $name" }
    }
    foreach ($name in @('science-update.ps1','science-integrity.ps1','science-config.ps1','science-release.ps1','science-installer-release.json','science-cuda-solver.ps1','shared/science-release.schema.json','shared/science-release.default.json','shared/science-release-previous-defaults.json','shared/StrictJson.cs','shared/science_conda_bridge.py','shared/science_package_report.py','shared/science_reporting.py')) {
        if (-not $seen.Contains($name)) { throw "Immutable manifest is incomplete: $name" }
    }
    foreach ($name in 'SciencePayload.cs','science-validation.ps1','shared/science_validation.py','shared/science_spyder_desktop.py','shared/science_graphical.py','shared/science_cuda_windows.py','shared/science-python-env.json','shared/science-pyvenv.cfg','shared/science_python_acceptance.py') {
        if (-not $seen.Contains($name)) { throw "Immutable manifest is incomplete: $name" }
    }
}
