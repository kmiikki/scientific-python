[CmdletBinding()]
param([string]$TempRoot = [IO.Path]::GetTempPath())

$ErrorActionPreference = 'Stop'
$windows = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows'
. (Join-Path $windows 'science-common.ps1')
. (Join-Path $windows 'science-release.ps1')
. (Join-Path $windows 'science-update.ps1')
. (Join-Path $windows 'science-root-removal.ps1')

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
public static class ScienceRootNative {
    public static string Prefix;
    public static bool Fail;
    public static string Inspect(string path, bool testDelete) {
        return "12345678:0000000000000001:00000010:0000000000000000:0000000000000000";
    }
    public static void Remove(string path, string expected, IDictionary<string,string> snapshot) {
        if (path != Prefix && !path.StartsWith(Prefix + Path.DirectorySeparatorChar, StringComparison.Ordinal))
            throw new InvalidOperationException("Unexpected deletion target: " + path);
        if (Fail) throw new IOException("Fixture refused deletion");
        if (Directory.Exists(path)) Directory.Delete(path, false);
        else File.Delete(path);
    }
}
'@

function Check($Condition, [string]$Message) { if (-not $Condition) { throw $Message } }

$work = Join-Path $TempRoot ('science-remove-test-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($work)
try {
    $source = Join-Path $windows '04-remove-science.ps1'
    $tokens = $null; $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseFile($source, [ref]$tokens, [ref]$errors)
    Check (-not $errors.Count) 'The removal script did not parse.'
    $entry = $ast.EndBlock.Statements | Where-Object {
        $_ -is [Management.Automation.Language.FunctionDefinitionAst] -and $_.Name -ceq 'Remove-SciencePrefixRegistration'
    } | Select-Object -First 1
    Check ($null -ne $entry) 'The removal body could not be located.'
    $testScript = Join-Path $work 'remove.ps1'
    $body = [IO.File]::ReadAllText($source).Substring($entry.Extent.StartOffset).Replace(
        'Remove-SciencePrefixRegistration $layout.Science',
        'Remove-SciencePrefixRegistration $layout.Science -RegistryHome $fixture.Home')
    [IO.File]::WriteAllText($testScript, ('param([string]$Mode)' + "`n" + $body), [Text.UTF8Encoding]::new($true))

    function Resolve-ExistingScienceLayout { return $fixture.Layout }
    function Test-ScienceInteractiveConfiguration { return $true }
    function Assert-ScienceNotInUse {
        $fixture.Usage++
        if ($fixture.Name -eq 'in-use' -and $fixture.Usage -eq 2) { throw 'Science is in use.' }
    }
    function Read-Host {
        param([string]$Prompt)
        Write-Host $Prompt
        if ($fixture.Name -eq 'changed-owner') {
            Write-ScienceTransactionJson $marker @{prefix=$prefix;sid='other-user';id=$id}
        }
        if ($fixture.Name -eq 'cancel') { return '' }
        return 'y'
    }
    function Get-ScienceOwnedCudaToolDirectory {}
    function Remove-ScienceCudaTool {}
    function Remove-ScientificPythonSpyderLauncher { $fixture.Shortcuts++ }
    function Get-ScienceRootSnapshot {
        param([string]$Root)
        $snapshot = New-Object 'Collections.Generic.Dictionary[string,string]'
        foreach ($path in @((Get-Item -LiteralPath $Root)) + @(Get-ChildItem -LiteralPath $Root -Recurse -Force)) {
            $snapshot.Add($path.FullName, 'fixture')
        }
        return ,$snapshot
    }

    $prompt = 'Remove Science, its shortcuts and its optional CUDA fallback? [y/N]'
    $cases = 'cancel','managed','interrupted-create','legacy','foreign-owner','changed-owner','in-use','delete-failure','unproven-legacy'
    foreach ($case in $cases) {
        $root = Join-Path $work $case
        $prefix = Join-Path $root 'envs/science'
        $other = Join-Path $root 'envs/diranalyser'
        $userHome = Join-Path $root 'home'
        $meta = Join-Path $prefix 'conda-meta'
        foreach ($path in $meta, $other, (Join-Path $root 'pkgs'), (Join-Path $root 'tmp'), (Join-Path $userHome '.conda')) {
            [void][IO.Directory]::CreateDirectory($path)
        }
        $sentinel = Join-Path $other 'keep.txt'
        $cache = Join-Path $root 'pkgs/keep.txt'
        $config = Join-Path $userHome 'science-release.json'
        foreach ($path in $sentinel, $cache, $config) { [IO.File]::WriteAllText($path, 'keep') }
        $registry = Join-Path $userHome '.conda/environments.txt'
        $registryBefore = "$other`r`n$prefix`n"
        [IO.File]::WriteAllText($registry, $registryBefore, [Text.UTF8Encoding]::new($true))

        $layout = [pscustomobject]@{
            Mode='Home'; Root=$root; Science=$prefix; Pkgs=(Join-Path $root 'pkgs')
            Micromamba=(Join-Path $root 'absent-micromamba.exe'); State=(Join-Path $root 'state.json')
            Tmp=(Join-Path $root 'tmp'); Sid='fixture-user'
        }
        $fixture = @{Name=$case; Layout=$layout; Home=$userHome; Usage=0; Shortcuts=0}
        $id = 'a' * 32
        $state = @{root=$root; micromamba=$layout.Micromamba; user_sid=$layout.Sid; layout_mode=$layout.Mode;
                   finalization_stage='complete'; science_owner_id=$id}
        $marker = Join-Path $prefix '.science-environment-owner'
        $legacy = $case -in 'legacy','unproven-legacy'
        if ($legacy) {
            $state.Remove('science_owner_id')
            $state.finalization_stage = 'package-commit'
            $state.approved_transaction = 'science-transaction-' + ('b' * 32)
            $evidence = Join-Path $layout.Tmp $state.approved_transaction
            [void][IO.Directory]::CreateDirectory($evidence)
            $previous = Join-Path $evidence 'approved-lock.json'
            Write-ScienceTransactionJson $previous @{schema=1; prefix=$prefix; before=@()}
            $state.approved_lock_sha256 = if ($case -eq 'legacy') { Get-ScienceFileSha256 $previous } else { 'c' * 64 }
        } elseif ($case -eq 'interrupted-create') {
            $state.native_operation = 'create'
            $state.science_prefix_identity = '12345678:0000000000000001'
        } else {
            $sid = if ($case -eq 'foreign-owner') { 'other-user' } else { $layout.Sid }
            Write-ScienceTransactionJson $marker @{id=$id; sid=$sid; prefix=$prefix}
        }
        Write-ScienceTransactionJson $layout.State $state
        $stateBefore = Get-ScienceFileSha256 $layout.State
        [ScienceRootNative]::Prefix = $prefix
        [ScienceRootNative]::Fail = $case -eq 'delete-failure'

        $messages = @(& $testScript -Mode Home 6>&1 | ForEach-Object { $_.ToString() })
        $code = $LASTEXITCODE
        $approved = $case -in 'managed','interrupted-create','legacy'
        $joined = $messages -join "`n"
        $prompted = [Array]::IndexOf($messages, $prompt)
        if ($case -in 'foreign-owner','unproven-legacy') {
            Check ($prompted -eq -1) "Unknown ownership reached approval: $joined"
        } else {
            Check ($prompted -gt 0 -and $messages[$prompted-1] -ceq "Selected environment: $prefix") "The selected prefix did not precede confirmation: $joined"
        }
        Check ([IO.Directory]::Exists($prefix) -eq (-not $approved)) "Unexpected prefix change: $joined"
        if ($approved) {
            Check ($code -eq 0 -and $fixture.Shortcuts -eq 1 -and $fixture.Usage -eq 2) "Removal failed: $joined"
            Check ((Read-ScienceJson $layout.State).finalization_stage -ceq 'removed') 'The removal state was not saved.'
            Check ([IO.File]::ReadAllText($registry) -ceq "$other`r`n") 'Registry lost a sibling or retained Science.'
            if ($legacy) { Check ([IO.File]::Exists($previous)) 'The legacy evidence was removed.' }
        } else {
            Check ($code -eq $(if ($case -eq 'cancel') { 0 } else { 1 })) "Unexpected exit code: $joined"
            Check ($fixture.Shortcuts -eq 0 -and (Get-ScienceFileSha256 $layout.State) -ceq $stateBefore) 'Unexpected finalization.'
            Check ([IO.File]::ReadAllText($registry) -ceq $registryBefore) 'Registry changed before removal.'
        }
        foreach ($path in $sentinel, $cache, $config) {
            Check ([IO.File]::ReadAllText($path) -ceq 'keep') 'Other data changed.'
        }
        Write-Host "PASS selected-prefix removal $case"
    }
    $recovery = Join-Path $windows '11-repair-package-records.ps1'
    $ast = [Management.Automation.Language.Parser]::ParseFile($recovery, [ref]$tokens, [ref]$errors)
    Check (-not $errors.Count) 'The recovery script did not parse.'
    $find = $ast.Find({
        param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Get-ScienceLegacyDisposables'
    }, $true)
    . ([scriptblock]::Create($find.Extent.Text))
    foreach ($name in @('cache','download-prefix','channel','record-backup')) {
        [void][IO.Directory]::CreateDirectory((Join-Path $evidence $name))
    }
    $state.approved_lock_sha256 = Get-ScienceFileSha256 $previous
    $targets = @(Get-ScienceLegacyDisposables $layout $state)
    Check ((($targets | ForEach-Object { Split-Path $_ -Leaf }) -join '|') -ceq 'cache|download-prefix') 'Legacy cleanup included retained evidence.'
    $state.approved_lock_sha256 = 'f' * 64
    Check (-not @(Get-ScienceLegacyDisposables $layout $state).Count) 'An unverified legacy directory was offered for cleanup.'
    Write-Host 'PASS legacy work inventory limits and intact evidence'

    $move = $ast.Find({
        param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Move-ScienceIncompleteLegacyPrefix'
    }, $true)
    . ([scriptblock]::Create($move.Extent.Text))
    Write-ScienceTransactionJson $previous @{schema=1;prefix=$prefix;before=@();after=@(@{name='python'})}
    Write-ScienceTransactionJson (Join-Path $evidence 'commit-verification.json') @{completed=$false;transaction_state='state-uncertain'}
    [IO.File]::WriteAllText((Join-Path $prefix 'remaining.txt'), 'partial payload')
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'unmanaged') 'An unsealed legacy approval authorized recovery.'
    $state.approved_lock_sha256 = Get-ScienceFileSha256 $previous
    Write-ScienceTransactionJson $layout.State $state
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'legacy-incomplete') 'The verified partial 0.9.3 create was not recognized.'
    $blocked = $false
    try { Assert-ScienceOwnedPrefix $layout (Get-SciencePreparedInstallationState $layout) } catch { $blocked = $true }
    Check $blocked 'Partial legacy evidence authorized direct deletion.'
    Move-ScienceIncompleteLegacyPrefix $layout (Get-SciencePreparedInstallationState $layout)
    $saved = @(Get-ChildItem -LiteralPath $layout.Root -Filter '.science-legacy-science-*' -Directory -Force)
    Check ($saved.Count -eq 1 -and [IO.File]::ReadAllText((Join-Path $saved[0].FullName 'remaining.txt')) -ceq 'partial payload') 'Legacy recovery did not retain the old payload.'
    Check ((Get-ScienceRecoveryStatus $layout (Get-SciencePreparedInstallationState $layout)) -ceq 'new') 'Legacy recovery did not free the Science prefix.'
    Check ([IO.File]::Exists($previous) -and [IO.File]::ReadAllText($sentinel) -ceq 'keep') 'Legacy recovery changed the evidence or sibling.'
    Write-Host 'PASS verified partial legacy creation is moved aside only after approval'
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force
}
