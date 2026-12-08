# Changelog

## 0.9.6

- Keep native Python user site-packages out of Science and isolate inherited Python environment variables during Micromamba activation, run and managed Spyder launches.
- Preserve Python isolation in the Ubuntu Spyder shortcut when the login shell supplies a different Micromamba activation level.
- Retain h5py and add structlog as an explicit conda-forge default. Verify resolved import origins, default and latest HDF5 formats, and structured JSON logging.
- Preserve native package selection and record the Windows OpenCV Qt6 and HDF5 compatibility limit. [Verification and acceptance](docs/testing.md#096-verification)

## 0.9.5

- Finalize the accepted 0.9.4 RC9 implementation as the stable 0.9.5 version. Existing installations retain their package requests, channels, constraints and ownership receipts.
- Use Micromamba's native plan, approval, cache and transaction on Ubuntu and Windows. Recognize compatible legacy installer metadata and keep unrelated environments outside Science maintenance.
- Let the native solver choose compatible builds. Retain the isolated Conda fallback for CUDA and CEP 46 when needed. Reduce redundant plan checks and repeated no-change finalization.
- Edit ordinary requests in `packages.txt` from menu C. Support native package removal and preserve independent user package choices.
- Verify package records and payload checksums, scientific runtime, PDF and HTML reporting, and USB camera capture. Improve Spyder startup, editor, IPython kernel, Help and Debugger checks.
- Run graphical checks in private profiles with separate user confirmation. Support Snap browser documents and preserve partial results and workspace cleanup on cancellation.
- Record the user's 12 of 12 visual confirmations on Niobium and keep native platform acceptance scoped to its evidence. [Current verification](docs/testing.md#095-verification)

## 0.9.4 RC9 development candidate

- Open synthetic G documents where Snap browsers can read them. Prefer a supported Linux default browser and retain the desktop environment with a private test profile.
- Separate browser startup and document generation from user confirmation. Show whether G is waiting for a window to close or for an answer. Run the private Spyder G session without a spare kernel and keep timed progress on automated Validation.
- Keep Spyder profile preparation out of Linux native package hooks. Refresh the recognized installed activation hook and remove the extra heading after V. [RC9 evidence](docs/testing.md#094-rc9-verification)

## 0.9.4 RC8 development candidate

- Pass Linux and Windows direct requests to targeted Micromamba Update as required MatchSpecs. Keep the native display and approval.
- Read only the CUDA runtime and architecture from CUDA forecasts. Remove the Linux general package plan checker.
- Avoid repeated package scans and Linux finalization when the installed support and earlier Quick Check remain current. [RC8 evidence](docs/testing.md#094-rc8-verification)

## 0.9.4 RC7 development candidate

- Migrate attributable Ubuntu installer locks from 0664 to 0600 under the exclusive lock. Preserve the inode and inherited lock.
- Show actionable local preflight reports for blocking files and directories on Ubuntu and Windows. Keep identifying details out of shareable Diagnostics.
- Use menu C and one editable `packages.txt` for ordinary requests. Preserve saved channels and constraints during migration and keep explicit package removal in the native manager.
- Accept stable post releases within the compatibility policy. Let the solver select compatible GCC and sysroot versions for Linux CUDA 12.9.
- Audit the README, testing and handoff candidate references. [RC7 evidence](docs/testing.md#094-rc7-verification)

## 0.9.4 RC6 development candidate

- Launch Linux Validation and Graphical validation with the supported Micromamba 2.10.0 command and inherited streams.
- Check current-run reports against native exit codes. Record startup failures, unfinished reports and real headless skips as distinct outcomes.
- Preserve progress, interactive input, cancellation and scoped cleanup. Record native Ubuntu verification and the user's physical Windows RC5 outcomes. [RC6 evidence](docs/testing.md#094-rc6-verification)

## 0.9.4 RC5 development candidate

- Discover a compatible Windows MSVC x64 toolset and SDK for **V — Validation**. Initialize the compiler environment only for CUDA development subprocesses. Run the Science prefix's NVCC for both native GPU code and PTX JIT.
- Report PyTorch GPU calculation independently of CUDA development. Missing compiler prerequisites block only development tests. Keep normal installation, update and runtime available with conda-forge binaries.
- Start the active and replacement Spyder kernels directly in the private Windows desktop regression. This avoids a timeout while closing an unused spare kernel.
- Preserve CUDA phase results, versions and classified failures in redacted diagnostics. [RC5 evidence](docs/testing.md#094-rc5-verification)

## 0.9.4 RC4 development candidate

- Show phase states, package and SHA-256 counts, runtime checks and elapsed time during **V — Validation**. Save checkpoints atomically and retain completed results on cancellation.
- Verify Windows payloads in the installer host with bounded native .NET readers. Verify Spyder's moved launcher against its registered source digest and report the regenerated GTK loader cache as unverified.
- Ship the shared Spyder desktop regression in both installers. **V** uses an isolated profile, while **G** remains the visible user acceptance route.
- Show solver activity separately from native CUDA approval and transactions. An existing Windows installation can retry an unsatisfiable, hardware-verified Conda solve with flexible dependency updates. See the [RC4 evidence](docs/testing.md#094-rc4-verification).

## 0.9.4 RC3 development candidate

- Start Spyder from **G — Graphical validation** with Spyder's own arguments and an isolated profile.
- Track Windows browser windows through launcher exit and clean up their private profiles with bounded retries for transient file locks.
- Save worker outcomes, explicit visual confirmations and cleanup status atomically throughout **G**. Let Enter leave a result unconfirmed.
- Finish processing OpenCV HighGUI close events before leaving the worker. See the [RC3 test evidence and remaining acceptance](docs/testing.md#094-rc3-verification).

## 0.9.4 RC2 development candidate

- Fix Windows PowerShell profile scope during install and Update. Recovery can finish a verified package transaction without a reinstall and Diagnostics identifies the failing stage and source line.
- Use the Windows user Desktop Known Folder and recognize Cloud Files attributes on launcher and profile paths. Restore **L — Repair Spyder launchers** and preserve existing foreign shortcuts.
- Recognize a sealed incomplete 0.9.3 Windows create. Offer an approved move aside for partially populated prefixes. On Ubuntu, report pending finalization independently of the package database and identify invalid ownership receipt fields.
- Retire the installer OpenCL workaround and restore known originals on legacy prefixes. Diagnostics and Validation report OpenCV's compile flag, runtime availability and enable state independently.
- Add **G — Graphical validation** on both platforms. Keep Quick Check and **V — Validation** automatic. Align the removal menu keys and show progress during Total Remove.
- Build and checksum each platform ZIP and the complete RC2 source candidate. See the [RC2 verification and handoff](docs/testing.md#094-rc2-verification).

## 0.9.4 development

- Return the installer to a Micromamba frontend. Micromamba shows and confirms its actual plan and uses its normal cache, package validation and progress. Remove the installer-managed archive staging, private transaction channels, offline locked replays and Windows package transaction timeout.
- Preserve user package selections and independent additions. Apply approved changes to recognized release defaults, including the supported Spyder 6.x range. Keep all accepted default requests in the first fresh installation.
- Preserve the CUDA hardware and compiler checks. Use isolated Conda for verified CEP 46 compatibility when needed, with Conda's native plan and confirmation.
- Record fresh install ownership before package work. Distinguish incomplete creation, interrupted Update, damaged metadata and unknown ownership. Retain evidence from older installations for review.
- Keep quick installation checks and separate deeper Validation. Preserve Windows OpenCL, Ubuntu Fontconfig and desktop integration. Fix the generated elevated Windows Long Path command while using the original installation identity.
- Document the [architecture](docs/architecture.md), [deletion log](docs/deletion-log.md) and [native acceptance procedures](docs/release-checklist.md#native-acceptance-checklist).

## 0.9.3 development

### Recovery and reliability

- Check Ubuntu Conda records and owned payloads around native transactions. Isolate Python user-site packages during Micromamba execution.
- Preserve update outcomes, collect diagnostics independently of the target and restore output streams even when finalization fails.
- Add a preview, approved repair, verified payload backup and guarded restoration for a completed transaction with stale installed records.
- Complete selected CUDA development profiles with platform-specific compiler dependencies. Verify an NVCC-built kernel and a separate PyTorch CUDA calculation.
- Keep Micromamba as the default package manager and add a managed Conda fallback for CEP 46 CUDA solves and locked updates. Verify the driver and the least-capable GPU directly before using the fallback.
- Use a prefix-local GCC 14.4 and glibc 2.39 sysroot for Linux CUDA 12.9 development. Keep the system toolchain and native Windows MSVC flow independent.
- Default to OpenCV 5.1 Qt6. Offer changes to recognized earlier defaults during interactive configuration review and preserve customized requests.
- Prefer a feasible general Update without version downgrades and show the plan before any package commit.
- Verify and restore duplicate package records under Windows file and process guards. Diagnose a damaged prefix independently of its Python.

### Removed or superseded behavior

- Removed automatic broad user font-cache rebuilding on Spyder startup failure. The Linux cache command requires a reproducible native signature, a single demonstrated culprit, a verified backup and an explicitly approved SHA-256. Restoration of existing backups remains available.
- Replaced the Ubuntu failure summary's strict record reread and unscoped log tee, and excluded Python user-site distributions from native package commands.

### Reporting

- Generate multipage PDF reports with ReportLab, inspect and merge them with pypdf, and render self-contained HTML reports with Jinja2 and Plotly. The default configuration for Ubuntu and Windows now contains 45 direct requests.
- Existing installations offer the three reporting requests through the configuration review. Install/update and runtime diagnostics check the selected reporting formats with synthetic data.
- The maintainer confirmed the Niobium update and accepted the PDF and HTML test results. Physical Windows 11 acceptance is pending. See [reporting verification and acceptance](docs/scientific-reporting.md).

## v0.9.2 development

- Show a consistent platform heading on the main menu and installation screens. Show the Ubuntu Current / Target summary once before Micromamba validation.
- Offer No PyTorch, CPU and NVIDIA CUDA during fresh installation. Check GPU and driver compatibility only for CUDA requests.
- Use one elapsed-time clock for the approved package phase, including archive preparation, Micromamba execution and installer verification.
- Clarify the separate removal actions and normal cancellation messages. Scope the Ubuntu Science preservation check to sibling environment entries and shared resource boundaries.
- Record Ubuntu 24.04 LTS fresh installation, CUDA computation, Science removal, USB camera and installation progress acceptance. Native Windows 11 installer acceptance remains pending.

## v0.9.1 development

- Give the first Windows camera preview its own HighGUI initialization deadline, and preserve validated frames if preview or cleanup fails.

- Windows camera discovery tries bounded DirectShow index probes when native enumeration is empty. Worker startup has a separate timeout from device opening.

- Add the optional USB Camera Test to both installer menus and standalone launchers. Select one camera or test multiple devices independently using DirectShow on Windows and V4L2 on Ubuntu.
- Classify unsupported V4L2 nodes, validate consecutive frames in bounded workers, and optionally show live preview. Include redacted JSON results for unattended checks.
- Report Scientific Python 0.9.1 in both installers and generate versioned platform ZIPs with the camera test. Existing package configuration, layout identifiers and ownership evidence remain compatible.

## v0.9.0 development

- Integrated the cumulative Windows installer fixes for channel arguments, approval, callback scope, contaminated native JSON output and standalone launcher repair.
- Verify retained Windows packages with conda-forge before restoring missing or temporary package sources.
- Resume Windows finalization from matching approved package identities and require a matching prefix ownership marker for removal.
- Check Ubuntu Science environment ownership independently of the Micromamba root.
- Add optional PyTorch CPU/CUDA selection to both installer menus, with configuration backups and runtime backend checks.
- Verify the NVIDIA driver and GPU capability when solving CUDA packages. Document native Ubuntu 24.04 LTS acceptance for the existing-environment update, Spyder and PyTorch CUDA computation.

## 0.1.0 Development Release — preparation

### Added

- Opt-in release-default additions to existing JSON on interactive Install/update, preserving user constraints/channels and non-interactive behavior.
- Separate effective-request, release-default, installed-package and recorded-import coverage in runtime reports.

- Shared, validated JSON configuration with 42 default direct Conda requests.
- Safe migration with automatic backups and preservation of user package restrictions.
- Separate immutable installer manifests and editable user configuration.
- Windows approved-plan execution: SHA256-bound review, verified archives, offline exact inputs, LINK/UNLINK comparisons and installed-state checks.
- English platform, configuration, technical, testing and release documentation; MIT license.

### Fixed

- Ubuntu Science activation (including isolated Python hooks), managed Spyder and kernel support resolve sibling modules independently of the working directory, with no project import-path mutation.

- Windows Install/update no longer commits a fresh unconstrained online solve after approval.
- Windows entry-point error-preference assignments and an embedded BOM in the launcher helper.
- Ubuntu preflight preview handles reordered package lists and alternate valid media request syntax.
- Windows menu validates migration before Windows preparation changes settings.

### Scope

- Preserves the existing Ubuntu transaction and removal safeguards.
- No automatic synchronization, package ownership, pending-retirement or GPU combination matrix.
- Native target-system installation and Spyder/kernel acceptance remain pending. No public release has been published by this preparation step.
