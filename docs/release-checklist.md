# Development and publication

GitHub's `main` tracks development. Work from the canonical checkout and its reviewed upstream base. Preserve user files, unrelated work and existing environment prefixes. Use isolated roots for installation and removal tests.

## Continue development

The release version is **0.9.5**. Its accepted implementation is `3fdc5c2bd1c88da2a0f3e3c0a29cb38bd4dc09af`. Record the reviewed commit and archive SHA-256 before testing. [Niobium user acceptance and remaining checks](testing.md#095-verification)

Run the remaining tests from the extracted bundle on the target systems. Keep raw logs, user data and credentials outside public source. Commit and push verified release preparation before publication. Publish the annotated `v0.9.5` tag and the latest stable GitHub Release after the mandatory native checks are satisfied. Attach all three ZIPs and their checksums. Download and verify the published assets against the local SHA-256 values.

## Development checks

1. Confirm the same installer version in `linux/science-installer-release.json` and `windows/science-installer-release.json`.
2. Run the focused native package, recovery, configuration, layout, removal and CUDA policy regressions. Use generated test data and isolated state. Record which tests used a real package manager, a simulated child, portable PowerShell or a native system.
3. Check the README version and Current results link, the current testing section, this handoff and the changelog. Review the diff and the [deletion log](deletion-log.md). Check for unrelated files or local paths.
4. Regenerate the installer manifests, refresh the source manifest and run the audit and distribution tests, including from the extracted bundle.
5. Commit and, when authorized, push to `main`. Confirm that the advertised remote commit is the reviewed local commit. Check the recorded native acceptance before tagging and publishing.

## Build and verify local ZIPs

Run from the updated Git checkout with Python 3, Bash, Git, Tar and GNU `sha256sum`. The build reads the committed source and manifests.

```bash
mkdir -p reports
output=$(mktemp -d "$PWD/reports/0.9.5.XXXXXX")
(
  set -e -o pipefail
  source_root=$(mktemp -d)
  trap 'rm -rf -- "$source_root"' EXIT
  git archive HEAD | tar -xf - -C "$source_root"
  cd "$source_root"
  python3 -B tools/audit_release.py
  python3 -B tools/build_distributions.py "$output"
)
```

The installer archives are `scientific-python-v0.9.5-linux.zip` and `scientific-python-v0.9.5-windows.zip`. Each includes the selected installer and `shared/`, including the automated Spyder desktop driver and Windows CUDA validation helper. The complete `scientific-python-0.9.5.zip` includes both installers, the docs, regression tests and maintainer tools. The builder writes a `.zip.sha256` alongside every archive. Run the build twice from the same commit, compare the archives byte for byte and store the verified output in `reports/0.9.5/`. For a source change, run `python3 -B tools/refresh_integrity.py` and `python3 -B tools/audit_release.py --refresh-source` before committing and rebuilding.

```bash
(
  cd "$output" || exit 1
  for archive in scientific-python-v0.9.5-linux.zip scientific-python-v0.9.5-windows.zip scientific-python-0.9.5.zip; do
    python3 -B -m zipfile -t "$archive" || exit 1
    sha256sum -c "$archive.sha256" || exit 1
  done
)
```

Extract the complete release archive in a temporary directory, run `python3 -B tools/audit_release.py` from its extracted project root, and remove temporary work after verification. GitHub's **Code → Download ZIP** downloads the current default branch source with a different filename.

## Native acceptance checklist

Track Ubuntu 24.04 LTS, Ubuntu 26.04 LTS and Windows 11 / Windows PowerShell 5.1 separately. Use the same reviewed commit and checksum across runs.

The Niobium RC9 user results cover menu 1, menu 2, U, V, all 12 G visual checks and graphical cleanup for the accepted implementation. The following native checks remain open for publication. Keep the corresponding checklist entries below until their results are recorded.

| Scope | Remaining evidence |
|---|---|
| Windows 11 and Windows PowerShell 5.1 | Native G including browser contents, window isolation and cleanup. Complete outstanding fresh installation and update, Home/Safe, UAC, NTFS and launcher integration checks. Record CPU and CUDA scope on available test systems. |
| Ubuntu 24.04 LTS and Iridium | Native installation and update, GNOME launchers, V and G, and applicable recovery, removal and CUDA cases still open in the native checklist. |
| User-level C | Show and edit `packages.txt` from the real user session on the applicable platforms. Verify persistence and that Update preserves intentional package selection. |

- Complete a fresh installation with the accepted defaults, including ReportLab, pypdf and Jinja2. Run a small PDF and HTML example.
- Run a normal update and a no-change update on the same prefix. On Niobium, use normal Update and compare the native approval boundary with the RC8 evidence. Legacy 0664 lock migration is covered by the RC7 fixture and the user’s actual RC7 run. Exercise menu C and a change to an ordinary request. Verify that manually added packages and custom constraints survive. Review and decline a native plan, then repeat and approve. Add and remove an optional package.
- Keep a sentinel environment in the selected root. Test interrupted creation and Update in disposable targets, selected-prefix removal, executable protection and separately approved Total Remove.
- Verify the launcher and run **D — Diagnostics**, **V — Validation** and **G — Graphical validation**. Record the visible Spyder editor, IPython kernel, Debugger, QtWebEngine Help, Matplotlib, HighGUI, Plotly, PDF and HTML results. Check the FFmpeg encode/decode outcome in Validation. Use synthetic input throughout.
- In **G**, verify the rendered Plotly surface, PDF pages and HTML report with the installed browser. Rotate the surface, then close each private window. Wait at a confirmation prompt and check that the terminal remains quiet. Interrupt a separate run and verify that earlier answers and cleanup survive. On Ubuntu include the usual default browser and the installed Snap browser when available. On Windows check that a separate browser window stays open through the test.
- Verify CPU or No PyTorch. Where suitable NVIDIA hardware is available, check the selected PyTorch CUDA build, synchronized GPU execution, native NVCC output and PTX JIT. Record the driver, device capability, compiler and Windows SDK where applicable. On Windows, run **V** from normal Windows PowerShell 5.1. Check that `where.exe cl` and persistent PATH retain their pre-test state. With an absent SDK or MSVC, check that PyTorch and the remaining validation pass while the CUDA development tests report **BLOCKED**.
- On Windows, exercise Home and Safe, Unicode account/path cases supported by the installed tools, real NTFS rights and the Long Path UAC flow with a separate administrator. Verify the generated LongPathsEnabled command returns control to the original user's installer. Verify the root before and after elevation and access to a neighboring Safe environment. Use the user's OneDrive-managed Documents and Desktop to check the hook, **L — Repair Spyder launchers** and a real shortcut launch. Check that the selected Science starts with stock activation and record the OpenCL fields. Approve an incomplete-legacy move only in a disposable test root. Time fresh installation with normal Windows security and indexing settings.
- On Ubuntu, verify GNOME and the Desktop shortcut in the logged-in user session. Review and record the ownership receipt phase and whether its executable path is absolute if the ownership error recurs. Confirm the results of an Update that changes the Spyder package. Where the previously documented font issue is relevant, follow the controlled [Fontconfig procedure](package-recovery.md#spyder-text-layout-failure-after-a-linux-upgrade).

Use **PASS**, **FAIL**, **SKIP**, **BLOCKED**, **NOT TESTED**, **INTERRUPTED** or **MANUAL VERIFICATION REQUIRED** and record the tested platform and evidence. Qualify each native desktop separately from solver, portable PowerShell and synthetic fixture results. [Current results](testing.md#095-verification)
