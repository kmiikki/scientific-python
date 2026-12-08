# Scientific Python Environment architecture

## Implemented design

Scientific Python 0.9.6 extends the native transaction architecture from 0.9.5 with prefix-local Python isolation. The product version identifies the installer and its support files. Existing environment ownership, configuration schemas and native solver requirements carry forward. [Release verification](testing.md#096-verification)

**The installer serves the user, not the other way around.**

Scientific Python is a Micromamba frontend. Package management belongs to the package manager. **The installer exists to reduce complexity for the user, not to introduce additional complexity.** Use sensible defaults, automatic recovery for verified installer artifacts and transparent native decisions.

- **The installer must safely migrate its own legacy metadata and must not require manual repair of ordinary artifacts created by earlier supported versions.** Verify provenance before changing an artifact. Repeat migrations safely and preserve foreign, ambiguous or active resources.
- **Every blocking installer error must identify the affected resource, explain the reason for the failure, and provide an actionable recovery path whenever one is known.** Collect independent preflight problems without following unsafe paths. The local report can contain full paths and ownership. Shareable Diagnostics uses redacted findings.
- **Security controls must be proportionate to the actual risk and must not unnecessarily obstruct normal installation, updates or scientific work.** Apply whole-root and deletion safeguards to destructive operations. Accept ordinary derived metadata that has no effect on path authority or package integrity.
- **Ordinary scientific package customization must be simple, discoverable and user-controlled.** Menu C opens a plain package list in the user's existing editor. The native manager still owns installed package state.
- **Scientific Python must remain robust against normal package ecosystem evolution. A new upstream package version must not, by itself, require a new installer release.** Use validated capabilities and explicit compatibility ranges. Let the platform's solver select versions and builds. An unsatisfiable plan preserves the existing environment.
- **Tested versions document compatibility evidence. They must not become mandatory version locks without a justified technical reason.** Preserve user constraints and keep package inventories for reproducing specific tests. Verify the supported Python ABI and scientific capabilities such as the Spyder kernel, Qt6 HighGUI and FFmpeg GPL encode/decode. The shared FFmpeg range covers 9.x. A snapshot of exact packages is an optional user choice.
- **Trust the native package manager to perform package management.** Pass direct requests and compatibility requirements to the native solver. Use its interactive plan and approval. Report installed package coverage through Quick Check and Validation.
- **Do not perform the same operation twice without a justified technical reason.** Reuse the installed package inventory within one operation when the prefix metadata boundary still matches. Recheck paths and ownership across native execution and other points where the selected target can change. Skip finalization when the package state, verified installer support and earlier Quick Check remain current.

### Progress and cancellation

**No long-running operation shall remain silent to the user.** Announce each long phase before starting it. Show measured work with its unit and denominator when known. For an indivisible phase, show its name and elapsed time periodically. Label native approval explicitly and let the package manager display its own transaction plan and progress. Publish phase outcomes and preserve completed work reports on cancellation. Keep updates infrequent enough to avoid significant I/O and avoid unsupported percentages or completion estimates.

| Component | Responsibility |
|---|---|
| Ubuntu Bash menu and host-Python installer | Configuration, layout, bootstrap, selected-prefix safety, CUDA policy, recovery, diagnostics, runtime checks and desktop integration |
| Windows PowerShell menu and installer | Equivalent installer duties, per-user Home/Safe setup, Windows long paths, profile and Spyder launcher integration |
| Shared schema and default configuration | Release requests, package and channel validation fixtures, graphical validation, scientific reporting and camera probes |
| Micromamba | Resolve, display and confirm the real package plan, download, cache, check, extract, link and unlink packages |
| Managed Conda | Same native package responsibilities when missing Micromamba CEP 46 support prevents a compatible CUDA solve |
| Maintainer tools | Source and distribution checksums, content audit, ZIP creation and independent regression testing |

The installed Science prefix is separate from the executable directory and the runtime launcher bundles. A root can contain several independent environments. The per-user `packages.txt` records ordinary direct requests. Installer settings retain channels and managed compatibility requests. The pre-existing JSON format is an input to automatic migration and to recovery snapshots. Config origins identify related installations and preserve migration evidence. Installed packages and dependency history belong to the selected package manager. Administrator operations on Windows are scoped to preparation and use paths and identity selected by the ordinary user's installer.

### Install and update

1. Select the executable, root and Science prefix. Check path ownership, conflicting processes, configuration and platform requirements. A newly placed Micromamba executable is checked against the trusted release metadata.
2. Review changes to known managed defaults separately. Ordinary omissions stay omitted. Construct the requested package specs and channel order, including the selected CPU/CUDA policy. Use read-only solves where needed to choose a compatible CUDA backend or version.
3. Invoke the selected native package manager in the interactive console. Its confirmation controls the plan it actually executes. If another solver or a revised plan is necessary, that tool displays and requests approval for its own plan.
4. Use the normal native package cache and install flow. The console displays the package manager's own progress. There is no installer-wide elapsed time limit on the executing package transaction.
5. Check native completion and the selected prefix, update launchers and other platform components, and run quick functional checks. Run **Validation** separately to exercise deeper database or payload checks and comprehensive functional tests.

Install/update passes the requested specs to the selected package manager and preserves independent user-installed packages. Normal native dependency changes still appear in the plan. Bootstrapping and source integrity checks remain distinct from native per-package integrity verification. The local immutable manifests cover shipped scripts, resources, schema, defaults and bootstrap metadata. They establish byte consistency with a trusted source copy. Active configuration and installation receipts remain editable and outside those manifests.

#### Native solve boundaries

| Operation | Native calls and installer responsibilities |
|---|---|
| Ordinary Install/update | One interactive package operation. A targeted Micromamba Update expresses bare package names as required MatchSpecs with the full valid build-number range. The solver handles versions, builds and dependency changes. |
| CUDA | A read-only native solve chooses a hardware-compatible runtime and determines whether the CEP 46 fallback is needed. The installer reads only the resulting CUDA architecture and runtime identities. Linux uses the selected series to request its host toolchain when needed. A second solve is justified when switching the solver or testing the verified driver minor-compatibility range. The actual solver displays its interactive plan and controls what is applied. |
| Explicit optional removal | A read-only solve checks the scope of the removal because removing a dependency can remove other requested packages. The user approves the actual native plan. |
| Quick Check, V and G | They check the installed environment and its functionality. V and G are explicit diagnostic and acceptance actions. |

The detected driver capability and GPU compute capabilities come from distinct NVIDIA queries. Micromamba virtual packages are queried again only if the detected driver capability requires a subprocess override. In the Update path, the package metadata boundary is checked after the CUDA forecast and after the native command. Changed package metadata is reread. Before skipping Linux finalization, verify the installed support and compare the current package and configuration fingerprints with those recorded at successful finalization. [Niobium timing and native call counts](testing.md#niobium-update-performance)

### Finalization and desktop integration

Windows holds the selected-root update lock while it finalizes package work. The callback reads Windows PowerShell's automatic `$PROFILE.CurrentUserAllHosts`. Solver MatchSpecs are held in `$solverSpecs`. The state records each finalization phase and the basename, line and exception type of a failure. A verified pending setup can run the same finalization callback from **R**. A fully current no-change Update skips finalization. A changed installer revision refreshes installed support.

The Windows .NET Desktop Known Folder supplies the shortcut directory. Windows PowerShell supplies the profile path. These integration paths accept the Windows Cloud Files family of reparse tags after checking ancestors and the leaf without following reparse objects. Symlinks, junctions and unrecognized tags fail the check. The installer publishes a verified shortcut by moving it into a vacant destination. Environment, cache and deletion paths retain the strict no-reparse policy. Extract downloaded Windows bundles to a local folder before running them. [Windows reparse tags](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-point-tags)

Ubuntu uses the existing GNOME and XDG Desktop integration. It records `packages_ready` before launcher and runtime setup and reports `finalization_pending` until those steps finish. An invalid ownership receipt reports the failing field and blocks ownership-dependent operations. Package-created shortcuts are disabled when linking through Micromamba. The known Spyder package's renamed menu descriptor is verified against the package record for purposes of explaining the upstream unlink warning. [Micromamba 2.10.0 unlink implementation](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/link.cpp)

### Validation

On Ubuntu, **V** and **G** use the same Micromamba `run` argument order with an absolute prefix Python and inherited streams. V reads the runtime and Spyder reports from a private workspace for each invocation. A completed report must agree with the child exit code. G inherits terminal input and saves its own current report after the worker finishes, fails or is interrupted. The POSIX supervisor forwards Ctrl+C to the private process group so it can clean up and save results. [RC6 startup and process verification](testing.md#094-rc6-verification)

Quick Check runs after installation. **V — Validation** checks package records, payload and runtime automatically. **G — Graphical validation** uses the selected Science interpreter and synthetic files in separate temporary processes. It records worker execution, automatic checks and user confirmations. Spyder runs with a private profile and browser tests use private browser profiles. OpenCV reports its OpenCL compile support, runtime availability and enable state in Diagnostics and Validation. The normal package activation hooks come from the installed packages. [Test levels and coverage](testing.md#test-levels)

The Windows **G** supervisor starts each Python worker behind a pipe gate and releases it after assigning it to a private Job Object. It observes Chromium-class windows owned by the job through launcher exit and normal window closure. Closing the job reaps its remaining processes. Linux starts each worker in a new process group and waits on the private browser process. Spyder sees only its own arguments before any Spyder import. The supervisor atomically replaces the report as results arrive and records the outcome of bounded workspace cleanup separately. [RC3 lifecycle and test evidence](testing.md#094-rc3-verification)

Linux **G** selects a supported default browser when one is configured. Browser workers inherit the desktop environment and use private profiles. Snap workers keep their files and profiles in a temporary directory the browser can read. The supervisor retains the documents through window closure and saves document creation, browser lifecycle and visual approval as separate observations. G prompts show whether they are waiting for window closure or user input. V retains its timed automatic progress.

Micromamba activates the target prefix when it runs package post-link scripts. The Linux Spyder activation hook skips user-profile preparation in that package context. Normal activation still validates ownership and prepares the selected profile. The installer updates the recognized previous hook before the native transaction and preserves foreign files. [Micromamba post-link environment](https://github.com/mamba-org/mamba/blob/2.10.0/libmamba/src/core/link.cpp#L602-L635)

**V** reads native package records and verifies installed bytes from the Windows installer host or Ubuntu host Python. Windows checks the leaf and its ancestors before each read. A bounded group of .NET readers shares immutable work for the current batch and combines results on the calling thread. Ubuntu keeps its streaming metadata and payload checks. The selected Science interpreter runs only the separate scientific and Spyder probes. Both platforms ship the same Spyder driver and record whether a desktop was available. Windows keeps existing diagnostic keys and adds `validation` and `spyder_desktop`. Ubuntu records the phase summary in `science-validation.json`. [Validation measures and report detail](testing.md#094-rc4-verification)

The private Windows Spyder regression uses Spyder's uncached kernel start path for the initial console and its replacement. This keeps the real startup, command execution, restart and window close checks while avoiding the synchronous shutdown of an unused prewarmed kernel. The override lives in the test child. [Windows desktop evidence](testing.md#094-rc5-verification)

### CUDA and Conda

Resolve packages independently for each platform. Windows and Ubuntu share the installer workflow, compatibility rules and validation standards. Their PyTorch, CUDA, NVCC and dependency versions follow the available conda-forge binaries, explicit requests and verified hardware on that platform. A qualified package combination on one platform establishes evidence for that platform. Keep future compatible updates available through the native solver.

The CUDA profile uses the NVIDIA driver, CUDA capability, compute capability of all visible supported GPUs and repository package metadata. It tests Micromamba first. An unmet CEP 46 `__cuda_arch` requirement can select the scoped Conda fallback if the official NVIDIA plugin reports compatible real hardware. A driver or architecture incompatibility remains a solver or policy error. The fallback runs in an installer-owned maintenance directory and operates on the same Science prefix through Conda's native commands.

A single installer coordinates package operations aimed at a given prefix. Close other package managers and Science processes before making package changes, including manual operations. Selection of another backend gives it a new native confirmation. Validation can account for the observed Conda record form where noarch `paths_data` contains archive paths while `files` lists installed paths. Normal Install/update leaves package-manager records in their original format. The fallback is removable through its managed lifecycle when native support is sufficient. [CUDA policy and compiler requirements](configuration.md#optional-pytorch)

Windows CUDA development validation starts after the PyTorch runtime check passes. It verifies the absolute Science NVCC and checks an already initialized x64 environment first. Otherwise, Microsoft `vswhere` enumerates installations and `vcvars64.bat` sets up each candidate in a child process. The probe checks the actual compiler, linker and SDK headers and libraries. It passes an explicit `-ccbin` to NVCC, places the selected prefix's CUDA libraries first and tries another installed toolset if the selected NVCC explicitly rejects the compiler version. This uses the installed toolkit's compatibility rules as package versions change.

The compiler environment, temporary binaries and JIT cache are scoped to validation. A private Job Object bounds subprocess lifetime. The existing **V** supervisor reports elapsed time while compiler commands run. The report adds the PyTorch runtime outcome and individual toolchain stages with versions and fixed error codes. Missing prerequisites produce **BLOCKED** development results and the remaining **V** phases continue. Compiler details with paths can appear in the local console. The shareable report carries only the classified reason and applicable process exit code. Linux keeps the prefix-local compiler policy. CUDA 12.9 uses the GCC 6–14 compatibility range and a sysroot compatible with the supported Ubuntu hosts. The package manager selects the available minor versions and builds. [Windows CUDA verification](testing.md#094-rc5-verification)

### Recovery and deletion

Install intent and selected-prefix ownership are recorded before the installer starts a fresh native operation. Recovery distinguishes interrupted creation, an existing environment interrupted during Update, pending installer finalization, unreadable metadata and unknown ownership. A recognized incomplete fresh prefix can be removed with confirmation and recreated. A sealed 0.9.3 fresh transaction and incomplete verification can identify a partially populated directory for an approved move aside. Its contents and historic evidence are retained. The receipt for this legacy case grants no recursive deletion authority. [Recovery procedures](package-recovery.md)

Selected-prefix removal, executable removal and whole-root removal have distinct checks and confirmations. Whole-root removal inventories contents and requires explicit approval for that precise directory. Status updates reuse the existing inventory and deletion loop. The approved plan determines which registry entries to remove. Previous transaction files can remain useful as diagnostic evidence. [Ubuntu removal](ubuntu-installation.md#configuration-and-maintenance) · [Windows removal](windows-installation.md#configuration-and-maintenance)

## Superseded 0.9.3 design

Both installers created their own frozen package plan and private package staging. They verified archive hashes, materialized local inputs and re-ran offline plans before and around the actual native transaction. The new design removes those parallel package responsibilities and keeps the checks around executable provenance, selected paths and downstream functionality. Review the [deletion log](deletion-log.md) and the [0.9.3 design at its final commit](https://github.com/kmiikki/scientific-python/blob/f8b56c849247aeec5e6b1982418e36fbc8b1ec75/docs/architecture.md).

## Planned verification

Native Windows 11 and Ubuntu 24.04 acceptance and qualification on the maintainer's Ubuntu 26.04 desktop are tracked in the [release checklist](release-checklist.md). Retiring Conda entirely depends on the selected Micromamba's real CEP 46 support and suitable installed-record interoperability. Package sets and toolchains continue to follow solver and hardware compatibility.
