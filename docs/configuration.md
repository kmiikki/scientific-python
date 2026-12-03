# Package configuration and migration

The release template supplies the initial requests. Your active per-user JSON records the requests, version and build constraints, and channel order that Install/update reads. **Package configuration location** shows the file being used.

| Platform | Default active file |
|---|---|
| Ubuntu | `$XDG_CONFIG_HOME/scientific-python/science-release.json`, usually `~/.config/scientific-python/science-release.json` |
| Windows | `%LOCALAPPDATA%\ScientificPython\science-release.json` |

There is one active configuration per user on each platform. The same configuration applies when you select another root. Extracting a new installer leaves the active configuration in place.

## Editing requests

The [default document](../shared/science-release.default.json) illustrates the [schema](../shared/science-release.schema.json). It contains `SchemaVersion`, `Channels` and `ScientificPackages`. Normally edit only the package list. Use named Conda MatchSpecs, one per package, with standard JSON quoting and commas. For example, add `"pingouin"` or replace the existing `"numpy"` entry with `"numpy>=2,<3"`. Duplicate names and invalid requests stop before installation.

Preserve compatible requests for `python`, `python_abi`, `spyder`, `apache-arrow-proc`, `opencv` and `ffmpeg`. Current defaults use Python 3.14 with the GIL, Spyder from 6.1.8 within the 6.x series, CPU Arrow, OpenCV 5.1.0 or later with Qt6 and FFmpeg 9.x GPL. The FFmpeg minimum is 9.0.2 on Ubuntu and 9.0.1 on Windows. The native solver can propose version changes to satisfy the complete request set. Review those changes at its prompt.

The ordered `Channels` array defaults to conda-forge. Use trusted channels, and include any channel used in a qualified request in that array. The installer uses the configured channels for its solves. Changing channels can affect compatibility and provenance.

### Accepting updated release defaults

Interactive Install/update offers absent requests and replacements for recognized unchanged historical defaults. The default answer is **No**. For example, a 42-request configuration can be offered `reportlab`, `pypdf` and `jinja2`. A historical exact Spyder or OpenCV request can be offered the current default when its text still matches the shipped historical value. Customized constraints and channel choices are preserved. A deliberate omission can be offered again. Decline to retain your existing preference.

Accepting a configuration change and approving a native package plan are separate. If the solve fails or you decline the package plan, the accepted configuration remains available for the next run. Reports distinguish the effective requested set from omissions relative to release defaults. See the [earlier default migration evidence](release-package-upgrade.md).

### Optional PyTorch

A clean installation offers **No PyTorch** by default, **PyTorch CPU** and **PyTorch NVIDIA CUDA**. Select **O — Configure optional packages and install/update** to change the saved profile. CPU and No PyTorch skip the CUDA hardware analysis. A changed profile can back up the previous configuration as `science-release.optional-<SHA-256>.json`. A compatible existing version or channel constraint stays in effect.

Torchvision, LightGBM and Pingouin can also be requested. Torchvision may require PyTorch. If a separate request pulls in an unwanted backend, revise the requests after reading the solver's explanation. Removing a request from JSON stops future Install/update runs from requesting it. To remove an already installed package, use its explicit menu action where available or [manual package management](#manual-package-management). Native removal prompts show any affected dependents.

#### CUDA and CEP 46

The CUDA profile checks the NVIDIA driver, its reported CUDA compatibility and the compute capability of visible GPUs. The solver uses the supported device set and package metadata to select a compatible PyTorch build and CUDA version. It checks compatibility with the least-capable GPU when multiple GPUs are visible. A Toolkit that masks the driver's reported CUDA version can be accounted for using independently verified driver information in the subprocess only.

Micromamba remains the primary backend. If the solve specifically needs the CEP 46 `__cuda_arch` virtual package and the executable cannot supply it, the installer may set up Conda with the official NVIDIA plugin in an installer-owned `.science-cuda-solver` directory. Its reported hardware must agree with the separate device checks. The user approves Conda's native plan in the console. An absent fallback or genuine GPU incompatibility prevents that CUDA operation. The fallback is managed under the selected root. The installer can retire it when its ownership checks and the selected backend permit. Diagnostics can report the selected backend and fallback status.

The Linux CUDA profile requests NVCC, target headers and device-link libraries. The qualified CUDA 12.9 toolchain uses prefix-local GCC 14.4 and a glibc 2.39 sysroot for compatibility with the newer Ubuntu host. Activation can supply that compiler through `NVCC_CCBIN`. The Windows profile requests the Windows NVCC metapackage. Installation, updates and execution of prebuilt PyTorch CUDA kernels require no Microsoft development tools. On Windows, compiling CUDA source and validating SASS and PTX JIT with **V** require a compatible x64 MSVC toolset and Windows SDK. [Optional CUDA development tools](windows-installation.md#optional-cuda-development-tools)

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

Independent manual additions can stay installed across normal Install/update. If a manually removed package remains in your JSON, a later approved Install/update can restore it. Review dependency removals in the native plan. For packages available only through pip, use the selected Science interpreter with `-m pip` and keep any pip requirements you need to reproduce. Prefer Conda packages for core compiled dependencies. Replacing a Conda-managed package with a pip wheel can make its records and payload disagree.

## Migration rules

1. A valid active schema-v1 file is kept unless you explicitly accept a change. The installer can associate it with the selected root after reviewing the origin.
2. Prior configuration can be recovered from the installer folder or the root's support location. Ubuntu checks `<root>/share/scientific-python/science-release.json`. Windows checks `<root>\science-release.json`. A legacy Windows JSON without a package list needs its matching `science-release.ps1`. The installer reads supported literal requests without executing that legacy file.
3. Migration retains user additions, removals, versions, builds and channels. Necessary legacy foundation fields can be converted to requests. Before writing migrated configuration, the installer saves the original bytes as `science-release.legacy-<hash>.json`.
4. An existing prefix with uncertain ownership or an unverifiable configuration needs review. Package history and installed dependencies cannot reliably reconstruct the user's entire intent. A genuinely fresh installation with no prior package configuration starts with the complete default request list.

The internal `science-config-origins.json` records associations between configurations and roots. The active file, origin records and backups are outside the fixed installer manifests. The installer checks editable data separately. Maintainers regenerate the source and platform manifests after code or shipped template changes.
