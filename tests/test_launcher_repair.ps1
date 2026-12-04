[CmdletBinding()]
param([string]$TempRoot = [IO.Path]::GetTempPath())

$ErrorActionPreference = 'Stop'
$source = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows'
$work = Join-Path $TempRoot ('science-launcher-test-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($work)
$nativeWindows = [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
$systemRootBefore = $env:SystemRoot
$utf8 = New-Object Text.UTF8Encoding($true)

function Check {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Put-Json {
    param([string]$Path, $Value)
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 10), $utf8)
}

function Write-Module {
    param([string]$Name, [string]$Text)
    [IO.File]::WriteAllText((Join-Path $bundle $Name), $Text, $utf8)
}

function Get-SafetyFunctions {
    param([string[]]$Names)
    $pending = @($Names)
    foreach ($name in 'science-update.ps1', 'science-common.ps1') {
        $path = Join-Path $source $name
        $tokens = $null
        $errors = $null
        $ast = [Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
        Check (-not $errors.Count) "Unable to parse safety functions in $name."
        foreach ($function in $ast.FindAll({
            param($node)
            $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in $pending
        }, $true)) {
            $function.Extent.Text
            $pending = @($pending | Where-Object { $_ -cne $function.Name })
        }
    }
    Check (-not $pending.Count) ("Missing safety functions: " + ($pending -join ', '))
}

$mockCommon = @'
function Get-ScienceLayoutByMode { param($Mode) $fixture.Layout }
function Resolve-ExistingScienceLayout { param($Mode,[switch]$Interactive) $fixture.Layout }
function Get-ScientificPythonSpyderLauncherPaths { param($Layout) $fixture.Paths }
function Assert-ScienceUserIntegrationPath {
    param([string]$Path)
    if ($nativeWindows) { [ScienceRootNative]::CheckIntegrationFile($Path) }
    else { Assert-ScienceTransactionPath $Path }
}
function Test-ScienceInteractiveConfiguration { $fixture.Case -ne 'noninteractive' }
function Read-Host {
    param([string]$Prompt)
    Check ($Prompt.EndsWith('[y/N]')) 'Launcher repair must default to No.'
    [IO.File]::WriteAllText($fixture.Prompt, $Prompt)
    switch ($fixture.Case) {
        'decline' { return 'n' }
        'empty' { return '' }
        'changed' { [IO.File]::AppendAllText($fixture.Spyder, ' changed') }
    }
    return 'y'
}
function Assert-ScienceNotInUse {
    param($Layout)
    if ($fixture.Case -eq 'busy') { throw 'Close Science before repairing its launchers.' }
}
'@
$mockCom = @'
function New-Object {
    param([string]$ComObject, [Parameter(Position=0)][string]$TypeName,
        [Parameter(Position=1)]$ArgumentList)
    if ($TypeName) {
        return Microsoft.PowerShell.Utility\New-Object -TypeName $TypeName -ArgumentList $ArgumentList
    }
    if ($ComObject -cne 'WScript.Shell') { throw 'Unexpected COM type.' }
    $shell = [pscustomobject]@{}
    $shell | Add-Member ScriptMethod CreateShortcut {
        param($Path)
        $shortcut = if ([IO.File]::Exists($Path)) {
            [IO.File]::ReadAllText($Path) | ConvertFrom-Json
        } else {
            [pscustomobject]@{TargetPath = ''; Arguments = ''; WorkingDirectory = ''; IconLocation = ''; Description = ''}
        }
        $shortcut | Add-Member NoteProperty MockPath $Path
        $shortcut | Add-Member ScriptMethod Save {
            $data = $this | Select-Object TargetPath, Arguments, WorkingDirectory, IconLocation, Description
            [IO.File]::WriteAllText($this.MockPath, ($data | ConvertTo-Json -Compress))
        }
        return $shortcut
    }
    return $shell
}
'@

try {
    if (-not $nativeWindows) { $env:SystemRoot = $work }
    if ($nativeWindows) {
        Add-Type -Path (Join-Path $source 'science-root-native.cs')
        Check ([ScienceRootNative]::IsCloudFilesTag([Convert]::ToUInt32('9000F01A', 16))) 'Cloud Files variant rejected.'
        foreach ($tag in @('A0000003','A000000C','8000001B','9000001C')) {
            Check (-not [ScienceRootNative]::IsCloudFilesTag([Convert]::ToUInt32($tag, 16))) 'A non-cloud reparse tag was accepted.'
        }
    }
    $ownership = (Get-SafetyFunctions @('Get-SciencePreparedInstallationState', 'Assert-ScienceOwnedPrefix',
        'Assert-ScienceTransactionPath','Set-ScienceAtomicBytes','Open-ScienceInstallerLock',
        'New-ScienceBlockingIssue','Throw-SciencePreflight','Write-SciencePreflightFailure',
        'Write-ScienceTransactionJson')) -join "`n"
    $shortcutTest = (Get-SafetyFunctions @('Test-ScientificPythonSpyderShortcut','Get-ScientificPythonSpyderShortcutArguments')) -join "`n"
    $integritySource = (Join-Path $source 'science-integrity.ps1').Replace("'", "''")
    $passed = 0
    $cases = 'check-only', 'approved', 'repeat', 'decline', 'empty', 'noninteractive',
             'wrong-owner', 'wrong-micromamba', 'missing-spyder', 'busy', 'changed', 'foreign-shortcut', 'locked'
    if ($nativeWindows) { $cases += 'junction-desktop' }
    foreach ($name in $cases) {
        $caseRoot = Join-Path $work $name
        $root = Join-Path $caseRoot 'root with spaces'
        $bin = Join-Path $caseRoot 'bin'
        $desktop = Join-Path $caseRoot 'redirected desktop with spaces'
        $bundle = Join-Path $caseRoot 'bundle'
        $science = Join-Path $root 'envs/science'
        foreach ($directory in $bin, $bundle, (Join-Path $science 'Scripts')) {
            [void][IO.Directory]::CreateDirectory($directory)
        }
        if ($name -eq 'junction-desktop') {
            $elsewhere = Join-Path $caseRoot 'outside Desktop'
            [void][IO.Directory]::CreateDirectory($elsewhere)
            [void](New-Item -ItemType Junction -Path $desktop -Target $elsewhere)
        } else {
            [void][IO.Directory]::CreateDirectory($desktop)
        }
        $micromamba = Join-Path $bin 'micromamba.exe'
        $python = Join-Path $science 'python.exe'
        $spyder = Join-Path $science 'Scripts/spyder.exe'
        foreach ($path in $micromamba, $python, $spyder) {
            [IO.File]::WriteAllText($path, 'inert fixture')
        }
        $layout = [pscustomobject]@{
            Root = $root; Science = $science; Bin = $bin; Micromamba = $micromamba
            Mode = 'Home'; Sid = 'S-1-5-21-1-2-3-1001'; State = Join-Path $root 'installation.json'
        }
        $paths = [pscustomobject]@{
            Script = Join-Path $root 'start-spyder.ps1'
            Command = Join-Path $bin 'science-spyder.cmd'
            Shortcut = Join-Path $desktop 'Scientific Python science - Spyder.lnk'
        }
        $fixture = @{Layout = $layout; Paths = $paths; Spyder = $spyder; Prompt = Join-Path $caseRoot 'prompt.txt'; Case = $name}
        $owner = 'a' * 32
        $marker = Join-Path $science '.science-environment-owner'
        Put-Json $layout.State @{
            schema_version = 2; root = $root; user_sid = $layout.Sid; layout_mode = $layout.Mode
            micromamba = $micromamba; science_owner_id = $owner; finalization_stage = 'complete'
        }
        $recordedOwner = if ($name -eq 'wrong-owner') { 'b' * 32 } else { $owner }
        Put-Json $marker @{prefix = $science; sid = $layout.Sid; id = $recordedOwner}
        Put-Json (Join-Path $bundle 'science-installer-release.json') @{
            MicromambaSha256 = (Get-FileHash -LiteralPath $micromamba -Algorithm SHA256).Hash
        }
        foreach ($file in '09-repair-launchers.ps1', '02-install-science.ps1', 'science-launcher-common.ps1', 'spyder-launcher.ps1') {
            Copy-Item -LiteralPath (Join-Path $source $file) -Destination $bundle
        }
        Write-Module 'science-integrity.ps1' (". '$integritySource'`nfunction Assert-ScienceBundle {}")
        Write-Module 'science-common.ps1' ("$shortcutTest`n$mockCommon")
        Write-Module 'science-config.ps1' 'function Read-ScienceJson {param($Path) [IO.File]::ReadAllText($Path) | ConvertFrom-Json}'
        if (-not $nativeWindows) { $ownershipWithCom = $ownership + "`n" + $mockCom } else { $ownershipWithCom = $ownership }
        Write-Module 'science-update.ps1' $ownershipWithCom
        if ($name -eq 'wrong-micromamba') { [IO.File]::AppendAllText($micromamba, ' replaced') }
        if ($name -eq 'missing-spyder') { [IO.File]::Delete($spyder) }
        if ($name -eq 'foreign-shortcut') { [IO.File]::WriteAllText($paths.Shortcut, 'foreign shortcut') }

        $entry = Join-Path $bundle '09-repair-launchers.ps1'
        $lockPath = Join-Path $root '.science-update.lock'
        $held = if ($name -eq 'locked') {
            [IO.File]::Open($lockPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        }
        $failure = $null
        try {
            $output = @(& $entry -Apply:($name -ne 'check-only') 6>&1)
            if($LASTEXITCODE -ne 0){
                throw ('Repair exited with code '+$LASTEXITCODE+"`n"+($output | Out-String))
            }
            if ($name -eq 'repeat') { $output += @(& $entry -Apply 6>&1) }
        } catch { $failure = $_.Exception.Message }
        finally { if ($held) { $held.Dispose() } }

        $expectedFailure = switch ($name) {
            'noninteractive' { 'interactive console' }
            'wrong-owner' { 'ownership evidence' }
            'wrong-micromamba' { 'verified executable hash' }
            'missing-spyder' { 'spyder.exe' }
            'busy' { 'Close Science' }
            'changed' { 'inputs changed' }
            'foreign-shortcut' { 'different shortcut' }
            'locked' { 'process|being used|sharing' }
            'junction-desktop' { 'redirected integration path' }
        }
        if ($expectedFailure) {
            Check ($failure -match $expectedFailure) "$name returned unexpected result: $failure"
        } else {
            Check (-not $failure) "$name failed: $failure"
        }
        $shouldWrite = $name -in 'approved', 'repeat'
        Check ([IO.File]::Exists($paths.Script) -eq $shouldWrite) "$name wrote an unexpected launcher script."
        Check ([IO.File]::Exists($paths.Command) -eq $shouldWrite) "$name wrote an unexpected command wrapper."
        if ($shouldWrite) {
            Check ([IO.File]::Exists($paths.Shortcut)) 'Spyder shortcut was absent.'
            Check ([IO.File]::ReadAllText($paths.Command).Contains($paths.Script)) 'Command targets a different launcher.'
            Check ([IO.File]::ReadAllText($paths.Script) -ceq [IO.File]::ReadAllText((Join-Path $source 'spyder-launcher.ps1'))) 'Wrong installed script.'
        }
        if ($name -eq 'foreign-shortcut') {
            Check ([IO.File]::ReadAllText($paths.Shortcut) -ceq 'foreign shortcut') 'Foreign shortcut was overwritten.'
        }
        $shouldPrompt = $name -in 'approved', 'repeat', 'decline', 'empty', 'changed', 'locked'
        Check ([IO.File]::Exists($fixture.Prompt) -eq $shouldPrompt) "$name handled confirmation incorrectly."
        Check ([IO.File]::ReadAllText($python) -ceq 'inert fixture') 'Science runtime was modified.'
        [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None).Dispose()
        $passed++
        Write-Host "PASS launcher repair $name"
    }
    if (-not $nativeWindows) { Write-Host 'Native WScript.Shell shortcut creation requires Windows.' }
    Write-Host "RESULT tests=$passed failed=0"
} finally {
    $env:SystemRoot = $systemRootBefore
    Remove-Item -LiteralPath $work -Recurse -Force
}
