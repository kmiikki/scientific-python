# Retire the installer-owned OpenCL workaround without editing package records or cache links.
function Restore-ScienceLegacyOpenCL {
    param($Layout, $Policy=(Read-ScienceJson (Join-Path $PSScriptRoot 'opencl-approved.json')))
    $prefix = $Layout.Science
    $vendor = Join-Path $prefix 'Library/etc/OpenCL/vendors'
    $hooks = @{
        activate = Join-Path $prefix 'etc/conda/activate.d/khronos-opencl-icd-loader_activate.bat'
        deactivate = Join-Path $prefix 'etc/conda/deactivate.d/khronos-opencl-icd-loader_deactivate.bat'
        helper = Join-Path $vendor 'opencl-helper.bat'
    }
    $worker = Join-Path $vendor 'science-opencl-worker.ps1'
    $config = Join-Path $vendor 'science-opencl-config.json'
    $statePath = Join-Path $prefix '.science-opencl-v12.json'
    $backups = @($hooks.Values | ForEach-Object { $_ + '.orig' })
    if (-not @(@($worker, $config, $statePath) + $backups | Where-Object { Test-Path -LiteralPath $_ }).Count) { return }

    $lockPath = Join-Path $prefix '.science-opencl.lock'
    Assert-ScienceTransactionPath $lockPath
    $lease = [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    try {
        $record = (Get-ScienceRecords $prefix)[$Policy.package.name]
        $approvedBuild = $record.version -ceq $Policy.package.version -and $record.build -ceq $Policy.package.build
        $restore = @{}
        $owned = @()
        foreach ($key in $hooks.Keys) {
            $path = $hooks[$key]
            $backup = $path + '.orig'
            Assert-ScienceTransactionPath $path
            Assert-ScienceTransactionPath $backup
            $current = if ([IO.File]::Exists($path)) { Get-ScienceRecoveryDigest $path }
            $backupVerified = [IO.File]::Exists($backup) -and (Get-ScienceRecoveryDigest $backup) -ceq $Policy.stock.$key
            if ($current -and ($current -ceq $Policy.v11.$key -or $current -ceq $Policy.v12.$key)) {
                if (-not $approvedBuild -or -not $backupVerified) {
                    throw "Legacy OpenCL hook $key needs review. The matching loader build and verified original are required."
                }
                $restore[$key] = [IO.File]::ReadAllBytes($backup)
            } elseif ($approvedBuild -and $current -cne $Policy.stock.$key) {
                throw "Legacy OpenCL hook $key is missing or has unknown contents."
            }
            if ($backupVerified) { $owned += $backup }
        }

        foreach ($path in @($worker, $config, $statePath)) { Assert-ScienceTransactionPath $path }
        if ([IO.File]::Exists($worker) -and (Get-ScienceRecoveryDigest $worker) -ceq $Policy.v12.worker) { $owned += $worker }
        if ([IO.File]::Exists($config)) {
            $oldConfig = Read-ScienceJson $config
            if (@($oldConfig.PSObject.Properties).Count -eq 1 -and $oldConfig.ScratchRoot -ieq $Layout.Tmp) { $owned += $config }
        }
        if ([IO.File]::Exists($statePath)) {
            $oldState = Read-ScienceJson $statePath
            if ($oldState.schema -eq 12 -and $oldState.package.name -ceq $Policy.package.name -and
                $oldState.package.version -ceq $Policy.package.version -and $oldState.package.build -ceq $Policy.package.build -and
                $oldState.action -cin @('Patch','Restore')) { $owned += $statePath }
        }
        if ($record -and -not $approvedBuild) {
            Write-Warning 'Legacy OpenCL files were preserved because a different loader build is installed.'
            return
        }

        # Replace entries atomically. Keep every verified original until all replacements succeed.
        foreach ($key in $restore.Keys) {
            $path = $hooks[$key]
            Set-ScienceAtomicBytes $path $restore[$key]
            if ((Get-ScienceRecoveryDigest $path) -cne $Policy.stock.$key) { throw "OpenCL stock hook verification failed for $key." }
        }
        foreach ($path in $owned) { [IO.File]::Delete($path) }
        if ($owned.Count) { Write-Host 'Retired verified legacy OpenCL workaround files.' }
    } finally { $lease.Dispose() }
}
