# Installer deletion log

## 0.9.4 RC2 OpenCL workaround

Windows removed `patch-opencl.ps1`, both OpenCL menu actions and the `opencl/` activation, deactivation, helper and worker files. These files routed the older loader's batch activation through a private ASCII scratch location to handle OpenCL vendor paths in Windows shells.

The installed OpenCV 5.1 Qt6 build used for acceptance has OpenCL compiled out. RC2 restores the verified original hooks for the qualified legacy loader build and removes recognized installer leftovers. Migration uses atomic file replacement and keeps package records, cache links and package-manager dependencies. The immutable checksums in `opencl-approved.json` cover only legacy migration. [Testing and scope](testing.md#094-rc2-verification)

## 0.9.4 package workflow

| 0.9.3 implementation | 0.9.4 replacement |
|---|---|
| Frozen plan, separate package cache and approved archive staging | Native package plan and ordinary package-manager cache |
| Local channel, archive pre-extraction and repeated offline preflight | Direct native dependency resolution and execution |
| Duplicate archive hashes and final package payload audit on normal Update | Native package integrity checks and quick installation checks, with deeper checks in Validation |
| Post-approval synthetic timers and 30-minute Windows package deadline | Native download and transaction progress |
| Transaction journal and rewritten package records for ordinary Update recovery | Early selected-prefix ownership, Diagnostics and explicit native recovery or rebuild |
| Conditional pruning of packages outside the installer request set | Requested spec updates and explicitly approved native removal |

### Source files and tests

- Ubuntu removed `linux/science_transaction.py` (312 lines) and `linux/science_repair.py` (315 lines). Native execution and early ownership live in the existing installer and manager. The old archive-staging, progress-wrapper, record-repair, locked recovery and downgrade-review regressions were retired with those paths.
- Windows removed `windows/science-transaction.ps1` (471 lines), `windows/science-package-recovery.ps1` (290 lines) and `windows/science-package-progress.cs` (93 lines). Native execution, prefix ownership and recovery inspection live in the existing update helper and installer. Transaction-era Windows progress, callback, source and record-recovery tests were retired with those paths. The standalone Spyder launcher repair now validates the selected prefix and launcher paths independently of historical package plans.
- The shared `science_conda_bridge.py` retains tool isolation, virtual-package verification and native invocation. Its archive source reconciliation and private transaction construction have been removed.

The Windows performance incident is recorded in [the 0.9.3 timing report](windows-update-recovery-performance.md). The [0.9.3 source](https://github.com/kmiikki/scientific-python/tree/f8b56c849247aeec5e6b1982418e36fbc8b1ec75) preserves the superseded code, tests and evidence formats for maintainers who need to inspect historical installations.

Selected-prefix ownership, executable provenance and distribution integrity checks remain separate from native package confirmation. The installer retains CUDA policy and verified Conda fallback, the user configuration and its migration controls, platform launchers and compatibility fixes, and dedicated Diagnostics and Validation. Old recovery files can be treated as evidence independent of whether the current installer uses their format.
