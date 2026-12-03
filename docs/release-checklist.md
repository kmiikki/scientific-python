# Development and publication

GitHub's `main` tracks development. Work from the canonical checkout and its reviewed upstream base. Preserve user files, unrelated work and existing environment prefixes. Use isolated roots for installation and removal tests.

## Development checks

1. Confirm the same installer version in `linux/science-installer-release.json` and `windows/science-installer-release.json`.
2. Run the focused native package, recovery, configuration, layout, removal and CUDA policy regressions. Use generated test data and isolated state. Record which tests used a real package manager, a simulated child, portable PowerShell or a native system.
3. Review the diff, update the changelog and [deletion log](deletion-log.md), and check for unrelated files or local paths.
4. Regenerate the installer manifests, refresh the source manifest and run the audit and distribution tests. Run tests against the extracted candidate as appropriate.
5. Commit and, when authorized, push to `main`. Confirm that the advertised remote commit is the reviewed local commit. Tagging and publication are separately authorized after acceptance.

## Build and verify local ZIPs

Run from the audited source checkout. Replace the first path with a fresh output directory under the project.

```bash
output=/path/to/project/output
python3 -B tools/refresh_integrity.py
python3 -B tools/audit_release.py --refresh-source
python3 -B -m unittest discover -s tests -v
python3 -B tools/build_distributions.py "$output"
python3 -B tools/build_distributions.py "$output" --candidate rc1
```

The versioned installer archives are `scientific-python-v0.9.4-linux.zip` and `scientific-python-v0.9.4-windows.zip`. Each includes the selected installer and `shared/`. The complete `scientific-python-0.9.4-rc1.zip` also includes both platforms, the docs, regression tests and maintainer tools. Verify each archive and create a checksum alongside it.

```bash
(
  cd "$output" || exit 1
  for archive in scientific-python-v0.9.4-linux.zip scientific-python-v0.9.4-windows.zip scientific-python-0.9.4-rc1.zip; do
    unzip -t "$archive" || exit 1
    sha256sum "$archive" > "$archive.sha256" || exit 1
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
- Verify the launcher, Spyder's connected IPython kernel, Debugger, QtWebEngine Help, OpenCV HighGUI and FFmpeg encode/decode. Run **Diagnostics** and **Validation**. Use only synthetic input for the checks.
- Verify CPU or No PyTorch. Where suitable NVIDIA hardware is available, check the selected PyTorch CUDA build, synchronized GPU execution and NVCC. Check PTX or another JIT path separately. Record the driver, device capability and compiler or Windows SDK.
- On Windows, exercise Home and Safe, Unicode account/path cases supported by the installed tools, real NTFS rights and the Long Path UAC flow with a separate administrator. Verify that the generated command sets LongPathsEnabled and returns control to the original user's installer. Exercise a separate administrator account, record the root before and after elevation, and verify that a neighboring Safe environment remains accessible. Check OpenCL Status and Apply/repair with the qualified build and again with the package absent or on a different build. Time fresh installation with normal Windows security and indexing settings.
- On Ubuntu, verify desktop and application-menu launchers in the logged-in user session. Where the previously documented font issue is relevant, follow the controlled [Fontconfig procedure](package-recovery.md#spyder-text-layout-failure-after-a-linux-upgrade).

Use **PASS**, **FAIL**, **NOT TESTED**, **BLOCKED** or **MANUAL VERIFICATION REQUIRED** and name the tested environment and evidence. A solver run, portable PowerShell or a synthetic filesystem test does not qualify a native platform. See [testing](testing.md#094-development-verification) for the current results.
