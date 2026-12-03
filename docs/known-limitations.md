# Known limitations

## Platform acceptance

Scientific Python 0.9.4 targets Windows 11 x64 with Windows PowerShell 5.1 and Ubuntu 24.04/26.04 LTS x86-64. Physical Windows installation, UAC, NTFS and GUI acceptance, and the full native Ubuntu acceptance runs are separate from synthetic and portable development tests. Earlier releases' results establish behavior only for the tested releases and machines. [Current results and historical scope](testing.md)

Windows Unicode paths, long paths, Home/Safe, desktop shortcuts, OpenCL and the native MSVC/SDK toolchain need acceptance in the actual user session. The earlier Windows OpenCV 5.1 test with HDF5 1.14.6 could not read one HDF5 2.2.0 `libver='latest'` sample. Keep source samples read-only when checking data compatibility.

## Configuration and package management

- There is one active configuration per user per platform. Missing defaults and recognized historical defaults are offered for separate approval. Deliberately omitted defaults can be offered again.
- Removing a request from JSON and uninstalling a package are separate actions. Dependency conflicts and changes are reported by the selected native package manager. Inspect the complete plan before approval.
- Check channel compatibility and credentials for any custom channel. Foundation constraints target the supported Python, Spyder, OpenCV and FFmpeg configuration.
- Native package operations can fail after modifying the environment, for example on cancellation, cache errors, an unavailable archive or full storage. Read the console result and [recovery guidance](package-recovery.md).
- Installer and bootstrap hashes verify consistency with a trusted source. Obtain the installer from a trusted source.

## CUDA

An available solver result and a working CUDA binary do not establish PTX JIT compatibility. An NVIDIA driver can support native execution using minor-version compatibility while rejecting newer PTX. CUDA 13.4 native execution passed earlier on a driver that rejected PTX 9.4. Choose a qualified profile and use Validation for NVCC and JIT checks. Physical Windows CUDA acceptance remains pending. [CUDA configuration](configuration.md#cuda-and-cep-46) · [NVIDIA minor-version compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html)

## Diagnostics and reporting

Use **D — Diagnostics** and include the platform, installer version, action, package-manager result and exact failure message. Review logs before sharing and remove private paths, credentials, channel secrets and project data. Retain the selected prefix and earlier recovery evidence if ownership or completeness is uncertain. [Diagnostics and recovery](package-recovery.md)

DirectShow device names and V4L2 capture nodes vary by device and backend. Keep the hardware result separate from the installer result. [Camera testing](camera-testing.md)
