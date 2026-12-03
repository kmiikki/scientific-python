# Development and publication

GitHub's `main` tracks development. Work from the canonical checkout and its reviewed upstream base. Preserve user files, unrelated work and existing environment prefixes. Use isolated roots for installation and removal tests.

## Continue development

The current candidate is 0.9.4 RC5. On Niobium, run `git pull --ff-only` on `main` and record `git log -1 --oneline` with the next test. RC5 starts from `25426d2ffee60b0f6b8fbfeee262561886a44ef0`. The checkout contains the candidate source, regression commands and sanitized evidence. [RC5 test outcomes and open checks](testing.md#094-rc5-verification)

Rebuild the three archives below and continue with native Ubuntu 24.04/26.04 installation and Update. Check the ownership receipt, Spyder's shortcut warning, GNOME/XDG launchers, **V**, **G** and Remove, plus relevant CUDA and Fontconfig cases. On Windows, confirm RC5 in the user's normal session and test a standalone Build Tools or no-toolchain installation when available. Review a new native CUDA plan only when an install or update is intended. Add sanitized outcomes to the existing testing document. Keep private logs, environments, caches and credentials out of the checkout. Wait for practical acceptance before tagging or creating a GitHub Release.

## Development checks

1. Confirm the same installer version in `linux/science-installer-release.json` and `windows/science-installer-release.json`.
2. Run the focused native package, recovery, configuration, layout, removal and CUDA policy regressions. Use generated test data and isolated state. Record which tests used a real package manager, a simulated child, portable PowerShell or a native system.
3. Review the diff, update the changelog and [deletion log](deletion-log.md), and check for unrelated files or local paths.
4. Regenerate the installer manifests, refresh the source manifest and run the audit and distribution tests. Run tests against the extracted candidate as appropriate.
5. Commit and, when authorized, push to `main`. Confirm that the advertised remote commit is the reviewed local commit. Tagging and publication are separately authorized after acceptance.

## Build and verify local ZIPs

Run from the updated Git checkout with Python 3, Bash, Git, Tar and GNU `sha256sum`. The build reads the committed source and manifests.

```bash
mkdir -p reports
output=$(mktemp -d "$PWD/reports/0.9.4-rc5.XXXXXX")
(
  set -e -o pipefail
  source_root=$(mktemp -d)
  trap 'rm -rf -- "$source_root"' EXIT
  git archive HEAD | tar -xf - -C "$source_root"
  cd "$source_root"
  python3 -B tools/audit_release.py
  python3 -B tools/build_distributions.py "$output"
  python3 -B tools/build_distributions.py "$output" --candidate rc5
)
```

The installer archives are `scientific-python-v0.9.4-linux.zip` and `scientific-python-v0.9.4-windows.zip`. Each includes the selected installer and `shared/`, including the automated Spyder desktop driver and Windows CUDA validation helper. The complete `scientific-python-0.9.4-rc5.zip` includes both installers, the docs, regression tests and maintainer tools. The builder writes a `.zip.sha256` alongside every archive. For a source change, run `python3 -B tools/refresh_integrity.py` and `python3 -B tools/audit_release.py --refresh-source` before committing and rebuilding.

```bash
(
  cd "$output" || exit 1
  for archive in scientific-python-v0.9.4-linux.zip scientific-python-v0.9.4-windows.zip scientific-python-0.9.4-rc5.zip; do
    python3 -B -m zipfile -t "$archive" || exit 1
    sha256sum -c "$archive.sha256" || exit 1
  done
)
```

Extract the complete candidate in a temporary directory, run `python3 -B tools/audit_release.py` from its extracted project root, and remove temporary work after verification. GitHub's **Code → Download ZIP** downloads the current default branch source with a different filename.

## Native acceptance checklist

Track Ubuntu 24.04 LTS, Ubuntu 26.04 LTS and Windows 11 / Windows PowerShell 5.1 separately. Use the same reviewed commit and checksum across runs.

- Complete a fresh installation with the accepted defaults, including ReportLab, pypdf and Jinja2. Run a small PDF and HTML example.
- Run a normal update and a no-change update on the same prefix. Verify that manually added packages and custom constraints survive. Review and decline a native plan, then repeat and approve. Add and remove an optional package.
- Keep a sentinel environment in the selected root. Test interrupted creation and Update in disposable targets, selected-prefix removal, executable protection and separately approved Total Remove.
- Verify the launcher and run **D — Diagnostics**, **V — Validation** and **G — Graphical validation**. Record the visible Spyder editor, IPython kernel, Debugger, QtWebEngine Help, Matplotlib, HighGUI, Plotly, PDF and HTML results. Check the FFmpeg encode/decode outcome in Validation. Use synthetic input throughout.
- Verify CPU or No PyTorch. Where suitable NVIDIA hardware is available, check the selected PyTorch CUDA build, synchronized GPU execution, native NVCC output and PTX JIT. Record the driver, device capability, compiler and Windows SDK where applicable. On Windows, run **V** from normal Windows PowerShell 5.1. Check that `where.exe cl` and persistent PATH retain their pre-test state. With an absent SDK or MSVC, check that PyTorch and the remaining validation pass while the CUDA development tests report **BLOCKED**.
- On Windows, exercise Home and Safe, Unicode account/path cases supported by the installed tools, real NTFS rights and the Long Path UAC flow with a separate administrator. Verify the generated LongPathsEnabled command returns control to the original user's installer. Verify the root before and after elevation and access to a neighboring Safe environment. Use the user's OneDrive-managed Documents and Desktop to check the hook, **L — Repair Spyder launchers** and a real shortcut launch. Check that the selected Science starts with stock activation and record the OpenCL fields. Approve an incomplete-legacy move only in a disposable test root. Time fresh installation with normal Windows security and indexing settings.
- On Ubuntu, verify GNOME and the Desktop shortcut in the logged-in user session. Review and record the ownership receipt phase and whether its executable path is absolute if the ownership error recurs. Confirm the results of an Update that changes the Spyder package. Where the previously documented font issue is relevant, follow the controlled [Fontconfig procedure](package-recovery.md#spyder-text-layout-failure-after-a-linux-upgrade).

Use **PASS**, **FAIL**, **SKIP**, **BLOCKED**, **NOT TESTED**, **INTERRUPTED** or **MANUAL VERIFICATION REQUIRED** and record the tested platform and evidence. Qualify each native desktop separately from solver, portable PowerShell and synthetic fixture results. [Current results](testing.md#094-rc5-verification)
