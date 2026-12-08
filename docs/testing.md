# Testing and acceptance

## 0.9.6 verification

**Release status: PENDING ACCEPTANCE.** 0.9.6 adds prefix-local Python isolation and an explicit `structlog` request. The existing `h5py` request is retained. Use the [owner acceptance procedure](python-isolation.md) to verify actual module paths, HDF5 format behavior and structured logging.

- Niobium, Ubuntu 26.04 x86-64: the fresh default installation linked 585 packages. The existing-configuration fixture preserved declined defaults. Its approved Update added only `h5py` and `structlog` when both were missing. Repeated finalization preserved the isolation files. The deep payload audit checked 85,311 installed hashes and found no differences.
- Niobium runtime: contaminated-environment tests passed for activation, Micromamba run, direct Python with the documented invocation, Spyder's generated launcher and managed IPython, and Jupyter's default Python kernel before and after restart. Managed NumPy 2.5.5 and h5py 3.16.0 passed both HDF5 format cases with HDF5 2.2.0. Structured JSON logging, Qt6 HighGUI, QtAgg, video, PDF and templating, and native CUDA and PTX JIT execution on the RTX 5060 Ti passed. Plotly passed through QtWebEngine. The separate browser workflow remains a manual check.
- A follow-up Niobium shortcut test reproduced the IPython error with a simulated login shell returning `CONDA_SHLVL=0`. The updated launcher passed the same real desktop test, including managed NumPy provenance, IPython start and restart, editor execution, Debugger, Help and normal exit. The earlier shortcut smoke checked the window and frontend, while this test also checks the attached console.
- Python discovery ran 193 tests with 190 passes and three Windows-only skips. All ten applicable portable PowerShell suites passed. Direct Windows, Windows PowerShell 5.1, real NTFS, Ubuntu 24.04 runtime and reboot verification are pending.
- The complete Windows x64 CPU-default solve selected HDF5 1.14.6 with OpenCV 5.1.0 Qt6. A focused HDF5 2.2.0 solve with h5py, netCDF4 and GPL FFmpeg passed. Adding OpenCV Qt6 blocked that solve. Native Windows and current cross-platform HDF5 exchange remain pending. [HDF5 format policy](python-isolation.md#package-and-file-format-policy)

### Owner acceptance on Niobium (0.9.6)

On 2026-12-08, the owner reported **PASS** for the required local acceptance tests on Niobium after the Spyder launcher correction. The verified Linux ZIP SHA-256 is `c5b6ba873624253ffbd25c396bc32cb77d00a839f4a6b2ef99118616a318bd9d`. Native acceptance on Ubuntu 24.04 and Windows 11 remains pending.

## 0.9.5 verification

0.9.5 finalizes the user-accepted 0.9.4 RC9 implementation at `3fdc5c2bd1c88da2a0f3e3c0a29cb38bd4dc09af`. The 0.9.4 series remains development history.

**Release status: PENDING ACCEPTANCE.** The version transition, regressions, integrity audits and reproducible builds passed. Confirmed publication blockers: none known. The remaining items are targeted practical acceptance and the maintainer's final publication approval. [Release policy and required checks](release-checklist.md#release-acceptance-policy)

### User acceptance on Niobium

On 2026-12-04 the user tested RC9 on Ubuntu 26.04.1 LTS with GNOME, Wayland and an NVIDIA RTX 5060 Ti. Menu **1 — Install/update**, menu **2 — Remove Spyder settings**, **U — USB Camera Test**, **V — Validation**, **G — Graphical validation** and graphical workspace cleanup all passed.

| Check | Automatic | Visual |
|---|---|---|
| Matplotlib QtAgg | PASS | PASS |
| OpenCV HighGUI | PASS | PASS |
| OpenCV Video | PASS | PASS |
| PyQt5 | PASS | PASS |
| PySide6 | PASS | PASS |
| QtWebEngine | PASS | PASS |
| Plotly | NOT TESTED | PASS |
| Spyder editor and IPython | NOT TESTED | PASS |
| Spyder Help | NOT TESTED | PASS |
| Spyder Debugger | NOT TESTED | PASS |
| ReportLab and pypdf | NOT TESTED | PASS |
| Jinja2 | NOT TESTED | PASS |

The user's G report passed all 12 visual checks with successful workspace cleanup. Automatic status describes G's own checks. The seven automated Spyder desktop checks are separate V evidence. The RC8 browser failure was resolved on the accepted desktop. [RC9 development evidence](#094-rc9-verification)

### Version transition and release checks

- An isolated Ubuntu test used the RC9 source to create an owned prefix with a real Micromamba 2.10.0 transaction, a local test channel, a custom constraint, an omitted default and an independently installed package. The 0.9.5 normal Update applied no package changes and refreshed installed support once. A repeat Update skipped finalization. The package records, ownership, neighboring environment and saved requests matched before and after the transition. Quick Check was simulated in this fixture. The previous native runtime and desktop results are recorded below.
- The Windows transition fixture exercised a completed RC9 installation state. The portable PowerShell run verified one ordinary Update and one support refresh with unchanged package identities and prefix ownership. It also parsed the Windows scripts and passed all ten applicable fixture scripts. Windows PowerShell 5.1 and native NTFS and desktop behavior remain separate checks.
- Python discovery ran 188 tests with 184 passes and four skips. The skips cover Windows Job Object cancellation, NTFS sharing, the opt-in Windows browser desktop test and the opt-in Linux Qt/Fontconfig test. The source and platform integrity audits passed. The stable ZIPs can be built from the committed source using the [release checklist](release-checklist.md#build-and-verify-local-zips).

### Applicability of earlier evidence

The 0.9.5 preparation commit `2058213160fcf3aead1e9f5fccfe06e2ef7408a0` changed the installer version fields, documentation, release tools and test expectations. The accepted RC9 runtime sources, package policy and validation paths carried forward. The policy correction changes documentation and the source manifest. Direct 0.9.5 evidence covers the isolated version transition, regression suites and archives. Platform acceptance below retains the original test version and scope.

| Earlier evidence | Applicability and verification still needed |
|---|---|
| Niobium, Ubuntu 26.04.1, RC9, 2026-12-04 | Inherit the accepted user runs above for the same desktop, installed profile and RC9 runtime. The RC9 development run also verified Snap-Chromium and Snap-Firefox, PyTorch 2.15.0 with CUDA 12.9, NVCC and PTX JIT, 641 records with zero differences and seven automated Spyder desktop groups. The package-list editor used in development was a fixture or private copy. Check the real C editor and an in-place transition smoke together. |
| Iridium, Ubuntu, RC5 and RC6 | RC5's inventory and payload evidence stays valid for that prefix. V and G failed at runtime launch. RC6 corrected the Micromamba wrapper and verified it on Niobium. Iridium still needs V and selected G content and closure checks on its own desktop. |
| Ubuntu 24.04 LTS, v0.9.2 and earlier, x86-64 | Earlier native fresh installs with and without CUDA, launchers, removal and camera evidence apply to their tested workflows. RC7 changed JSON-to-text initialization and lock handling, RC8 reduced solver duplication and revised native Update requests, and RC9 changed Linux browser handling and the Spyder activation hook. One current 24.04 fresh install and desktop V/G run covers the distinct first-run and desktop gap. The Niobium acceptance and isolated native transition cover the normal Linux Update path. |
| Windows 11, RC3 | The native default install linked all 45 direct requests in an isolated Science layout. The user's 12 visual G checks and the separate Edge window isolation and cleanup evidence remain valid for RC3. Windows preparation and the regular native create path carried forward. First-run list creation is covered by the 0.9.5 configuration fixtures. RC9 retains the Windows Chromium and Job Object path and changes shared report stages, prompts, cleanup and the private Spyder G start. Retest the shared changes with one native Windows G run. |
| HP Pro Mini and HP Z, Windows 11, RC5, 2026-12-03 | Inherit CPU and CUDA V results, the seven automated Spyder checks on both systems, the Pro Mini's ordinary Spyder and no-change Update result, and HP Z's CUDA compiler, NVCC and PTX JIT evidence. The CUDA compiler probe and Conda fallback implementation are unchanged. RC7 changed package-list migration, path preflight and effective request coverage. RC8 changed bare MatchSpecs for targeted Update and the CUDA preview handling. Refresh current native Update and V on each profile. The RC9 shared Spyder changes preserve the existing Windows V no-spare-kernel behavior. |

### Outstanding native acceptance

The [five-system matrix](release-checklist.md#native-acceptance-checklist) records the current Windows CPU and CUDA checks, Iridium, Ubuntu 24.04 and the two real C workflows. These checks are outstanding for the selected 0.9.5 artifacts. The [current native checklist](release-checklist.md#required-096-checks) tracks the later verification of those workflows. Keep [extended qualification](release-checklist.md#optional-extended-qualification), such as exceptional paths and permissions, recovery and destructive operations, in its own scope. The previous [Windows RC3 visual checks](#094-rc3-verification) and [physical Windows RC5 evidence](#physical-windows-rc5-acceptance-on-2026-12-03) retain their original labels.

## 0.9.4 RC9 verification

RC9 starts from `3fcd797e568c05d8d86eea6bf3181c422eeaf70f`. On Ubuntu 26.04.1 LTS with an RTX 5060 Ti, the user completed the RC8 normal Update and its native transaction in 352.2 s. The resulting environment had Python 3.14.10, Spyder 6.1.9, OpenCV 5.1.0 Qt6, FFmpeg 9.1.0 GPL, PyTorch 2.15.0 CUDA 12.9, Triton 3.9.0 and SHAP 0.54.1. V passed in 30.4 s, the seven automated Spyder desktop checks passed, and the USB camera test passed. The Plotly, ReportLab/pypdf and Jinja2 windows failed to load their local files in G. The package versions record the tested environment.

### Native browser content

On the real Niobium desktop, the Snap-Chromium mount namespace could not read a marker in the host's `/tmp`. A Chromium window with a working private profile rendered `ERR_FILE_NOT_FOUND` for the original-style file URI. A successful process start therefore did not establish that the document opened. Unrelated desktop-service denial messages could also appear with a working native browser process. The RC9 browser workers keep the desktop environment and use private profiles. The Snap case creates its documents and profile under the snap's shared user directory and removes them after the browser is closed.

- **Plotly** opened as a rendered 3D surface in the existing Snap-Chromium. A drag on the surface triggered a camera update.
- **ReportLab and pypdf** opened in the native PDF viewer in Chromium. The rendered four-page report showed the chart, measurements and page navigation.
- **Jinja2** rendered the title, localized text and Plotly chart. The existing Snap-Firefox, the machine's default browser, also rendered all three documents in separate private profiles on Wayland.

The render tests use synthetic documents and inspect browser content. They do not record user visual approvals. The G report saves generation, browser lifecycle and visual approval as separate observations.

### Interactive Spyder review

G now reports whether it is waiting for window closure or user input. The private Spyder G worker uses the same uncached kernel start path as the Windows automated Spyder test. The native Spyder editor window opened on Niobium and the first confirmation appeared about two seconds after a normal close. The terminal stayed quiet through a 31-second wait. The editor/IPython, Help and Debugger questions appeared individually. A separate interrupted run exercised Ctrl+C at the first confirmation. The reports retained their unconfirmed visual fields and recorded successful workspace cleanup.

### Transaction message and validation

The reported combined phase/executable message appears in the pre-RC2 installed manager's ownership check. Micromamba activates the target prefix before sourcing the Spyder post-link script, which could invoke that installed helper while the prefix is in transition. The logged RC8 native stream does not retain the old receipt value at the moment of the message, so the rejected field is unconfirmed. RC9 skips Spyder user-profile preparation while the native package-script variables identify the selected prefix. It migrates the recognized old activation hook and keeps ownership verification for normal activation. A real Micromamba transaction with a synthetic post-link package verified the refreshed hook and the absence of profile preparation. Spyder's independent `Menu/spyder-menu.json` rename still explains the upstream shortcut unlink warning. [Micromamba package-script environment](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/link.cpp#L602-L635)

The native V development run used the same Science environment and passed in 26.4 s. It checked 641 package records, 105,148 SHA-256 digests, 26,101 unverified entries and zero differences. Spyder passed all seven automated checks. The separate synchronized PyTorch CUDA calculation and transfers passed. NVCC compiled and ran the `sm_120` kernel, and the separate `compute_120` PTX-only kernel passed JIT and execution. Both kernels verified 16 GPU values.

Menu C displayed the existing ordinary requests, including Numba, from a private copy. The original configuration and package list matched after the test. The regression suite ran 188 tests, with 183 passed and five skips for unavailable platform tools, native Windows or opt-in coverage. Windows keeps its Chromium window and Job Object lifecycle. The later [Niobium user acceptance](#user-acceptance-on-niobium) and the [outstanding native checks](#outstanding-native-acceptance) are recorded separately.

## 0.9.4 RC8 verification

RC8 starts from `db57cde5880ceb05b1603e04bcaa938c52db6df0`. The user rejected RC7 on Niobium after its legacy lock migration passed. A captured Micromamba 2.10.0 targeted `update` ran with `--no-allow-uninstall --no-prune-deps --dry-run --json`, 52 MatchSpecs including CUDA constraints, and the conda-forge channel. It returned exit 0 and `success: true`, with 33 LINK and 32 UNLINK actions. The selected Science prefix contained 639 package records, including Numba 0.68.1 and llvmlite 0.50.0. Both the effective package requests and the native command contained the bare `numba` request. The plan listed Numba and llvmlite under UNLINK without replacement LINK records. RC7 correctly recognized a missing direct request. The package transaction stopped before native approval.

Micromamba 2.10.0 gives bare targeted Update names an Update job. An explicit MatchSpec gives those targets an Install job as well. RC8 uses the nonnegative build number already inherent in a valid Conda build to express a required name. Existing version constraints, build choices and channel qualifiers go to the native manager as supplied. The CUDA preview reads only `cuda-version` and `cuda-arch` to validate the hardware and choose any series-specific toolchain requests. [Micromamba targeted Update](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/api/update.cpp#L101-L128) · [Native solver jobs](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/solver/libsolv/helpers.cpp#L1553-L1587)

A read-only native replay with the RC8 constraints selected CUDA 12.9. Its plan had 26 LINK and 24 UNLINK actions. Every UNLINK had a corresponding LINK. Numba and llvmlite remained installed. The actual RC8 menu reached Micromamba's native prompt with the live Niobium prefix mounted read-only. The test declined the plan. Package records, history, ownership, the migrated 0600 lock and user configuration matched before and after the tests. The observed versions are evidence for this solve and remain independent of installer requirements.

### Niobium Update performance

Both candidates ran from the regular Install/update menu with the actual Niobium Linux prefix, driver, GPU and Micromamba 2.10.0. The warmed runs were sequential. The no-change comparison used temporary copy-on-write views of the same installed files. Test-only pins held the installed builds steady in each view, and each view started with its own current installer support and a passing Quick Check. The interactive normal runs used the original user requests with the prefix mounted read-only. Times start at the last setup answer, and the invocation counts cover the full menu action with `strace`.

| Scenario | Endpoint | Elapsed | CUDA previews | Native interactive updates | All Micromamba invocations |
|---|---|---:|---:|---:|---:|
| RC7 normal | Missing Numba reported | 5.28 s | 1 | 0 | 12 |
| RC8 normal | Native approval prompt | 9.81 s | 1 | 1 | 7 |
| RC7 no changes | Success after finalization and Quick Check | 19.22 s | 1 | 1 | 17 |
| RC8 no changes | Success with current finalization and Quick Check retained | 16.04 s | 1 | 1 | 6 |

The native Update command alone took 4.9 s with RC7 and 5.0 s with RC8 in the no-change runs. RC8 saved 3.18 s across the full measured phase. The normal rows end at different points. RC7 stopped before starting the interactive solve. RC8 retains the separate CUDA solve for hardware selection, and ordinary CPU and No PyTorch updates omit that preview. The current Quick Check is renewed after changes to the package inventory, configuration or installed support.

### Regression and acceptance scope

- The Python suite ran 186 tests, with 182 passes and four platform or opt-in skips. The native Micromamba regressions cover update, cancellation, legacy locking and a direct package change requiring a new Quick Check even when the subsequent Update applies no package changes.
- Portable PowerShell 7.6.6 covered Windows package-list migration, preflight, configuration, native streaming and approval, launcher repair and removal fixtures. Windows 11 / Windows PowerShell 5.1 and user-confirmed visual acceptance remain open for RC8.

## 0.9.4 RC7 verification

RC7 starts from `eb8213f56c065fb9bdd922268fb6e0b161aaab9c`. With RC6, the user's ordinary **1 — Install/update** on Niobium identified the correct existing micromamba 2.10.0 root and then stopped at installer locking. The selected Science environment was ready and the package transaction never started. The existing lock was empty, user-owned, single-linked and unlocked, with mode 0664. Creation mode 0600 did not affect this existing inode. RC7 validates the path, file and attributable installer metadata, then uses the existing kernel lock and descriptor to normalize the old inode. A private ancestor directory protects the observed 0775 XDG root. The user's later RC7 run confirmed the migration on Niobium.

### Metadata compatibility review

| Artifact | Verified behavior and boundary |
|---|---|
| Ubuntu installer lock | The earlier lock implementation reused an empty POSIX file. RC7 recognizes the observed 0664 pattern on a verified installation. It preserves current safe locks and rejects active locks, foreign ownership, unknown content, links, unsafe directories and changed identities. |
| Installer state and ownership | Key/value Ubuntu state supports legacy fields and optional later fields. Ownership still requires matching root, prefix, receipt and identity. Older completed-state fingerprints and the independently verified V3 migration remain supported. A receipt for an adopted environment confers no root deletion rights. |
| Launcher receipt and context | Launcher guards check their scoped targets and identity. A group-writable historical launch-context diagnostic is not an ownership receipt and does not by itself block Update. Managed launcher path and redirection guards remain relevant. |
| Package configuration | The existing schema and supported legacy readers retain channels and managed constraints. The first Update or menu C publishes ordinary requests to `packages.txt`; repeated initialization uses that file. Root-local recovery copies and legacy evidence remain readable. |
| Transaction and recovery metadata | Older approvals, package history, recovery evidence and finalization state remain usable in their original roles. Obsolete work is retired only by the existing verified cleanup. Windows keeps its Home/Safe, state, marker, kernel lock and NTFS removal rules. |
| Preflight and privacy | Independent path, metadata and lock problems are collected where safe. Local reports identify paths and remediation. Shareable Diagnostics omits local blocker details. Whole-root checks stay scoped to deletion. |

### Development verification

- The isolated native Update fixture starts with a populated Science prefix, independent sibling environment and an unlocked 0664 lock. It exercises the normal Update entry and a real Micromamba transaction with a local synthetic channel. A repeat Update passed without package changes. Package records and payload samples matched, and package history matched at the boundary before Micromamba ran. Separate cases cover unsafe types, foreign ownership, multiple links, active locks, unknown provenance, a replaced entry and a failed descriptor permission change.
- Package tests cover ordinary custom constraints, prior omissions, comments and blank lines, managed requests and the explicit restore action. Validation checks effective requests and separately reports omitted defaults. Migrations to the new editable list do not issue native removal requests.
- Compatibility fixtures cover stable post releases, new Qt6 and GPL builds, an older valid FFmpeg 9 build, and multiple compatible Linux CUDA 12.9 GCC/sysroot combinations. A Qt5 build and an incompatible compiler are still rejected. The native solver remains responsible for complete MatchSpec and dependency compatibility. [NVIDIA CUDA 12.9 compiler policy](https://docs.nvidia.com/cuda/archive/12.9.0/cuda-installation-guide-linux/index.html#host-compiler-support-policy)
- The portable Python suite ran 184 tests, with 180 passing and four native-only or opt-in tests skipped. The source audit verifies consistent README, testing, changelog, archive and handoff references. An interactive Ubuntu C run opened the displayed path in a fixture editor and restored only the ordinary list. Portable PowerShell 7.6.6 tests passed for the Windows C menu, separate preflight blockers, all 73 configuration cases, launcher repair and the existing CPU/CUDA transaction logic. The NTFS whole-root deletion case requires a Windows test volume.
- The user's normal Niobium Update verified migration and exposed an upstream solver behavior with a bare package request. See the [RC8 verification](#094-rc8-verification) for the follow-up. RC5 Windows and RC6 Ubuntu evidence remain historical.

## 0.9.4 RC6 verification

RC6 starts from `2083b9713e999144bf7fcfffc1032cdfd2f4c3e9` and fixes Linux Validation startup. Iridium's RC5 **V** checked 597 of 597 packages and 98,354 SHA-256 digests in 10.3 seconds, with 25,479 unverified entries and zero differences. The runtime and desktop launch then hit Bash's `exec: --: invalid option`. Runtime failed, the desktop failure was reported as a skip, and the overall run failed after about 14.5 seconds. **G** returned to the menu with the same wrapper error.

On native Ubuntu 26.04.1, Micromamba 2.10.0 debug output showed that the unsupported `--no-capture-output` token and everything after it became the executable argument list. The generated Bash wrapper attempted `exec --no-capture-output ...` and exited with code 2 before Python ran. Micromamba's supported `run` syntax inherits stdin, stdout and stderr by default. Both Linux validation routes now use that syntax and the selected prefix's isolated, unbuffered Python. The earlier WSL checks exercised the graphical supervisor and distribution entry points without running this native V/G command boundary. The new Linux tests run real Micromamba and verify activated paths, early output, input forwarding, wrapper failure, headless skip, report freshness and SIGINT cleanup. [Micromamba 2.10.0 argument handling](https://github.com/mamba-org/mamba/blob/2.10.0/micromamba/src/run.cpp) · [Native stream handling](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/run.cpp)

### Linux development evidence

- **PASS — Native Ubuntu 26.04.1 desktop Validation.** Niobium's existing Science prefix was mounted read-only. The test used an isolated home, report directory and installer lock. The 639-package inventory verified 104,089 SHA-256 digests, with 25,731 unverified entries and zero differences. Payload verification took 24.2 seconds. The selected Python 3.14 GIL, FFmpeg and FFprobe, OpenCV Qt6, scientific runtime and kernel restart passed. PyTorch 2.13.0 with CUDA 12.9 passed synchronized GPU execution on the RTX 5060 Ti. The NVCC native kernel verified 16 values. Spyder 6.1.8 passed all seven desktop checks, including IPython, Debugger, QtWebEngine Help and graceful close. Cleanup and the report passed. Total 43.3 seconds. Hashes of the original package records and history matched before and after the run.
- **PASS — Native Ubuntu graphical launch and cancellation.** Both menu routes returned to the main menu. The **V** menu run passed in 27.0 seconds on warmed files, with 7.6 seconds in payload verification. The **G** prompt accepted Enter and opened the synthetic Matplotlib QtAgg window in the active Wayland session. Interrupting the validation supervisor closed the worker and saved an **INTERRUPTED** report with cleanup **PASS**. No visual result was approved.
- **PASS — Native launcher regressions.** Run `python3 -B -m unittest discover -s tests -p test_linux_validation.py -v` with Micromamba 2.10.0 on PATH. The cases cover genuine wrapper exit 2, the installed prefix's activation scripts, unbuffered output, input, Ctrl+C and current-run reports.
- **PASS — Portable regression suite.** 167 of 172 tests passed. Five tests were skipped for unavailable PowerShell, opt-in native Qt/Fontconfig, Windows Job Objects, NTFS and native Windows Chromium.
- **MANUAL VERIFICATION REQUIRED — Visual G approval and release acceptance.** Record the user-confirmed checks on their regular desktop, including Iridium, alongside the remaining native Ubuntu 24.04 cases. The native Niobium test used a private Fontconfig cache. PTX JIT was outside the Linux development run.

### Physical Windows RC5 acceptance on 2026-12-03

| Check | HP Z | HP Pro Mini |
|---|---:|---:|
| PyTorch profile | CUDA | CPU |
| Packages | 537 | 505 |
| SHA-256 digests / unverified / differences | 92,421 / 22,907 / 0 | 91,483 / 23,113 / 0 |
| Scientific runtime and PyTorch | PASS | PASS |
| Automatic MSVC initialization, NVCC and PTX JIT | PASS | Not applicable |
| Spyder desktop groups | 7/7 PASS | 7/7 PASS |
| Workspace cleanup, diagnostic report and overall V | PASS | PASS |
| Total time | 114 s | 500 s |

Earlier scans had warmed the HP Z filesystem cache. On the HP Pro Mini, ordinary Spyder, OpenCV 5.1.0 and NumPy in IPython, rendered Help and Diagnostics passed. The installer safely blocked Update while a Science process was active. A no-change Update took 22.1 seconds and skipped package reinstallation and finalization. RC3 previously passed all 12 Windows **G** visual checks. RC6 changes the Linux launcher and POSIX probe handling. The Windows launcher and package policy use their RC5 paths. A fresh Windows native run remains **NOT TESTED** for RC6.

## 0.9.4 RC5 verification

RC5 starts from `25426d2ffee60b0f6b8fbfeee262561886a44ef0`. It addresses Windows CUDA host compiler detection, initialization and reporting in **V — Validation**. The RC4 package solver, package selections, native approval, payload checks and graphical regression paths also apply to RC5.

### RC4 native report and root cause

The user installed the CUDA profile into the working Windows 11 Science environment using Micromamba 2.10.0 and the hardware-verified Conda 26.10.0 fallback. The resolved binary packages included GIL-enabled Python 3.14.10, PyTorch 2.13.0 with CUDA 12.8, NVCC 12.8.93, Spyder 6.1.8 and OpenCV 5.1.0 Qt6. The RTX A2000 Laptop GPU has 8 GB of VRAM and compute capability 8.6. The NVIDIA driver advertised CUDA 13.1.

The user's RC4 **V** run took 8 min 49 s. It checked 537 of 537 packages, verified 92,421 SHA-256 digests, recorded 22,907 unverified items and found zero payload differences. The scientific imports, PyTorch CUDA runtime, OpenCV, FFmpeg, PDF and HTML, seven Spyder desktop groups, workspace cleanup and report generation passed. The compiler probe failed with `nvcc fatal : Cannot find compiler 'cl.exe' in PATH`. The shareable report recorded only the generic exception type. The Science NVCC was present and the installed VS 2022 Enterprise compiler was outside normal PowerShell's PATH. After the user initialized Developer PowerShell for an x64 host and target, both the `sm_86` and `compute_86` probes passed against the same installed packages.

### RC5 native and fixture scope

The Windows runs use the existing Science prefix, temporary files and synthetic CUDA kernels. Native tests cover VS 2022 Enterprise with MSVC 14.44.35207, Windows SDK 10.0.26100.0 and NVCC 12.8.93. A separate Developer PowerShell test reused the initialized x64 environment. PyTorch CPU–GPU transfers, synchronized matrix calculation, native `sm_86` execution and `compute_86` PTX JIT passed. Each standalone kernel checked 16 GPU values.

The first normal PowerShell 5.1 **V** run found all compiler components automatically. The PyTorch GPU runtime, native SASS, PTX JIT, all other scientific runtime checks and the payload audit passed. It processed 537 packages, verified 92,421 SHA-256 digests and recorded 22,907 unverified items and zero differences. The Spyder startup, console, editor, Debugger, Help and kernel restart passed. Spyder timed out during graceful close, so the overall report showed **FAIL** after 12 min 50 s. Workspace cleanup and diagnostic report generation passed. `where.exe cl` found no compiler before or after the run. The process, user and system PATH and the package history digest matched before and after the test.

An isolated native traceback located the close timeout in Spyder's `close_cached_kernel` call, where the main thread waited in Jupyter's local kernel provisioner. RC5 uses Spyder's `cache=False` start path inside the Windows desktop test child. It still starts and restarts the live kernel and asks Spyder to close its window. A standalone rerun passed all seven groups, including graceful close, and cleaned up the private workspace.

The final RC5 **V** run passed in ordinary Windows PowerShell 5.1 with the same package and payload counts. The run took 1 min 43 s after the earlier scans had warmed the filesystem cache. PyTorch GPU runtime, x64 compiler initialization, native CUDA compile and execution, separate PTX compile and JIT, all seven Spyder desktop groups, workspace cleanup and the diagnostic report passed. Compiler visibility, process/user/system PATH and package history were verified again on exit.

A separate run hid Visual Studio discovery only in the test process and used the same real PyTorch CUDA runtime. The runtime and subsequent scientific checks passed. Both compiler checks and the overall runtime report showed **BLOCKED**, with `visual_studio_missing` recorded as the reason. No tools were removed to run the test.

- Windows PowerShell 5.1 passed all ten installer fixture suites. The symbolic-link fixture was skipped because the account lacked link creation privilege. The native NTFS junction checks passed.
- All nine focused CUDA regressions passed with the Science interpreter on Windows. The fixtures cover editions and standalone Build Tools, missing and invalid components, SDK checks, selecting an older compiler after NVCC rejects a newer one, prefix-only NVCC, redaction, PTX error 222, incorrect results and descendant cleanup after timeout. Quick Check, CPU and No PyTorch avoid compiler discovery.
- Ubuntu under WSL used Ubuntu 22.04, Python 3.12 and hash-verified Micromamba 2.10.0. The suite ran 167 tests with 162 passes and five platform or desktop skips, including a pass of the distribution tests. Initial harness attempts stopped at the download command and at timestamp changes when reading the Windows checkout with tar. The rerun copied individual files, passed the source audit and completed the tests. The suite passed again with the final Windows Spyder test change.

On Windows, start `powershell.exe -NoProfile`, run `where.exe cl`, open `windows/00-menu.ps1 -Mode Home` from the extracted bundle, and select **V**. After exiting, repeat the compiler visibility check and review the toolchain stages in the redacted report. For development, run `tests/verify_windows_powershell51.ps1` from Windows PowerShell 5.1 and `python -IB tests/test_cuda_windows.py -v` with the Science interpreter. Under Linux, run `python3 -B -m unittest discover -s tests -v` with Micromamba on PATH.

### Continue acceptance

- Confirm the candidate on the intended Windows session. Test a real standalone Build Tools installation, multiple installed compiler versions and an installation without the optional MSVC or SDK when available. Run remaining Windows layout, shortcut, UAC, NTFS and visual cases from the [release checklist](release-checklist.md#native-acceptance-checklist).
- Run native Ubuntu 24.04 and 26.04 installation, normal and no-change Update, owner receipt and shortcut checks, GNOME/XDG, **V**, **G** and Remove. Check the existing CUDA/GCC/sysroot and relevant Fontconfig cases in the desktop session.
- Continue from `main` on Niobium using the [development and archive commands](release-checklist.md#continue-development). Record the tested commit and sanitized results here.

## 0.9.4 RC4 verification

RC4 starts from `6fdb4fc832d058042082f579d2725713b26c3968`. The user reported that the RC3 Windows **G** round passed all 12 visual checks with successful workspace cleanup. Spyder's three visual results were **PASS** and their automatic state remained **NOT TESTED**. The RC4 trigger was a native Windows **V** run with over 10 minutes of silence. The PowerShell CPU counter continued to rise. The full duration was unknown. The user also observed silent CUDA solver phases before and after the isolated Conda tool was installed.

### Windows validation performance

All comparisons used one disposable Windows 11 Science prefix with the 45 default requests, 495 installed records, Windows PowerShell 5.1 and normal system security settings. The bounded benchmark used 11 package manifests including Python, OpenCV, numerical packages, reports and Spyder. The file cache was never forcibly flushed. Cached and initial runs differed sharply, so full single-reader and four-reader times are observations, with concurrent system activity uncontrolled.

| Scope | Time | CPU | Hashes / unverified / differences |
|---|---:|---:|---:|
| RC3 PowerShell sample, warm | 8.325 s | 8.031 s | 7,509 / 3,963 / 1 |
| RC4 native single-reader sample, same rules and warm dataset | 5.332 s | 5.219 s | 7,509 / 3,963 / 1 |
| Final native rules, one reader, warm sample | 4.323 s | 4.172 s | 7,509 / 3,963 / 0 |
| Final native rules, four readers, warm sample | 2.222 s | 6.719 s | 7,509 / 3,963 / 0 |
| RC4 interim single-reader **V** payload, full | 613.686 s | — | 78,333 / 20,284 / 2 |
| RC4 final four-reader **V** payload, full | 328.783 s | — | 78,332 / 20,285 / 0 |

The sample covered 396,084,458 bytes. The instrumented RC3 sample attributed 0.602 s to relative path handling, 5.185 s to file and ancestor checks, and 1.684 s to opening, reading and hashing files. Instrumentation added overhead. An initial RC4 sample run took 134.254 s wall time and 7.922 s CPU. A separate earlier full single-reader run took 1,263.774 s wall time and 67.609 s CPU. These results show that filesystem wait can dominate. The measurements do not separate storage latency from filter drivers or background activity. Payload scanning has no overall timeout. The full RC3 payload scan was not completed for a paired comparison.

The selected implementation keeps the Windows integrity authority in the installer host. It reads a manifest once, prepares small batches and uses at most four .NET readers. Each read checks the leaf and its directory chain for reparse points. It hashes actual file bytes and uses the installed checksum when available. Scope excludes generated and unverifiable entries explicitly. The known Spyder hook moves `gui-64.exe` onto `spyder.exe`. The launcher now passes only if its bytes match the expected installed checksum or the registered source launcher digest with the qualified hook. The hook remains independently checked. The GTK `loaders.cache` is regenerated for its prefix. Its regular-file presence is checked and the result counts as unverified. These explain the interim discrepancies.

The final native **V** run took 401.283 s overall. Inventory took 0.348 s, metadata 15.775 s, payload 328.783 s, runtime 21.599 s and Spyder 32.987 s. It read 4,928,198,289 payload bytes at about 15.0 MB/s, with zero differences. Spyder passed the seven startup, IPython, F5, Debugger, Help, kernel restart and shutdown groups. A first desktop run timed out during the debug workflow, a standalone rerun passed, and the final menu run passed. A separate Ctrl+C run returned to the menu in 24.399 s and saved the interrupted payload phase, 157 of 495 completed packages, 18,363 hashes, 3,141 unverified entries and zero differences.

### CUDA solver and hardware

The native Windows CUDA case used an RTX A2000 with compute capability 8.6 and driver 591.86 exposing CUDA 13.1. Conda 26.10.0 and the NVIDIA virtual package plugin verified both values. The user-supplied failure was an unsatisfiable solve before a Science package transaction. It combined CUDA 12.9 runtime records, a retry restricted to CUDA 13.x, and PyTorch builds with other dependency constraints. Conda history also retained a complete 497-entry legacy locked replay. Its records made 451 entries outside the current request list look qualified. No extra explicit requests remained in this case after excluding the recognized installer-only replays. The solver preserves the configuration, normal Conda pins and other explicit history requests.

| Windows binary-only solve | Outcome |
|---|---|
| Fresh PyTorch 2.15 / CUDA 12.9 | Unsatisfiable. The conda-forge catalog had Python 3.14 CUDA 12.9 builds for Linux and CUDA 13.4 builds for Windows. |
| PyTorch 2.13 / CUDA 13.0 fresh and ordinary existing-prefix CUDA tries | Unsatisfiable under the observed constraints. The existing-prefix `--update-deps` attempts also failed. |
| Existing-prefix `--update-all`, driver-native bound | PASS in 65.7 s. PyTorch 2.13 CUDA 12.8 with NVCC 12.8.93. 76 links and 36 unlinks. Version downgrades were CUDA 12.9 → 12.8, the two cudart records 12.9.79 → 12.8.90, setuptools 84.2.1 → 81.0.0, and pyqt5-sip 12.19.0 → 12.17.0. |
| Existing-prefix `--update-all`, minor-compatible upper bound | PASS in 30.6 s. PyTorch 2.15 CUDA 13.4 with NVCC 13.4.92. 83 links and 38 unlinks. Only pyqt5-sip 12.19.0 → 12.17.0 was a version downgrade. |

The existing-prefix probes used a disposable copy of the metadata. Both candidate profiles had fresh solver plans with Python 3.14 GIL, OpenCV 5.1 Qt6 and Spyder 6.1. They used conda-forge binaries. Only synthetic GPU kernels were compiled. RC4 tries the driver-native range first. An unsatisfiable Conda fallback can reconsider installed dependencies on an existing prefix. A qualifying minor-compatibility retry expands the upper bound without adding a lower bound. Science changes still require the native prompt. [PyTorch catalog](https://anaconda.org/conda-forge/pytorch/files) · [NVIDIA minor compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html)

CUDA 13.4 passed PyTorch GPU matrix multiplication, host/device transfers, synchronization and the separate native NVCC kernel. The PTX-only kernel failed with CUDA error 222 for an unsupported toolchain. This profile requires a compatible JIT-capable driver for full CUDA acceptance. CUDA 12.9 standalone synthetic SASS and PTX probes passed on this hardware. The separate CUDA 12.8 / PyTorch 2.13 Science test passed GPU math and both synthetic NVCC execution modes. This driver-native plan lowers the CUDA runtime and redistributable components together for the selected PyTorch binary. PyTorch 2.13 declares `setuptools<82`. The solver selected the older Qt SIP package alongside PyQt5. FFmpeg remained GPL 9.x.

| Desktop and scientific runtime checks | CUDA 12.8 / PyTorch 2.13 | CUDA 13.4 / PyTorch 2.15 |
|---|---|---|
| Scientific runtime | PASS including PyTorch GPU, FFmpeg video, PDF, HTML and headless kernel execution/restart | The individual scientific checks, PyTorch GPU and headless kernel passed. Full CUDA validation fails on PTX JIT. |
| Matplotlib QtAgg and OpenCV HighGUI | Both PASS | Both PASS |
| Spyder desktop | PASS all seven groups, including the editor, IPython, Help, breakpoint, step and continue | Startup PASS. The GUI's IPython kernel timed out, so the subsequent desktop groups remain unconfirmed. |

An initial GPU desktop run used an inherited package-manager path. Validation now passes the verified selected Micromamba and its root explicitly. The 12.8 rerun reached a breakpoint before the dock's step action stalled. The shared driver now issues the actual debugger commands to the IPython console whose breakpoint is being verified. The final 12.8 desktop run passed. The 13.4 profile remains unsuitable for full CUDA acceptance on the tested driver.

### Regressions and operation review

- Windows PowerShell 5.1 passed all 10 fixture suites. The initial incomplete fixture copy lacked Linux files needed for a configuration comparison. The complete-source rerun passed. Native junction tests passed and the symbolic-link fixture was skipped because the account lacked link creation privilege. Synthetic missing and malformed Python executables left a successful native payload audit and a failed runtime stage.
- Ubuntu under WSL used Ubuntu 22.04, Python 3.12.16 and hash-verified Micromamba 2.10.0. All 154 runnable tests passed and four platform or desktop cases were skipped. An early run exposed the missing existing Ubuntu V preview/log path, which was restored. WSL results cover automation. Ubuntu 24.04/26.04 desktop and GPU acceptance remain open.
- An Edge regression run found an additional window inside the separate sentinel job. The three private test workers closed normally and the original sentinel window stayed open. The regression now checks survival of that original window and allows additional windows owned by the sentinel. All seven graphical regressions and the real Spyder G worker passed on rerun.
- The responsiveness review covered install and update, Diagnostics, V, G, Recovery, Repair, Remove, Total Remove and hardware tests. RC4 adds announcements for Diagnostics, Quick Check, and CUDA inventory, resolution and Conda setup. Package transactions retain their native display. G keeps its case prompts and timeouts. Recovery uses the existing proposal and native solver flow. Total Remove keeps its inventory and deletion progress, and camera testing retains its own probe status.
- The source and extracted-candidate audits passed. All three archives passed ZIP and SHA-256 checks, and all five distribution regressions passed from the extracted candidate. Rebuilding with the same Python and zlib runtime reproduced all archives byte for byte.

### Continue acceptance

- On the intended Windows prefix, review the actual native CUDA package plan and run **V** after separately approving any update. Verify the supported execution modes for the selected driver and plan. Recheck **G** on the extracted RC4 bundle. Preserve the existing Windows profile, launcher and removal acceptance checks in the [release checklist](release-checklist.md#native-acceptance-checklist).
- On Ubuntu 24.04 and 26.04, run native fresh install, Update, owner receipt and shortcut checks, GNOME/XDG, **V**, **G** and Remove. Check relevant CUDA and Fontconfig cases in the desktop session.
- In an isolated desktop Science prefix, the shipped Spyder driver can be run with `python -IB shared/science_spyder_desktop.py --output <report>`. Run `tests/verify_windows_powershell51.ps1` on Windows and `python3 -B -m unittest discover -s tests -v` with Micromamba on PATH for development regressions. Use the existing [ZIP and continuation instructions](release-checklist.md#continue-development).

## 0.9.4 RC3 verification

RC3 starts from `6014090426a42aaace7dc2a50dff18e920d57f96` and addresses the four **G — Graphical validation** findings below. The package transaction, PowerShell hook, OneDrive integration and OpenCL migration remain covered by their existing regressions.

The user reported a successful RC2 Windows Update on 3 December 2026. The native package transaction took 333.6 seconds and met all 45 direct requests. Quick Check, finalization, the OneDrive Documents hook and Desktop shortcut, the `science-spyder` command, the launcher script and legacy OpenCL migration passed. In RC2 **G**, the user confirmed QtAgg, OpenCV HighGUI and Video, PyQt5, PySide6, QtWebEngine and Jinja2. The user later confirmed the Plotly 3D view after accidentally submitting Enter. Spyder failed at startup, Help and Debugger were untested, the PDF result was unconfirmed and cleanup failed.

| Finding | Cause and correction |
|---|---|
| G01 Spyder | Spyder's `spyder.app.start` calls its argument parser at import time. The old worker allowed configuration imports to occur with the installer's arguments still in `sys.argv`. Set Spyder's arguments before configuration and restore the worker's arguments on return. Give only the browser workers the detected browser path. Use the selected Science interpreter and a private home, configuration and kernel environment. |
| G02 Browser lifetime and cleanup | The previous supervisor could attach the worker to its job after Python had already started executing. It also treated the browser launcher exit as the end of the graphical test. Gate the Windows worker before normal Python site setup, then observe visible Chromium windows by job membership. After normal close, the job reaps remaining private processes. Linux uses a new process group and the private browser process. RC2 cleanup encountered WinError 32 on an Edge BITS temporary file inside the PDF worker's private Temp directory. The process holding that original handle is unknown. Disable optional browser background networking, component updates and background mode for the private invocation, and retry transient Windows directory locks for up to 6.3 seconds of delay. [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) · [Chromium user data directories](https://chromium.googlesource.com/chromium/src/+/main/docs/user_data_dir.md) |
| G03 Report persistence | The old report write came after the temporary directory context exited. A cleanup exception could discard all collected results. Atomically replace `<root>/science-graphical-validation.json` at startup, after each worker or skip, after each visual answer and after cleanup. Keep worker status, return code and error separate from automatic and visual checks. A timeout or cleanup error fails the aggregate. An omitted or blank response remains **SKIP**. With incomplete confirmations the aggregate stays **MANUAL VERIFICATION REQUIRED** unless a failure already determines it. A retained workspace path appears in the local report. |
| G04 OpenCV Qt6 shutdown | The image and video already worked in RC2. The worker now checks window visibility before submitting another video frame and pumps one final HighGUI event after destroying the windows. Qt emits the observed `QThreadStorage` diagnostic if thread-local data remains after its registered destructor has gone away. The exact upstream component owning each slot is unknown. Keep the warning visible and evaluate window closure and exit status independently. [Qt thread storage](https://doc.qt.io/qt-6/qthreadstorage.html) · [Qt diagnostic implementation](https://github.com/qt/qtbase/blob/dev/src/corelib/thread/qthreadstorage.cpp) |

### RC3 recorded outcomes

| Scope | Result |
|---|---|
| Windows 11 isolated Science | A fresh default solve linked all 45 direct requests. The running Science installation was outside the test layout. A test-only offline recreation initially misread an explicit package list. With the header fixed, that list linked alphabetically and the GTK post-link could not load `gmodule-2.0-0.dll` before its dependency was linked. Micromamba rolled back the attempt. The native regression uses the regular dependency solve. |
| Windows PowerShell 5.1 | All 10 fixture suites passed, including menu dispatch. An initial run from the synchronized checkout failed its regular-path guard. The rerun used a local NTFS copy. |
| Windows Spyder 6.1.9 | The unmodified RC2 worker reproduced the argument parser error and returned 2. Both RC3 `--worker spyder` variants passed, with and without the legacy `--browser` argument. Seven groups passed in each run, covering startup, connected IPython, the editor's F5 action, breakpoint/step/continue, rendered QtWebEngine Help, kernel restart and orderly shutdown. |
| Windows Edge 158 | The opt-in desktop regression observed real private Plotly, PDF and HTML windows after worker exit and closed them with the standard window-close message. A pre-existing separate test profile stayed open. The actual Edge launcher remained active while its private window was visible and returned 0 on close in a separate probe. Immediate cleanup in that probe hit WinError 32 on an Edge cache journal. The probe passed with production retries. The original BITS lock did not recur. All six graphical regressions passed, including the real file-lock retry and fixtures for early exit, timeout, skipped and blank responses, cancellation and persistent cleanup failure. |
| Windows installer menu **G** | The normal Windows PowerShell 5.1 menu selected an isolated Home Science interpreter and displayed the real OpenCV HighGUI and Video windows. Both closed via a standard window-close message and returned 0. Qt6 printed the same thread-storage warnings in both cases. Blank visual answers remained **SKIP**, cleanup passed and the root report and menu return were verified. |
| Ubuntu 22.04 under WSL | Python 3.12.16 and checksum-verified Micromamba 2.10.0 ran 155 cases, with 151 passing and four skipped. The skips cover PowerShell, native Qt/Fontconfig and the two Windows-only graphical regressions. An initial bootstrap download returned HTTP 404. The pinned release archive passed both checksum checks on retry. |
| Distributions | All three archives passed ZIP integrity and SHA-256 verification. The extracted candidate passed its source audit and all five distribution tests. The archives and checksum sidecars rebuilt byte-for-byte from that extracted source using the same Python and zlib runtime. |

### RC3 regression commands

In an isolated Science environment on the Windows desktop, run the following from the source checkout. The first pair drives the same worker argument parser used by **G**. The browser test opens private Edge or Chromium windows, checks them by process ownership and closes them programmatically. Human checks of content and interactions belong in the menu's visual result.

```powershell
python -IB tests/spyder_desktop_acceptance.py --graphical-worker
python -IB tests/spyder_desktop_acceptance.py --graphical-worker --browser 'C:\path to\msedge.exe'
$env:SCIENCE_GRAPHICAL_DESKTOP = '1'
python -IB tests/test_graphical_validation.py -v
Remove-Item Env:SCIENCE_GRAPHICAL_DESKTOP
```

### RC3 acceptance still open at initial delivery

- **Windows 11 MANUAL VERIFICATION REQUIRED.** Run each visual case in **G** from the extracted Windows bundle with an actual user confirmation, and record filled-in Plotly, PDF and HTML results. Fresh finalization, the original-session shortcut launch, Home/Safe, separate UAC, a full **V** payload scan and large Total Remove retain their native acceptance requirements.
- **Ubuntu 24.04 and 26.04 native desktop NOT TESTED.** Verify fresh install and Update, ownership receipt, the Spyder package's shortcut warning, GNOME/XDG launchers and **V** and **G** on disposable prefixes. Where applicable, check CUDA and the affected Fontconfig cache. WSL covers Linux regressions only.

Use the [development handoff and build commands](release-checklist.md#continue-development) to continue from GitHub on Ubuntu.

## 0.9.4 RC2 verification

The RC2 task starts from `889711c55b1cd444f7ed15c4813daf62d1e37dc4`. It covers Windows hook finalization, OneDrive integration, interrupted 0.9.3 ownership recovery, the Ubuntu shortcut and ownership reports, retirement of the installer OpenCL patch, visible validation, Total Remove progress and source-based distribution builds. The changes preserve Micromamba's native plan, approval, cache and transaction. The scoped Conda fallback remains available for CEP 46 / CUDA.

### Test levels

| Level | How it runs | Result |
|---|---|---|
| Quick Check | Automatic after install or Update when finalization runs | Selected imports, package and interpreter identity, runtime smoke |
| V — Validation | User starts it from either menu | Automatic package metadata, payload and runtime checks, including video, PDF/HTML generation and a Spyder kernel restart |
| G — Graphical validation | User starts it from a desktop terminal | Visible Matplotlib QtAgg sine curve, HighGUI image and toolbar, moving OpenCV test image, PyQt5, PySide6, QtWebEngine, Plotly 3D, Spyder editor/IPython, Help and Debugger, and PDF and HTML display |

Use the instructions printed before each window and answer after closing it. The report at `<root>/science-graphical-validation.json` records worker execution, document creation, browser lifecycle and user observations. A skipped case remains **SKIP**, and the aggregate stays **MANUAL VERIFICATION REQUIRED** when observations are incomplete. Spyder's editor/kernel, Help and Debugger confirmations in **G** are user observations. The separate [desktop regression](../tests/spyder_desktop_acceptance.py) automates them on an isolated profile. Firefox on Linux and Chromium-based browsers can display the browser examples with a temporary profile. PySide6 can be skipped when it is absent from the selected prefix.

### Native evidence supplied for the starting revision

| Platform | Recorded result on 3 December 2026 |
|---|---|
| Windows 11 x64 | Micromamba installed 505 packages in 352.4 s and ran an unchanged Update in 32.6 s. All 45 default requests, PyTorch 2.15.0 CPU, Python 3.14.10 and OpenCV 5.1.0 were present. Runtime Quick Check, Spyder, IPython, Matplotlib QtAgg, OpenCV Qt6 HighGUI, Help and an independent application passed. Hook finalization failed with an empty Path. Standalone launcher repair rejected the synchronized Desktop path. Approved Total Remove processed 131,396 entries. |
| Ubuntu desktop | Three packages updated in 27.3 s. Spyder 6.1.9, OpenCV 5.1.0 and IPython worked. The console reported the missing package shortcut descriptor and invalid ownership receipt while the package-state summary said `ready`. |

### Findings and RC2 checks

| Finding | Cause and correction | RC2 evidence |
|---|---|---|
| Windows PowerShell hook | PowerShell variable names are case-insensitive. The local solver variable `$profile` shadowed `$PROFILE` when the caller's finalization callback ran. Rename it to `$solverSpecs`. Save the exact phase and error location, and offer finalization-only recovery for verified packages. | The callback regression reproduced the failure on Windows PowerShell 5.1 before the fix. In an isolated Windows prefix with 508 real package records, the production callback completed in finalization-only mode and after a native no-change Update. Native Update package phase 73.7 s, including the solve. |
| Windows OneDrive launcher repair | The generic package-root path guard rejected all reparse attributes, including Cloud Files placeholders in Known Folders. Check Cloud Files tags only for profile and shortcut integration. Verify any existing shortcut's exact target and arguments before publishing. | The real Windows Desktop was reparse-tagged and passed the read-only integration check. Profile writes and a real Shell Link were tested in private directories with spaces. Launch from the user's synced Desktop remains a manual check. |
| Incomplete Windows 0.9.3 create and removal | The old detector allowed only an empty `conda-meta` skeleton. A partially linked prefix lacked the new ownership marker. Sealed fresh-install evidence with incomplete verification now supports a separately approved move aside, with the original content retained. Executable removal still requires the separate executable signature and shared-use checks. | The reported legacy transaction had an empty before inventory, 505 planned records and `completed=false` with `state-uncertain`. The real prefix was subsequently removed through Total Remove. RC2 regressions recreate that receipt shape with partial files, a mismatched seal and a neighboring environment. The original executable receipt's failing field is unknown. |
| Ubuntu Spyder shortcut unlink | The Spyder package post-link can rename `Menu/spyder-menu.json` to `.json.bak`. Micromamba 2.10.0 attempts removal from the original metadata path. RC2 disables package-created links and explains the warning when the backup matches the installed record. The existing GNOME/XDG integration stays in use. | The upstream unlink implementation confirms the missing-descriptor path. Verify the update of a live Spyder package and integrated desktop launchers on Ubuntu. [Micromamba 2.10.0 unlink implementation](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/link.cpp) |
| Ubuntu ownership and status | The old ownership exception combined invalid phase and executable-path checks. The summary read package state independently of finalization. RC2 validates the executable path before writing a receipt, reports the failing field and holds the state at `finalization_pending` during launcher/runtime setup. | Fixtures cover invalid phase, relative executable path and recovery classification across setup. The original sanitized report lacked receipt values, so the exact invalid field from that run remains open. |
| Windows OpenCL patch | The old workaround protected the loader's Windows activation and vendor-file handling. OpenCV 5.1.0 Qt6 in the qualified build has OpenCL compiled out. RC2 removes patch application and restores checksum-verified stock hooks for the qualified legacy build. | The fresh isolated prefix used stock hooks. Compile support, runtime availability and enablement were all false. Runtime Validation, stock activation, QtAgg, Qt HighGUI, Spyder's editor and connected IPython passed. A separate native test applied the historical patch to authentic loader files and verified the restored stock checksums. |
| Total Remove | The long inventory and deletion had sparse status output. Earlier preview text could call a selected registration external and later list it for removal. Use the actual plan for registry output and show progress during existing work. | Removal checks cover selected-root scope, refusal, preservation and approval. Repeat the large native run during practical acceptance. |

### Regression execution

- **Windows 11 x64 / Windows PowerShell 5.1.** All ten fixture suites passed, including 14 launcher cases using real Windows Shell Links and a redirected Desktop fixture, 23 removal-menu cases and 11 native whole-root fixture groups. The tests used local temporary files because the synced source checkout has Cloud Files attributes. The test process used the same process-only execution-policy bypass as the Windows start script. An early revision assertion and the launcher fixture's Auto layout stub were corrected.
- **Linux under WSL.** The automated suite ran 149 cases with Python 3.12.16 and verified Micromamba 2.10.0. It passed 147 and skipped the PowerShell-dependent check and the native Qt/Fontconfig case. The WSL host distribution was Ubuntu 22.04. A separate Ubuntu 24.04 userspace attempt stopped at WSL's unavailable user namespace. The first run exposed a preview expectation that needed to account for progress output and an interaction check that ran after the host-version guard.
- **Windows stock activation and Spyder.** The first IPython command-line probe hit PowerShell quote handling. The same computation passed from a synthetic script. The isolated Spyder GUI regression initially failed with a missing short Temp path, then timed out waiting for the window. The fixture now supplies a private kernel environment and waits for the visible window. The Debugger test had requested debugging before the preceding F5 command returned to the IPython prompt. Spyder discards requests while the console is busy. After waiting for the prompt, the isolated desktop regression passed all seven groups, including the editor, connected IPython, breakpoint/step/continue, QtWebEngine Help, kernel restart and clean shutdown. The separate automatic runtime probe passed kernel startup, execution and restart.
- **Windows installed payload.** The full installed-prefix scans were stopped while still running. The targeted native check read 121 installed hashes across OpenCV, its Python binding and the OpenCL loader with zero differences. It reported 11 entries outside the verified hash scope. The path guard now uses filesystem metadata directly and still rejects reparse paths for payload, package and removal operations.
- **Distributions.** Source and platform manifests, all three ZIPs and their SHA-256 sidecars passed verification. The extracted candidate passed its audit and five distribution tests. Rebuilding from that extracted source produced byte-identical archives on the same build runtime.

### Remaining acceptance

- **Windows 11 MANUAL VERIFICATION REQUIRED.** Run the extracted ZIP through the ordinary user's menu in OneDrive Documents and Desktop. Check true fresh finalization, **L**, the actual shortcut launch and the full **G** sequence. Repeat Home/Safe, separate UAC, the complete **V** payload scan and a disposable large Total Remove. Use the installer bundle in a local directory.
- **Ubuntu 24.04/26.04 native desktop NOT TESTED for RC2.** Run a fresh install and Update on a disposable prefix, exercise **R**, check the native package receipt and test GNOME, XDG Desktop, **V** and **G**. Record any recurrence of the shortcut warning and any invalid receipt field.
- Native CUDA, Windows MSVC/SDK, physical cameras and the affected Ubuntu Fontconfig desktop configuration require separate coverage if applicable. [Native acceptance checklist](release-checklist.md#native-acceptance-checklist)

The [development handoff](release-checklist.md#continue-development) and [ZIP build steps](release-checklist.md#build-and-verify-local-zips) are in the release checklist. The detailed 0.9.4 baseline results follow.

## 0.9.4 development verification

The installer tests use disposable package-manager roots and synthetic data. Validation of the full scientific environment and site-specific desktop or hardware checks use the separate [native acceptance checklist](release-checklist.md#native-acceptance-checklist).

| Platform acceptance | Status |
|---|---|
| Windows 11 x64 / Windows PowerShell 5.1 | MANUAL VERIFICATION REQUIRED |
| Ubuntu 24.04 LTS native acceptance | MANUAL VERIFICATION REQUIRED |
| Ubuntu 26.04 LTS full desktop acceptance | MANUAL VERIFICATION REQUIRED |

### Bounded development checks

| Check | Status | Scope |
|---|---|---|
| CPU profile dependency resolution | PASS | Native Micromamba 2.10.0 online dry run on Ubuntu 26.04.1 LTS. It selected 587 records and covered all 45 direct defaults in 9.174 s. The plan included ReportLab 5.1.3, pypdf 7.2.0, Jinja2 3.1.6 and Spyder 6.1.9. This measured solving only. |
| Optional CPU PyTorch dependency resolution | PASS | Native online dry run selected PyTorch 2.15.0, build `cpu_mkl_py314_hd89657c_102`, in 4.259 s. |
| Ubuntu 26.04.1 package and runtime checks | PASS | Real conda-forge install in a disposable prefix selected 587 records and covered all 45 direct defaults. Cold native packaging took 133.7 s. After fixing launcher and invocation issues found during the run, the no-change Update took 7.535 s overall, including 4.1 s in Micromamba. The quick runtime check passed 11 imports, including ReportLab, pypdf and Jinja2. Launcher syntax and discovery passed and Diagnostics generated a report. Selected-prefix removal preserved the shared cache and fixture environment. A fresh warm-cache reinstallation passed end to end, with 6.3 s in Micromamba. |
| Separate Ubuntu 26.04.1 Validation | PASS | Headless validation took 14.478 s. Deep package metadata and payload, Python identity, requested packages, PDF/HTML, FFmpeg video and the IPython kernel passed. Spyder desktop, Fontconfig with the desktop's cache and OpenCV HighGUI require graphical verification. |
| Native installer package lifecycle | PASS | Real Micromamba transactions on a disposable root with inert packages covered the first installation of all 45 default names, Update, no-change Update, optional addition and removal, a manually added package, and preservation of a sibling Diranalyser fixture. |
| Native Micromamba cancellation | PASS | Native Micromamba 2.10.0 returned success on declining a fixture plan without changing the environment history. A successful no-change operation wrote history. The installer uses native outcome and prefix evidence for recovery. |
| CEP 46 fallback and hardware detection | PASS | Isolated Conda 26.10.0 and NVIDIA virtual packages 0.3.0 reported `__cuda=13.2` and `__cuda_arch=12.0` on the RTX 5060 Ti, in agreement with NVIDIA device reporting. A native `tzdata` probe, declined and accepted plan, and removal passed in the temporary prefix. Micromamba could not solve an inert package requiring `__cuda_arch >=12.0`; the hardware-verified Conda fallback installed it after its native approval. |
| Windows launcher repair | PASS | PowerShell 7.4.6 verified 13 cases on disposable paths with mock WScript. Native Windows COM and desktop acceptance use the separate checklist. |
| Generated Windows Long Path command | PASS | PowerShell 7.4.6 executed the generated command with inert registry providers. Verified the full registry path, setting name and value, a Unicode Home path with an apostrophe, the selected ordinary user SID in Home/Safe, the already-enabled case, and the shared-parent ACL boundary for an already-writable or existing Safe layout. The same test failed against 0.9.3 because the generated Set-ItemProperty command had no arguments. Native UAC and NTFS acceptance remain separate. |
| Full Windows package duration | MANUAL VERIFICATION REQUIRED | Time the first install on the native target with its usual security and indexing settings. See the [earlier timing report](windows-update-recovery-performance.md). |

### Package driver benchmark

Ubuntu 26.04.1 LTS and Micromamba 2.10.0, using 45 inert archives named after the default packages. Each of five alternating direct and installer trials had an empty cache and read the same local fixture channel. Times are medians.

| Timed operation | Seconds |
|---|---:|
| Direct native package operation | 0.1129 |
| Installer package phase | 0.1168 |
| Native portion of installer phase | 0.1131 |
| Estimated frontend overhead | 0.0038 |
| Separate deep package metadata and payload check | 0.0017 |

The benchmark isolates the package driver and deep file checks. It excludes network downloads, application launchers and scientific or desktop validation. The native Windows acceptance checklist includes separate full-install timing.

### Reproduce the development checks

From a verified checkout on Ubuntu, with Micromamba on PATH:

```bash
python3 -B -m unittest discover -s tests -p test_linux_native.py -v
python3 -B -m unittest discover -s tests -v
python3 -B tools/audit_release.py
```

On Windows use `tests\verify_windows_powershell51.ps1` for the native PowerShell regression entry point. The [release checklist](release-checklist.md) covers ZIP verification and physical acceptance.

Run **Diagnostics** for reports on the installation, configuration coverage, runtime and recovery state. **Validation** is the separate, deeper verification path. Run the foundational runtime checks independently of installation when evaluating a changed prefix. The Linux [functional suite](../linux/science-functional-check.py) accepts `--prefix`, `--configuration`, `--output` and `--cases` for focused checks. For actual Spyder editor, kernel, Debugger and Help operations on the desktop, see the [Spyder acceptance test](../tests/spyder_desktop_acceptance.py).

The results below are historical. Reproduce earlier commands from the corresponding source revision. Current checks are listed above.

## Historical acceptance

### 0.9.3 candidate acceptance

The finalization pass on Ubuntu 26.04 verified the CUDA 12.9 transition on an RTX 5060 Ti with NVIDIA driver 595.99.02. The locked plan had 85 links, 72 unlinks, 25 CUDA downgrades and no package removals. The final package inventory passed deep verification of all 639 records. Two Conda records used archive-relative Python paths. The 0.9.3 installer verified the installed paths and payloads against the approved archives and canonicalized this record form. The 0.9.4 package workflow leaves original manager records in place.

The live prefix passed Spyder startup and IPython execution, OpenCV 5.1 Qt6 HighGUI and image thresholding, synchronized PyTorch 2.13.0 CUDA computation, and an NVCC 12.9.86 build and GPU execution using the prefix-local GCC and sysroot. Focused Python and PowerShell fixtures covered configuration migration, transaction identity, recovery and backend selection. Physical acceptance of this installer revision on Windows and Ubuntu 24.04 remains pending.

A subsequent normal Update used Micromamba and proposed 59 links and 56 unlinks, with zero downgrades and zero package removals. The locked dry run matched those actions. The proposed PyTorch 2.15.0 and FFmpeg 9.1.0 upgrades remain unapplied. The installed configuration retained its broad CUDA PyTorch request and the FFmpeg 9 GPL range.

On the upgraded Ubuntu 26.04 LTS workstation, Repair reconciled 621 records to the 619 approved identities. After seven CUDA development additions, all 626 identities passed verification. A separate normal Update completed without changes. An independent fresh CUDA installation on the same host passed deep verification of all 626 records. It also passed the 15 functional groups and seven Spyder desktop checks, including NVCC, synchronized PyTorch CUDA, Debugger and Help. Package recovery and Fontconfig rollback were both exercised on isolated data. See [recovery details](package-recovery.md), [platform coverage](recovery-platforms.md) and [CUDA profile selection](configuration.md).

Ubuntu 24.04.5 userspace passed 158 distinct regressions with Python 3.12.3 and Micromamba 2.10.0, including native transactions, recovery and an offscreen Qt5/WOFF reproduction. See [platform coverage](recovery-platforms.md) for the limits of these runs.

Run the Python regressions from the extracted source tree. Set `SCIENCE_TEST_MICROMAMBA` to an independently verified 2.10.0 binary, `SCIENCE_TEST_PWSH` to a PowerShell runtime and `SCIENCE_TEST_FONT_PREFIX` to a compatible Qt5/Fontconfig prefix to include the native fixtures. The isolated package tests exercise genuine native transactions and the private caches are disposable.

```bash
python3 -B -m unittest discover -s tests -v
python3 -B tools/audit_release.py
```

For physical Ubuntu GPU and desktop acceptance, use the functional test CLI's `--help` to select the prefix, active configuration, user font-cache copy and private JSON output. Run the separate Spyder desktop test with the selected Science interpreter. Its private profile drives the real editor, breakpoint, debugger step and continue, Help DOM, console and kernel restart. Confirm the application-menu and desktop launchers in the logged-in user session. Component outcomes before and after the normal Update, native platform limitations and the exact ZIP checksum are recorded in the accompanying local test report.

## Historical reporting verification

See [Scientific Reporting and Document Generation](scientific-reporting.md) for the tested configurations, results and mandatory physical Linux and Windows acceptance.

## v0.9.2 Ubuntu 24.04 LTS acceptance

These workflows passed in a native Ubuntu 24.04 LTS test on x86-64.

| Check | Result | Evidence |
|---|---|---|
| Fresh installation without PyTorch | PASS | No PyTorch selected. The approved plan left PyTorch out. |
| Fresh installation with NVIDIA CUDA | PASS | The CUDA package transaction and automatic checks completed. |
| CUDA computation | PASS | PyTorch 2.13.0 completed computation on a CUDA-capable NVIDIA GPU. |
| Science removal without PyTorch | PASS | 9 seconds. Other environments and shared cache were preserved. |
| Science removal with CUDA PyTorch | PASS | 10 seconds. Other environments and shared cache were preserved. |
| USB Camera Test | PASS | Native V4L2 capture and preview passed. |
| Installation progress | PASS | Native terminal run used the installer monitor with a simulated Micromamba child and delayed Python verification. |

The earlier Science removal took 107 seconds in the same test setup. These are observed times for **3 — Remove Science environment**. To compare versions, use equivalent disposable test directories with the same package set, sibling environments and cache, then time the complete Science removal and verify preservation. Total Remove was tested separately on disposable Linux roots and in two earlier Ubuntu 26.04 LTS hotfix checks.

The installation progress regression run passed **86 Python tests**, **147 PowerShell tests** and **C# 5 compilation**. PowerShell ran under Linux. The simulator exercises the real installer transaction and progress path with inert package records in an isolated directory. Run it from the source checkout on Ubuntu.

```bash
python3 -B tests/test_install_progress.py --native
```

Look for `00:00` when the approved phase starts. In the simulator, `00:05` and `00:10` show Micromamba activity, and `00:15` and `00:20` show Python verification. The clock stops at the package-phase `PASS`. This test leaves the installed environments and package caches untouched.

## Windows 11 native acceptance pending

Integrated v0.9.2 installation, update and removal under native Windows PowerShell 5.1 remain **PENDING**. The earlier Windows camera test is recorded separately below.

Use a verified ZIP and an approved disposable Home or Safe layout. Install and update the same Science environment. Check the package phase, first Spyder console, OpenCL/FFV1 and the HDF5 compatibility sample. Keep a sentinel environment beside Science. For the current menu keys and removal targets see the [Windows maintenance guide](windows-installation.md#configuration-and-maintenance).

## v0.9.1 camera hardware acceptance

Physical capture and preview are separate from installer and runtime acceptance. Automated camera regressions use simulated devices and bounded worker processes.

| Target | Required physical check | Status |
|---|---|---|
| Windows 11 | DirectShow capture and preview in the installed Science environment | PASS at `dce8fa56`; Windows PowerShell 5.1 |
| Ubuntu 24.04 LTS | V4L2 capture and preview | PASS on the earlier v0.9.1 camera implementation |
| Ubuntu 26.04 LTS, first test | V4L2 capture and preview | Historical acceptance reported by the maintainer. Detailed device results are unavailable in this checkout. |
| Ubuntu 26.04 LTS, second test | Independent device results, including unsupported interfaces where applicable | Historical acceptance reported by the maintainer. Detailed device results are unavailable in this checkout. |

Follow the [camera test instructions](camera-testing.md). Record the commit, backend, per-device status, observed resolution and preview result. Include a capture-only check and, if available, a functional camera alongside an unsupported or inaccessible device.

The Windows 11 camera test of v0.9.1 at `dce8fa56` included discovery fix `62b5d67`. DirectShow returned three consecutive valid 640×480 frames. The first preview was visible and ran for about five seconds. Single-camera selection and **Test all** passed. This was a camera check. Integrated installer acceptance is tracked separately.

The Ubuntu 24.04 LTS V4L2 test produced three valid 640×480 frames and displayed a preview. A metadata-only node returned `UNSUPPORTED (NO_VIDEO_CAPTURE)`. **Test all** passed.

The v0.9.1 automated run passed 93 Python tests. On Linux PowerShell 7.4.6, eleven PowerShell suites passed, including the inert Micromamba transaction test. The native-Windows launcher repair and NTFS whole-root removal suites could not complete on Linux and reproduced the same host limitations on the baseline. Both versioned ZIPs passed extraction and manifest verification. A camera-free Ubuntu run returned `SKIP (NO_CAMERA)`. The installed Science environment was used for a device list and a read-only OpenCV backend check.

## v0.9.1 lifecycle verification

Two Ubuntu 26.04 LTS systems passed the cumulative Linux hotfix before integration. The integration was also checked with real Micromamba 2.10.0 and offline inert packages in disposable Linux roots. The fixture created two environments in each of two roots. Science-only removal preserved its sibling environment and cache, and the same prefix could be recreated. Whole-root removal then deleted the selected directory with arbitrary files and group-write access while preserving the second root, shell settings and external registry entries.

Windows policy and transaction fixtures were exercised on Linux PowerShell. See the [current Windows acceptance scope](#windows-11-native-acceptance-pending) for native rights and junction handling.

## v0.9.0 Ubuntu 24.04 LTS acceptance

The v0.9.0 native test used Ubuntu 24.04 LTS, an existing Science environment and development revision `333feee`.

| Test | Result | Evidence |
|---|---|---|
| Install/update | PASS | 4 package upgrades, 4 rebuilds, 0 removals. The native transaction, automatic runtime tests and Spyder launchers passed. |
| Environment-in-use protection | PASS | The installer blocked the update while another Bash session was using Science. **Recheck** let the update proceed after that session closed. |
| Optional PyTorch CUDA installation | PASS | In the v0.9.0 optional-packages menu the maintainer selected CUDA, reviewed and approved the plan, and completed the native installation. 38 packages installed, 4 upgrades, 9 rebuilds, 0 removals. Automatic runtime tests passed. |
| CUDA computation in Spyder | PASS | PyTorch 2.14.1 reported CUDA availability as `True` on a CUDA-capable NVIDIA GPU. A 1,000 × 1,000 GPU matrix multiplication followed by CUDA synchronization completed on `cuda:0` with result shape `torch.Size([1000, 1000])`. |
| Scientific runtime and launchers | PASS | Python 3.14.10, Spyder 6.1.8, OpenCV 5.1.0, FFmpeg 9.0.2, IPython kernel, Spyder GUI and FFV1/MKV checks passed. |
| Other Micromamba environments | PRESERVED | Both package transactions preserved the other environments. |

The installer reported CUDA **13.5** dependency compatibility. The installed PyTorch build reported **13.4** through `torch.version.cuda`. Both are the observed values from the same accepted workflow.

This v0.9.0 Ubuntu 24.04 LTS test covered updating an existing environment. The [0.9.2 fresh-install and removal results](#v092-ubuntu-2404-lts-acceptance) are recorded above.

## v0.9.0 regression history

| Change | Python | PowerShell on Linux | Additional evidence |
|---|---:|---:|---|
| Optional PyTorch installer menus (`c290529`) | 56/56 PASS | 163/163 PASS | CPU and CUDA selection, configuration backups, cancellation and no-op handling. |
| CUDA compatibility correction (`333feee`) | 60/60 PASS | 165/165 PASS | Source and recovery suites, PowerShell parsing, source integrity and the isolated Ubuntu 24.04 LTS CUDA solver check passed. That dry run stopped at approval. The native installation and computation results are recorded above. |

## v0.1.0 preparation and follow-up (historical)

These checks were part of **v0.1.0 Development Release preparation**. Native target-system acceptance is recorded separately.

### Release-default addition follow-up

The v0.1.0 follow-up added shared Python/PowerShell configuration-upgrade cases and report tests. It verifies approval/decline, non-interactive preservation, identity matching, customization, atomic failures, unrelated synthetic environments and the native solve boundary. Results: Python **37/37**, PowerShell configuration **67/67**, locked transactions **23/23**, Bash/entry smoke **11/11**, source/platform manifest and Markdown audits passed. Full logs are recorded with the local delivery. The previous tables below remain historical evidence. See [configuration additions and final native acceptance](release-package-upgrade.md).

During that follow-up, verification used isolated fixtures. The Windows configuration and event tests ran on Linux PowerShell 7.4.6.

### Spyder startup fix verification

The focused v0.1.0 follow-up ran **26 Python tests successfully, with one PowerShell-dependent test skipped** (27 discovered). The ten new activation/startup methods cover home/unrelated working directories, source and installed-style bundles, foreign cached module names, integrity failure, managed launcher targeting and Science interpreter configuration. The original source reproduces the reported missing-module error; the corrected source passes.

A real headless `spyder_kernels.console` was started using the existing Science Python with temporary profiles/caches. It executed the corrected imports from the user's home directory and verified the Science interpreter/prefix and media tool paths. All environment inventories and installed support matched; a native file-write audit confirmed that the test did not write existing home-directory settings. Concurrent live profile changes were retained. Full GUI-connected console acceptance remains pending. See the [focused report](spyder-startup-fix.md).

PowerShell/Windows transaction suites below are retained initial-preparation evidence and were not rerun for this Linux-only change.

### Initial preparation checks (retained evidence)

| Check | Result | Scope |
|---|---|---|
| Python unittest | 17/17 passed | Shared fixtures, migration, mutable JSON/immutable manifests, channel and entry-point regressions, reordered media preview |
| PowerShell configuration/entry tests | 51/51 passed | Linux PowerShell 7.4.6; shared fixtures, migration/backups/idempotence, actual error-preference assignments and launcher helper loading |
| Windows transaction tests | 23/23 passed | Linux PowerShell 7.4.6 + native Linux Micromamba 2.10.0; inert noarch packages with Windows target selection |
| Bash syntax and Linux CLI entry smoke | 11/11 passed | All shipped Bash files; installer `--help`; safe menu quit/config-location paths |
| Distribution and source integrity | Passed | Public file allowlist, source/platform hashes, extracted distribution structure and Markdown links |

Transaction tests cover a fresh explicit create, frozen version update, same-version build change, preserved independent user package, missing-payload same-identity relink, cancellation, SHA/UNLINK/prefix/duplicate-name failures and missing approval seal. Deliberate changes to configuration, in-memory lock, lock file, native input, archive, installed identities, metadata/history and executable all stop before package commit. A mocked mismatching native preflight proves the commit is not called. Native positive paths use the real Micromamba executor; small synthetic packages contain only inert text, not scripts or native code.

All temporary runtimes, fixtures, package roots and caches used for preparation are under RAM-backed `/tmp`. Native test processes receive a private temporary home so fixture registration does not change the user's environment index. Test roots are removed automatically. No existing Science or other Python environment was modified; Micromamba was not removed.

### Maintainer commands

Run from the project root. These commands are for development verification; users customize packages through JSON and the menu.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
pwsh -NoLogo -NoProfile -File tests/test_configuration.ps1
python3 tests/make_transaction_fixtures.py /tmp/science-contract-fixtures
pwsh -NoLogo -NoProfile -File tests/test_transaction.ps1 \
  -Micromamba /path/to/micromamba-2.10.0 \
  -Fixtures /tmp/science-contract-fixtures -TempRoot /tmp
python3 tools/audit_release.py
```

Use temporary XDG cache/config/data directories when running portable PowerShell. Remove the generated fixture directory after testing. The transaction test deliberately accepts an explicit test binary path; the production wrapper separately requires the immutable Windows bootstrap hash.

### Prior evidence retained

The earlier bounded package-selection and Bleach investigation evidence remains locally unchanged. The four Bleach dry runs are **prior evidence**, not rerun release-preparation results. No permanent Bleach/tinycss2 pin was added. No broad solver matrix was repeated.

### Not run / not accepted

- Native Windows 11 / Windows PowerShell 5.1 installation, removal, bootstrap, DLL/hooks and launcher acceptance.
- Complete Ubuntu 24.04 or 26.04 remove/install acceptance.
- Spyder GUI startup and its first connected IPython console, real media/GUI checks and launcher persistence after login. The focused headless Science kernel check is recorded above.
- Full scientific environment installation during this preparation.
- Optional-package combination matrix, broad CUDA/GPU testing or synchronization/retirement tests.

Record the status of these platform checks with the milestone under the [development and publication policy](release-checklist.md).
