# Development and publication

GitHub's `main` tracks development. Work from the canonical checkout and its reviewed upstream base. Preserve user files, unrelated work and existing environment prefixes. Use isolated roots for installation and removal tests.

## Continue development

The release version is **0.9.6**. Its status is **PENDING ACCEPTANCE**. Before testing, record the archive SHA-256 and the source manifest SHA-256 for a working-tree build or the reviewed commit for a committed build. [Niobium user acceptance and evidence review](testing.md#096-verification)

The [Niobium owner acceptance](testing.md#owner-acceptance-on-niobium-096) passed with the local 0.9.6 Linux ZIP. For Ubuntu 24.04 and Windows 11, download the reviewed source through **Code → Download ZIP** on GitHub and use the matching installer directory. If testing a platform installer ZIP, verify its accompanying checksum before extraction. Record the tested Git commit or archive checksum and the functional results. Keep raw logs, user data and credentials outside public source.

Fix any acceptance findings in the current development version, regenerate the affected manifests, rebuild and record the new archive checksums. Repeat the affected checks against those builds. After required acceptance and final publication approval, publish the annotated `v0.9.6` tag and the stable GitHub Release. Attach the standard ZIPs and checksums, then verify the downloaded assets against the reviewed local builds.

## Release acceptance policy

| Release status | Meaning |
|---|---|
| IN DEVELOPMENT | Implementation work remains. |
| PENDING ACCEPTANCE | Implementation and release preparation are complete. Required practical evidence remains outstanding. |
| READY FOR RELEASE | Required acceptance criteria are satisfied. |
| PUBLISHED | The stable release is public. |
| BLOCKED | A concrete technical, security, integrity or other substantive issue prevents release. |

Use **FAIL** for an observed failure and record its impact. Check the actual environment and prerequisites before classifying a failed check as a software defect. Use **NOT TESTED** for an unrun check and **MANUAL VERIFICATION REQUIRED** where an operator still needs to confirm a result. **SKIP** records a deliberate omission or inapplicable case. An individual validation operation can report **BLOCKED** if a prerequisite is unavailable. Assess whether that prerequisite is essential to the release decision and record the reason. A pending required manual check keeps the release **PENDING ACCEPTANCE**. Optional extended qualification remains separately recorded.

1. **Release acceptance** covers representative normal installation and updates, core science functions, supported desktops, Spyder, graphical validation, relevant platform-specific paths and distribution integrity. Focus practical checks on changes and gaps since the accepted implementation.
2. **Regression testing** covers changed components and their interfaces. Reuse tested results for unchanged paths with equivalent dependencies, platform and hardware assumptions. Choose existing automated tests, native package-manager tests or targeted platform checks according to the regression risk.
3. **Extended qualification** covers broader configurations, hardware and failure modes. Require a targeted part of it before publication if the relevant path changed materially, evidence is insufficient for a critical supported workflow, a concrete regression risk is identified, or a security, integrity or destructive-operation change needs it.

Version numbers label the evidence. Keep its original version, date, system, tested scope and result. Judge applicability by the actual source changes, dependencies, operating system, hardware and execution path. Record inherited evidence separately from direct acceptance of the current artifact. A version-only refresh calls for a targeted transition check. The installer serves the user, and release engineering follows the same principle.

## Development checks

1. Confirm the same installer version in `linux/science-installer-release.json` and `windows/science-installer-release.json`.
2. Select regressions for affected paths. Use generated test data and isolated state. Record which tests used a real package manager, a simulated child, portable PowerShell or a native system.
3. Check the README version and Current results link, the current testing section, this handoff and the changelog. Review the diff and the [deletion log](deletion-log.md). Check for unrelated files or local paths.
4. Regenerate the installer manifests, refresh the source manifest and run the audit and distribution tests, including from the extracted bundle.
5. Commit and, when authorized, push to `main`. Confirm that the advertised remote commit is the reviewed local commit. Compare the acceptance record against the required checks and obtain final approval before tagging and publishing.

## Build and verify local ZIPs

Run from the canonical checkout with Python 3, Bash and GNU `sha256sum`. The builder audits the current public files and manifests, including reviewed working-tree changes for local acceptance. For final publication, build from the reviewed committed snapshot.

```bash
output=$(mktemp -d /tmp/scientific-python-0.9.6.XXXXXXXX)
python3 -B tools/audit_release.py &&
python3 -B tools/build_distributions.py "$output"
```

The installer archives are `scientific-python-v0.9.6-linux.zip` and `scientific-python-v0.9.6-windows.zip`. Each includes the selected installer and `shared/`. The builder also generates the complete `scientific-python-0.9.6.zip` with both installers, docs, tests and maintainer tools. It writes a `.zip.sha256` beside each archive. Build twice from identical source, compare the archives byte for byte and save the verified deliverables in `reports/0.9.6/`. After changing source, run `python3 -B tools/refresh_integrity.py` and `python3 -B tools/audit_release.py --refresh-source` before rebuilding.

```bash
(
  cd "$output" || exit 1
  for archive in scientific-python-v0.9.6-linux.zip scientific-python-v0.9.6-windows.zip scientific-python-0.9.6.zip; do
    python3 -B -m zipfile -t "$archive" || exit 1
    sha256sum -c "$archive.sha256" || exit 1
  done
)
```

Extract the complete release archive in a temporary directory, run `python3 -B tools/audit_release.py` from its extracted project root, and remove temporary work after verification. GitHub's **Code → Download ZIP** downloads the current default branch source with a different filename.

## Native acceptance checklist

Use the reviewed working-tree or committed source and matching archive checksum. Record the actual platform, package profile, outcomes and applicable assumptions. The Niobium column describes the scope of the completed owner acceptance. Open checks remain **NOT TESTED** for the selected 0.9.6 artifacts or **MANUAL VERIFICATION REQUIRED** where operator confirmation is outstanding. [Current results](testing.md#096-verification)

| Test | Niobium (Ubuntu 26.04.1, NVIDIA) | Iridium (Ubuntu) | Ubuntu 24.04 work system | HP Pro Mini (Windows 11, CPU) | HP Z (Windows 11, NVIDIA) |
|---|---|---|---|---|---|
| **1** Install/update | Required existing Update with **C** | Earlier Linux Update passed; repeat for a distinct Update issue | One representative fresh install | Required existing CPU Update with **C** | Required existing CUDA Update |
| **V** | Run current validation | Required on the system with the earlier launch failure | Required after install | Required after Update | Required after Update, including CUDA, NVCC and PTX JIT |
| **G** | Confirm visible checks in current bundle | Targeted Spyder and Plotly | Required on the 24.04 desktop | One representative native Windows run | Use representative Windows G evidence; repeat for a distinct browser, Qt or display issue |
| **U** | Optional if using a camera | Optional where a camera is applicable | Optional where a camera is applicable | Optional where a camera is applicable | Optional where a camera is applicable |
| **C** | Required real editor workflow | Use representative Linux evidence | Use representative Linux evidence | Required real editor workflow | Use representative Windows evidence |
| Ordinary Spyder use | Verify both launch paths and the IPython restart | Targeted G and V | Verify the managed launcher and attached IPython kernel once | Verify the managed launcher and attached IPython kernel once | Prior desktop and launcher evidence; V covers the affected desktop path |
| CUDA runtime, NVCC and PTX JIT | Check GPU runtime, NVCC and PTX JIT through **V** | Check through V if this installation uses CUDA | Check through V if this installation uses CUDA | Not applicable | Check through V |

### Required 0.9.6 checks

On Ubuntu, run `bash linux/00-menu.sh`. On Windows, use `windows\00-START-HERE.cmd` in the ordinary Windows PowerShell 5.1 user session. For an existing installation select its current root and layout. Prefer disposable configurations and prefixes wherever feasible. Review native plans and decline unwanted transactions. A normal native no-change Update that completes in the existing prefix is valid transition evidence. When an approved change is needed for evidence, use an isolated test prefix. Use synthetic content for the graphical checks. Verify visible content and successful cleanup in G, and record any optional unavailable case separately.

| System | Menu action and expected result | Why this is required and existing evidence | User interaction |
|---|---|---|---|
| Niobium | **C → 1, 2**, then main menu **1** and restore the intended list as described below. The edit persists, existing constraints carry through, and 0.9.6 can use the existing prefix. | The owner reported PASS for the required Niobium checks on 0.9.6 after the Spyder launcher correction. The isolated transition and the installed launcher regression also passed. | Open the editor, review the plan and restore the list. |
| Iridium | **V**, then **G** for Spyder and Plotly. V starts the correct Science interpreter and completes. Both selected G cases start, display content, close and leave successful cleanup. Record only the selected visual results. | Earlier V and G runs failed to start on Iridium. The corrected wrapper passed development validation on Niobium. This checks the formerly affected installation and its desktop/browser. | Select the cases, inspect the windows and submit the selected confirmations. |
| Ubuntu 24.04 work system | **1** with the standard fresh defaults in a disposable root and user configuration, then **V** and **G**. Confirm that the default reporting packages work, the managed Spyder launcher opens the selected IPython kernel, and the 24.04 V and G finish with usable results and clean test workspaces. | Native 24.04 fresh installs and launcher use passed in 0.9.2. The installer subsequently moved to native transactions and changed initial package-list handling. Niobium covers the later Ubuntu desktop and the existing-prefix Update. One 24.04 session covers the remaining first-run and desktop gap. | Select the disposable root, review and approve the plan, and confirm the visible results. |
| HP Pro Mini | **C → 1, 2**, then main menu **1**, **V** and **G** on the CPU profile. The edit reaches Update, Quick Check and V succeed, the managed Spyder launcher opens a working IPython kernel, and G renders Plotly, PDF and HTML with orderly close and cleanup. Check that an unrelated browser window remains open and the terminal stays quiet at a confirmation prompt. | Earlier native Windows runs passed CPU V, ordinary Spyder, a no-change Update and G. The 0.9.6 PowerShell fixtures cover scripted paths. This one session covers the changed Windows user and graphical paths. | Use the real editor, review the plan, open the launcher and confirm G. Restore the intended list. |
| HP Z | **1** on the existing CUDA profile, then **V** in ordinary PowerShell 5.1. Update reaches the native plan or completes with no changes. V reports synchronized GPU calculation, native NVCC and PTX JIT for the tested driver and toolchain. Record any unavailable prerequisite and its operation status. | Earlier native Windows CUDA validation passed automatic compiler initialization, NVCC and PTX JIT. A current integration run covers the Update and validation interaction. | Review the native plan and record V. V runs the CUDA probes itself. |

Use **C → 1** to display the active `packages.txt`. Save an exact copy of the intended list for restoration, or use disposable settings. Use **C → 2** to open the ordinary editor. Change one ordinary request while preserving other user-defined constraints. For an existing prefix, a temporary constraint matching the version of an already-installed ordinary package keeps the check focused. Reopen **C → 1** to verify persistence, then run **1** and check the effective request in the native plan or the expected no-change outcome. If an explicit package action is needed to verify the edit, use a disposable prefix and inspect the corresponding plan. Restore the original list or the user's intended selection, then reopen C to verify it. Use the saved list for restoration since **C → 3** restores the shipped defaults.

### Optional extended qualification

Record an unrun extended case as **NOT TESTED**. The release acceptance policy determines when a change warrants adding a targeted case to the required checks.

- Windows fresh setup beyond the earlier representative native default install evidence, or alternate Home/Safe layouts. Repeat only the relevant case if first-run behavior or layout assumptions change. Windows preparation code and the regular native create path carried forward. The 0.9.6 first-run configuration fixture and the required Windows C/Update cover the changed shared initializer.
- Unicode accounts and paths, exceptional NTFS permissions, UAC with a separate administrator, OneDrive-managed Desktop and Documents, launcher repair and launch from synchronized locations. Retain the earlier OneDrive, NTFS and UAC evidence within its original scope. Revisit affected scenarios when path, permissions or integration code changes materially.
- Recovery, legacy metadata migration, interrupted install/update, optional package add/remove, Science-only and Total Remove, and executable protection. Use disposable roots with a sentinel sibling environment. Historical and regression evidence remains useful. Choose targeted native cases for a specific safety, migration or destructive-operation risk.
- USB camera capture on additional hardware, unusual GPU or driver combinations, missing SDK or compiler, and alternate compiler editions. Record hardware, driver, native report and unavailable prerequisites when applicable. Retest the affected CUDA operation through V.
- Additional graphical or cancellation runs, alternative browsers, the Ubuntu desktop shortcut and the historical Fontconfig case when the affected environment is present. Use [Fontconfig recovery procedures](package-recovery.md#spyder-text-layout-failure-after-a-linux-upgrade) only for the matching failure. Timing a native fresh install with ordinary security and indexing settings remains useful qualification evidence.
