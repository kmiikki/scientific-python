# Package configuration and migration

The release template supplies the initial requests. Choose **C — Configure scientific packages** to see the absolute path, edit the list in the system editor or restore the ordinary defaults.

| Platform | Editable package list |
|---|---|
| Ubuntu | `$XDG_CONFIG_HOME/scientific-python/packages.txt`, usually `~/.config/scientific-python/packages.txt` |
| Windows | `%LOCALAPPDATA%\ScientificPython\packages.txt` |

## Editing requests

Use one Conda MatchSpec per line. Comments begin with `#`. Blank lines are ignored. A plain name such as `pandas` or a constraint such as `pandas>=2.2,<4` is valid. Remove a line to stop requesting that package. Uninstalling an installed package is a separate native operation. Save and choose **1 — Install/update** to review any resulting package changes.

The installer stores channels and special requests in `science-release.json`. This includes the Python ABI, Spyder compatibility, CPU Arrow, OpenCV Qt6, FFmpeg GPL and PyTorch or its installer-selected CUDA development packages. Menu **O** handles optional PyTorch. Existing channel order, constraints and approved decisions are carried forward when Update or menu C first creates the list.

### Accepting updated release defaults

Ordinary requests follow the saved list. **C → Restore default package list** explicitly reloads the ordinary defaults. The installer can still offer to replace a recognized historical constraint for an installer-managed package. Review it separately from the native package plan. Validation checks the requested packages and separately reports coverage of the release defaults.

### Optional PyTorch

A clean installation offers **No PyTorch** by default, **PyTorch CPU** and **PyTorch NVIDIA CUDA**. Select **O — Configure optional packages and install/update** to change the saved profile. CPU and No PyTorch skip the CUDA hardware analysis. A changed profile can back up the previous configuration as `science-release.optional-<SHA-256>.json`. A compatible existing version or channel constraint stays in effect.

Torchvision, LightGBM and Pingouin can also be requested. Torchvision may require PyTorch. If a separate request pulls in an unwanted backend, revise the requests after reading the solver's explanation. Removing a request from JSON stops future Install/update runs from requesting it. To remove an already installed package, use its explicit menu action where available or [manual package management](#manual-package-management). Native removal prompts show any affected dependents.

#### CUDA and CEP 46

The CUDA profile checks the NVIDIA driver, its reported CUDA compatibility and the compute capability of visible GPUs. The solver uses the supported device set and package metadata to select a compatible PyTorch build and CUDA version. It checks compatibility with the least-capable GPU when multiple GPUs are visible. A Toolkit that masks the driver's reported CUDA version can be accounted for using independently verified driver information in the subprocess only.

Micromamba remains the primary backend. If the solve specifically needs the CEP 46 `__cuda_arch` virtual package and the executable cannot supply it, the installer may set up Conda with the official NVIDIA plugin in an installer-owned `.science-cuda-solver` directory. Its reported hardware must agree with the separate device checks. The user approves Conda's native plan in the console. An absent fallback or genuine GPU incompatibility prevents that CUDA operation. The fallback is managed under the selected root. The installer can retire it when its ownership checks and the selected backend permit. Diagnostics can report the selected backend and fallback status.

The Linux CUDA profile requests NVCC, target headers and device-link libraries. The qualified CUDA 12.9 toolchain used prefix-local GCC 14.4 and glibc sysroot 2.39. The installer accepts GCC 6–14 releases and sysroots below glibc 2.40, so the native solver can choose a supported combination. [NVIDIA compiler policy](https://docs.nvidia.com/cuda/archive/12.9.0/cuda-installation-guide-linux/index.html#host-compiler-support-policy) Activation can supply that compiler through `NVCC_CCBIN`. The Windows profile requests the Windows NVCC metapackage. Installation, updates and execution of prebuilt PyTorch CUDA kernels require no Microsoft development tools. On Windows, compiling CUDA source and validating SASS and PTX JIT with **V** require a compatible x64 MSVC toolset and Windows SDK. [Optional CUDA development tools](windows-installation.md#optional-cuda-development-tools)

A short synchronized PyTorch GPU calculation checks the installed CUDA runtime during a normal CUDA installation. Test NVCC, PTX JIT and GUI workflows separately with **Validation**. Prior testing showed working CUDA 13.4 native GPU code with a driver that rejected PTX 9.4 JIT. CUDA 12.9 passed NVCC, PTX 8.8 and Triton JIT on the tested RTX 5060 Ti. See [testing](testing.md#093-candidate-acceptance) and [known platform limits](known-limitations.md).

On Windows, the installer tries the driver-native runtime range first. An unsatisfiable Conda fallback on an existing prefix can reconsider installed dependencies while retaining explicit requirements and normal package pins. A qualified minor-compatibility retry expands the upper runtime bound. Conda displays the actual version changes for approval. Review that plan and run **V** afterwards to check both NVCC machine code and PTX JIT. [Windows RC4 measurements](testing.md#cuda-solver-and-hardware)

## Manual package management

Close Spyder, kernels and other Science processes. Use the root, executable and prefix displayed by **Info** or **Diagnostics**. The following examples use the Ubuntu Recommended or Windows Home layout, with conda-forge as the configured channel. Replace all three paths and channel arguments if your layout differs. Leave off `-y` so you can review each operation.

### Ubuntu

```bash
root="$HOME/micromamba"
prefix="$root/envs/science"
mamba="$root/bin/micromamba"
"$mamba" install -r "$root" -p "$prefix" --override-channels -c conda-forge pingouin
"$mamba" remove -r "$root" -p "$prefix" --no-prune-deps pingouin
```

### Windows PowerShell

```powershell
$root = Join-Path $env:USERPROFILE 'micromamba'
$prefix = Join-Path $root 'envs\science'
$mamba = Join-Path $env:LOCALAPPDATA 'micromamba\micromamba.exe'
& $mamba install -r $root -p $prefix --override-channels -c conda-forge pingouin
& $mamba remove -r $root -p $prefix --no-prune-deps pingouin
```

Independent manual additions can stay installed across normal Install/update. If a manually removed package remains in your package list, a later approved Install/update can restore it. Review dependency removals in the native plan. The installer uses approved Conda channels and has no automatic pip fallback. A dependency available only through pip requires a separate proposal and owner approval. For any approved exception, preserve the reproducible requirements and the versions and payloads of Conda-managed dependencies. Keep external user-site packages outside Science. [Python isolation](python-isolation.md)

For reproducibility you can save the output of `micromamba list -r "<selected-micromamba-root>" -n science --explicit` as a separate platform-specific snapshot. The installer's normal Update follows the active requests and the native solver.

## Migration rules

RC7 transfers ordinary requests to `packages.txt` before trimming the technical JSON. If the operation is repeated, the already published package list remains authoritative. Old JSON and root-local copies are valid recovery inputs. Installed package names never substitute for the user's requested list.

1. A valid active schema-v1 file is kept unless you explicitly accept a change. The installer can associate it with the selected root after reviewing the origin.
2. Prior configuration can be recovered from the installer folder or the root's support location. Ubuntu checks `<root>/share/scientific-python/science-release.json`. Windows checks `<root>\science-release.json`. A legacy Windows JSON without a package list needs its matching `science-release.ps1`. The installer reads supported literal requests without executing that legacy file.
3. Migration retains user additions, removals, versions, builds and channels. Necessary legacy foundation fields can be converted to requests. Before writing migrated configuration, the installer saves the original bytes as `science-release.legacy-<hash>.json`.
4. An existing prefix with uncertain ownership or an unverifiable configuration needs review. Package history and installed dependencies cannot reliably reconstruct the user's entire intent. A genuinely fresh installation with no prior package configuration starts with the complete default request list.

The internal `science-config-origins.json` records associations between configurations and roots. The active file, origin records and backups are outside the fixed installer manifests. The installer checks editable data separately. Maintainers regenerate the source and platform manifests after code or shipped template changes.
