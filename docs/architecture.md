# Implementation and safety model

## Source layout

| Directory | Purpose |
|---|---|
| `shared/` | Schema, default configuration, strict JSON helper and cross-platform fixtures |
| `windows/` | Windows PowerShell menu, preparation, bootstrap, transaction, launch and removal helpers |
| `linux/` | Bash menu and Python standard-library installer, transaction, safety and launcher helpers |
| `tests/` | Configuration regressions and isolated native Micromamba contract tests |
| `tools/` | Maintainer integrity regeneration and the existing bounded Bleach investigation helper |
| `docs/` | User guides, technical notes, tests and release checklist |

Original Windows V12-r2 and Linux V4-r5.2 reference installers, historical analysis, implementation reports and solver evidence are retained locally outside the public Git allowlist. Their contents are unchanged. The previous technical README is preserved locally as `reports/readme-v1.2.md`; this document and the configuration guide describe the current implementation.

## Configuration contract

Active schema-v1 JSON has exactly `SchemaVersion`, `Channels` and `ScientificPackages`. It is stored in the persistent per-user configuration directory. The shared default contains 45 requests, including six foundations and the explicit reporting packages ReportLab, pypdf and Jinja2. Windows adapts only the FFmpeg minimum from 9.0.2 to 9.0.1.

Python validation and Windows's .NET/PowerShell validation enforce the same fixture contract. `StrictJson.cs` provides duplicate-key and strict syntax checks before PowerShell object conversion; no installed scientific Python is needed on Windows. Named MatchSpecs are screened locally and fully interpreted by Micromamba.

Migration preserves user list changes and restrictions, saves original bytes and refuses uncertain origins. `science-config-origins.json` associates established configuration provenance with selected roots. It does not record package ownership or infer direct requests from transitive packages. See [migration rules](configuration.md#migration-rules).

## Integrity boundary

Each platform's `SHA256SUMS.txt` covers its scripts, resources, immutable `science-installer-release.json` and shared schema/default/helper. Runtime verification supports sibling `shared/` in a source extraction and a child `shared/` in installed support files. Entry points verify before loading mutable helpers. Editable active JSON, legacy backups and origin receipts are excluded from fixed manifests.

`tools/refresh_integrity.py` is a maintainer operation after reviewed source edits. Bootstrap metadata pins Micromamba 2.10.0. Source-level consistency is checked separately by `SOURCE-SHA256SUMS.txt`. `.gitattributes` disables automatic newline conversion so Windows and Linux Git checkouts retain the verified bytes. A trusted acquisition channel is still necessary; these files are not digital signatures.

## Windows approved-plan execution

The existing menu/bootstrap/layout/launcher/removal structure is retained. `science-update.ps1` performs the initial solve using configured channels and release policy; `science-transaction.ps1` seals and executes the approved package identities.

1. Read installed records, reject duplicates, validate the root/prefix and exclude active Science processes. Acquire an exclusive installer update lock.
2. Resolve before approval. Validate required requests, Python 3.14 ordinary GIL, Spyder 6.1.8, CPU Arrow, OpenCV 5.x Qt6 and FFmpeg 9.x GPL, including media no-downgrade floors. Protect direct, pinned and required packages. Eligible obsolete dependencies require separate approval.
3. Freeze the before/after universe, approved LINK/UNLINK records, target prefix, installed-metadata digest, active-configuration hash and executable hash. Show actions and bind approval to the serialized lock SHA256.
4. Copy a matching archive from the package cache, or download its approved HTTPS URL. Verify SHA256. Stage approved LINK archives in a private transaction directory; the normal package cache is a read source.
5. Generate an `@EXPLICIT` file with local file URLs and SHA256 fragments. Generate a local channel containing exactly the final approved records and a full exact-spec environment input. Seal these inputs.
6. Use Micromamba `create --download-only --offline --file …` to extract the approved archives into a private cache. Compare its reported identities.
7. For a new environment, use explicit `create`. An ordinary update uses `env update --prune --offline --file …`. Updates with separately approved dependency removals use `update --all` against the frozen local universe. Repairs must relink the same approved identities.
8. Run a native dry run and compare both LINK and UNLINK identities (name, version, build, subdir, SHA256) with the approved plan. Recheck lock, inputs, archives, configuration, binary and installed metadata before commit. Apply the narrowly approved legacy GTK hook guard immediately before native execution.
9. Commit the same frozen command offline, compare the reported event and installed final identities, restore original source/dependency metadata and validate the GTK cache. Never claim automatic rollback.

Micromamba 2.10.0's actual CLI was inspected and its operations exercised with inert noarch archives. A plain `@EXPLICIT` install does not produce the required UNLINK plan for a version/build replacement, so it is not used as a general update shortcut.

For the inherited missing GTK payload checks, a separate native explicit same-identity relink is solved/reviewed before the main update. The test verifies restoration of a missing file. This avoids relying on `--force-reinstall` to resolve remote installed-channel records from a new local channel. Repair changes to identities are rejected.

The phase-1/2 Windows execution gates are replaced by this checked path. Calling the lower-level executor without a matching approval digest is rejected. Unverifiable historical records stop safely. Unknown native behavior or a different transaction does not unlock a fallback.

## Ubuntu path

The existing V4-r5.2 implementation remains: guarded roots/ownership, process checks, approved frozen transactions, bootstrap receipts, package/media verification, managed launchers and narrowly scoped removal. Release preparation fixes the preflight display's positional assumption about media requests and updates development-version metadata. The Spyder follow-up also resolves file-loaded project dependencies explicitly relative to their bundle, without modifying global import paths; see the [startup fix](spyder-startup-fix.md).

Read-only review checked menu dispatch, JSON loading, immutable manifests, bootstrap verification, transaction identity checks, launcher creation and removal boundaries. Isolated tests cover the changed preview and existing configuration/safety boundaries. No production environment was altered to establish readiness.

The 0.9.3 Ubuntu integrity reader uses host Python. The journal gates subsequent package work and the repair module reconciles a verified completed event under the existing process and ownership guards. See [recovery architecture and rollback](package-recovery.md).

## Progress and removal boundaries

After package approval, Ubuntu and Windows start one monotonic clock for the entire package phase. Progress appears approximately every five seconds and distinguishes Micromamba from installer-side preparation, output processing and verification. The monitor stops on success or error. Ubuntu records progress lines in the installation log.

Ubuntu Science-only removal still checks the selected tree and approved launcher targets. Its preservation comparison records directory identities, neighboring environment entries, top-level cache entries and unmanaged root files, along with Bash settings metadata, the Micromamba hash and retained Conda registrations. Whole-directory removal uses its own approved snapshot and guards. See the [Ubuntu guide](ubuntu-installation.md#3--remove-science-environment) and [Windows guide](windows-installation.md#5--remove-science-environment).

## Release-default configuration additions

After initialization and migration, interactive installers offer missing requests by package identity and changed requests that exactly match a shipped historical default. Accepted candidates use guarded atomic replacement. Declined or non-interactive runs preserve the active JSON. Both runtime checkers load `shared/science_package_report.py` by file location for coverage reporting and selected import checks. The shared reporting probe runs PDF and HTML checks in an isolated child of the selected Python. Both reporting modules are covered by the immutable manifests and copied into installed support. See [release package upgrade safety](release-package-upgrade.md).

Micromamba remains the primary transaction backend. For a CUDA solve blocked by missing CEP 46 support, the installer provisions a pinned Conda distribution and NVIDIA plugin under the selected root. The bridge checks hardware before each fallback command, verifies Conda action rows against channel metadata and hands the normalized plan to the existing review and transaction journal. For an existing prefix, the fallback resolves and applies the approved final identities offline using the isolated local channel. An offline plan that differs from either approved action set stops before mutation. Fresh installs can link the complete approved archive set through Micromamba. Diagnostics reads only the lifecycle state and tool versions.

## Deferred work

No new Synchronize command, ownership engine, pending-retirement policy, automatic rollback or optional/GPU matrix is implemented. Configuration provenance and transaction locks do not imply those features.

## Upstream references

- [Micromamba user guide](https://mamba.readthedocs.io/en/stable/user_guide/micromamba.html).
- [Micromamba releases](https://github.com/mamba-org/micromamba-releases/releases), with the pinned binary identities in platform release metadata.
- [PowerShell 7.4.6 test runtime](https://github.com/PowerShell/PowerShell/releases/tag/v7.4.6); this runtime is not bundled.
