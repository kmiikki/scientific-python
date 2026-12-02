# Own the optional CEP 46 solver separately from the Science prefix.
$script:ScienceCudaToolRequests=@('conda=26.10.0','nvidia-virtual-packages=0.3.0')

function Get-ScienceCudaToolDirectory {
    param($Layout)
    return Join-Path $Layout.Root '.science-cuda-solver'
}
function Get-ScienceOwnedCudaToolDirectory {
    param($Layout)
    $path=Get-ScienceCudaToolDirectory $Layout
    Assert-ScienceTransactionPath $path
    if(-not (Test-Path -LiteralPath $path)){return}
    $receipt=Read-ScienceJson (Join-Path $path 'owner.json')
    if($receipt.schema -ne 1 -or $receipt.product -cne 'scientific-python' -or
            $receipt.scope -cne 'cuda-solver' -or $receipt.root -cne $Layout.Root){
        throw 'Unowned CUDA fallback directory is preserved.'
    }
    return $path
}
function Get-ScienceCudaToolStatus {
    param($Layout)
    try {
        $path=Get-ScienceOwnedCudaToolDirectory $Layout
        if(-not $path){return @{state='absent'}}
        $versions=@{}
        foreach($spec in $script:ScienceCudaToolRequests){
            $name,$version=$spec.Split('=')
            $meta=Join-Path $path 'tool/conda-meta'
            Assert-ScienceTransactionPath $meta
            $files=@(Get-ChildItem -LiteralPath $meta -Filter "$name-*.json" -File -ErrorAction SilentlyContinue |
                Where-Object {$_.Name -cmatch ('^'+[regex]::Escape($name)+'-\d')})
            if($files.Count -ne 1){return @{state='incomplete'}}
            $record=Read-ScienceJson $files[0].FullName
            if($record.name -cne $name -or $record.version -cne $version){return @{state='incomplete'}}
            $versions[$name]=$version
        }
        Assert-ScienceRegularPath (Join-Path $path 'tool/python.exe')
        return @{state='ready';versions=$versions}
    }catch{return @{state='unverified'}}
}
function Remove-ScienceCudaToolTree {
    param([string]$Path)
    Assert-ScienceTransactionPath $Path
    if(-not [IO.Directory]::Exists($Path)){return}
    $dirs=[Collections.Generic.Stack[string]]::new()
    $dirs.Push($Path)
    while($dirs.Count){
        foreach($item in Get-ChildItem -LiteralPath ($dirs.Pop()) -Force -ErrorAction Stop){
            if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Redirected CUDA fallback path is preserved.'}
            if($item.PSIsContainer){$dirs.Push($item.FullName)}
        }
    }
    [IO.Directory]::Delete($Path,$true)
}
function Remove-ScienceCudaTool {
    param($Layout)
    $path=Get-ScienceOwnedCudaToolDirectory $Layout
    if(-not $path){return}
    foreach($item in Get-ChildItem -LiteralPath $path -Force -ErrorAction Stop){
        if($item.Name -ceq 'owner.json'){continue}
        if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Redirected CUDA fallback path is preserved.'}
        if($item.PSIsContainer){Remove-ScienceCudaToolTree $item.FullName}
        else{[IO.File]::Delete($item.FullName)}
    }
    $receipt=Join-Path $path 'owner.json'
    Assert-ScienceRegularPath $receipt
    [IO.File]::Delete($receipt)
    [IO.Directory]::Delete($path,$false)
}
function Initialize-ScienceCudaTool {
    param($Layout)
    $path=Get-ScienceOwnedCudaToolDirectory $Layout
    if(-not $path){
        $path=Get-ScienceCudaToolDirectory $Layout
        [void][IO.Directory]::CreateDirectory($path)
        Write-ScienceTransactionJson (Join-Path $path 'owner.json') @{
            schema=1;product='scientific-python';scope='cuda-solver';root=$Layout.Root
        }
    }
    if((Get-ScienceCudaToolStatus $Layout).state -cne 'ready'){
        $private=Join-Path $path 'bootstrap'
        $tool=Join-Path $path 'tool'
        Remove-ScienceCudaToolTree $private
        Remove-ScienceCudaToolTree $tool
        $home=Join-Path $private 'home'
        [void][IO.Directory]::CreateDirectory($home)
        try {
            $environment=@{MAMBA_ROOT_PREFIX=(Join-Path $private 'root');CONDA_PKGS_DIRS=(Join-Path $private 'pkgs')
                HOME=$home;USERPROFILE=$home;LOCALAPPDATA=$home;APPDATA=$home;TEMP=$private;TMP=$private;CONDA_REGISTER_ENVS='false'}
            $arguments=@('create','--no-rc','-p',$tool,'--override-channels','-c','conda-forge',
                '--strict-channel-priority','--no-pyc','--json','-y')+$script:ScienceCudaToolRequests
            $result=Invoke-ScienceNative $Layout.Micromamba $arguments $environment -TimeoutSeconds 1800
            if($result.ExitCode -ne 0 -or (ConvertFrom-ScienceTransactionJson $result.Stdout).success -ne $true){
                throw 'Could not provision the isolated CUDA fallback.'
            }
        }finally{Remove-ScienceCudaToolTree $private}
    }
    if((Get-ScienceCudaToolStatus $Layout).state -cne 'ready'){throw 'CUDA fallback tool package identities could not be verified.'}
    $work=Join-Path $path 'work'
    Remove-ScienceCudaToolTree $work
    [void][IO.Directory]::CreateDirectory($work)
    return $path
}
function Invoke-ScienceCudaBridge {
    param($Layout,$Fallback,[hashtable]$Request)
    $path=Get-ScienceOwnedCudaToolDirectory $Layout
    if(-not $path -or $path -cne $Fallback.Tool -or (Get-ScienceCudaToolStatus $Layout).state -cne 'ready'){
        throw 'CUDA fallback identity changed during the operation.'
    }
    $work=Join-Path $path 'work'
    Assert-ScienceTransactionPath $work
    $Request.work=$work
    $Request.prefix=$Layout.Science
    $Request.driver=$Fallback.Settings.Driver
    $Request.architecture=$Fallback.Settings.Architecture
    if(-not $Request.cache){$Request.cache=Join-Path $work 'pkgs'}
    $file=Join-Path $work 'request.json'
    Write-ScienceTransactionJson $file $Request
    $python=Join-Path $path 'tool/python.exe'
    $bridge=Join-Path (Get-ScienceSharedDirectory) 'science_conda_bridge.py'
    $envMap=@{Path=((Join-Path $path 'tool/Library/bin')+';'+$env:Path);TEMP=$work;TMP=$work;PYTHONIOENCODING='utf-8'}
    $result=Invoke-ScienceNative $python @('-I',$bridge,$file) $envMap -TimeoutSeconds 2450
    if($result.ExitCode -eq 0 -and (ConvertFrom-ScienceTransactionJson $result.Stdout).success -eq $false){
        $result.ExitCode=1
    }
    return $result
}
