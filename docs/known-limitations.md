# Known limitations

## Platform acceptance

Scientific Python 0.9.4 targets Windows 11 x64 with Windows PowerShell 5.1 and Ubuntu 24.04/26.04 LTS x86-64. Physical Windows installation, UAC, NTFS and GUI acceptance, and the full native Ubuntu acceptance runs are separate from synthetic and portable development tests. Earlier releases' results establish behavior only for the tested releases and machines. [Current results and historical scope](testing.md)

Windows Unicode paths, the Home/Safe and UAC flows and launch from the synced desktop have separate acceptance cases in the original user session. The earlier Windows OpenCV 5.1 test with HDF5 1.14.6 could not read one HDF5 2.2.0 `libver='latest'` sample. Keep source samples read-only when checking data compatibility.

The qualified Windows OpenCV 5.1 Qt6 build has OpenCL compiled out. Availability and enablement depend on the resolved build and driver. RC2 restores legacy hooks only when it can verify the applicable loader build and original bytes. If it reports an unfamiliar loader or modified hook, keep the files and review the reported state before retrying.

Micromamba 2.10.0 can report a shortcut unlink warning on Ubuntu when the Spyder package post-link has moved its own descriptor to `Menu/spyder-menu.json.bak`. GNOME and XDG Desktop integration is installed separately using the existing Scientific Python launchers. Use Diagnostics and the native exit status to assess an Update. [Micromamba unlink implementation](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/link.cpp)

The current installer lock requires a regular file owned by the installer user and protected from group and other writes. Niobium's older lock exposed a permissions warning during RC6 testing. The desktop test used a private mode-0600 lock while keeping the existing installation and lock intact. Review the existing lock's ownership, permissions and active users if Validation stops before inventory. Visual G checks still require an operator's decision. [RC6 native verification](testing.md#094-rc6-verification)

## Configuration and package management

- There is one active configuration per user per platform. Missing defaults and recognized historical defaults are offered for separate approval. Deliberately omitted defaults can be offered again.
- Removing a request from JSON and uninstalling a package are separate actions. Dependency conflicts and changes are reported by the selected native package manager. Inspect the complete plan before approval.
- Check channel compatibility and credentials for any custom channel. Foundation constraints target the supported Python, Spyder, OpenCV and FFmpeg configuration.
- Native package operations can fail after modifying the environment, for example on cancellation, cache errors, an unavailable archive or full storage. Read the console result and [recovery guidance](package-recovery.md).
- Installer and bootstrap hashes verify consistency with a trusted source. Obtain the installer from a trusted source.

## CUDA

An NVIDIA driver can support native execution using minor-version compatibility while rejecting newer PTX. CUDA 13.4 native execution passed earlier on a driver that rejected PTX 9.4. Use **V** to check NVCC and PTX JIT individually. Windows CUDA development checks are **BLOCKED** without a compatible installed x64 MSVC toolset and Windows SDK. PyTorch GPU runtime and the remaining scientific checks still run. The tested host and outstanding acceptance cases are documented with the results. [RC5 evidence](testing.md#094-rc5-verification) · [NVIDIA minor-version compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html)

## Diagnostics and reporting

Use **D — Diagnostics** and include the platform, installer version, action, package-manager result and exact failure message. Review logs before sharing and remove private paths, credentials, channel secrets and project data. Retain the selected prefix and earlier recovery evidence if ownership or completeness is uncertain. [Diagnostics and recovery](package-recovery.md)

DirectShow device names and V4L2 capture nodes vary by device and backend. Keep the hardware result separate from the installer result. [Camera testing](camera-testing.md)

Graphical validation uses a logged-in desktop. The PySide6 case needs that optional binding and the Plotly, PDF and HTML display cases need Chromium, Chrome or Edge. Record unavailable cases as skipped. On Linux, browser display and interaction are verified by the user after the private browser process exits. OpenCV's Qt6 build can emit thread-storage warnings at process shutdown after a working window has closed. If an external handle keeps a private workspace locked beyond the Windows retries, **G** retains its report and records the remaining directory for review. Review local paths and errors before sharing any report. [Graphical validation](testing.md#094-rc3-verification)

**V** skips automated Spyder desktop checks without a suitable display and reports **MANUAL VERIFICATION REQUIRED** if the remaining checks pass. An individual large file, storage contention and the system's normal security scanning can affect the time between payload updates. Regenerated files without a usable installed digest appear in the unverified count. [RC4 evidence](testing.md#094-rc4-verification)
