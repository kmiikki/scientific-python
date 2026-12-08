# Python isolation and data acceptance

An unactivated CPython can load its per-user site before its Conda environment's site-packages. A copy of NumPy from the user site can shadow an equally versioned managed copy. An external-only module can also become importable, and a user-site `.pth` file can execute during startup.

The installer owns two files inside the selected Science prefix. `pyvenv.cfg` sets `include-system-site-packages = false` so CPython disables the user site before processing it. Conda's `etc/conda/env_vars.d/scientific-python.json` supplies `PYTHONNOUSERSITE=1`, clears inherited `PYTHONHOME`, `PYTHONPATH` and `PYTHONUSERBASE`, and gives the environment's Jupyter data directory priority. Micromamba applies these values for activation and `run` and restores the caller's values on deactivation. The managed Spyder launcher clears the same Python inputs in its own process tree.

On Ubuntu, the managed Spyder launcher routes its local Science kernel through a prefix-scoped Micromamba shim. Spyder can merge the login shell's activation level into a desktop launch. The shim clears inherited Python isolation keys before a fresh Micromamba activation and preserves the policy during same-prefix reactivation. Other Micromamba invocations continue through the installed executable with their arguments and diagnostics intact.

Normal script directories, project-local imports and explicitly selected Jupyter kernels remain available. Direct invocation with a normal inherited environment disables the user site, including a custom `PYTHONUSERBASE`. Bare direct invocation still follows CPython's explicit `PYTHONPATH` and `PYTHONHOME` settings. Use `python -Es` for direct invocation with inherited Python settings. This ignores the Python environment variables while keeping script-local imports. Explicit path manipulation inside scripts, custom kernel specifications and installed prefix-local startup hooks remain under the user's control.

If Update reports a conflicting isolation variable or a foreign configuration file, inspect the named file in Science. Move or remove the conflict yourself after saving its contents, then rerun Update. The installer preserves foreign files and external packages and leaves other environments unchanged.

## Package and file-format policy

The 46 default requests include `h5py` and `structlog` from conda-forge, without new version pins. Accept the new default when offered or add it to `packages.txt`. Review the native package plan. When the only missing direct requests are `h5py` and/or `structlog`, the installer freezes the existing package identities during the additions. An incompatibility stops this operation for review. A pip exception requires a separate proposal and approval.

The Windows OpenCV 5.1 Qt6 package line selects an HDF5 1.14 runtime with the complete default set. The HDF5 2.2.0 scientific stack can solve in a separate Windows environment without that OpenCV variant. Linux accepts HDF5 2.2.0 with the default set. File compatibility depends on the features actually written. In earlier Windows acceptance, an HDF5 2.2.0 latest-format file produced a layout-version error with HDF5 1.14.6. A default-format file and a latest-format file must be tested separately with the recipient's runtime.

## Niobium local acceptance

From the checkout on Niobium, verify the local Linux ZIP and extract it to a new directory. In the installer, select the existing Micromamba root and executable and read the native plan before approving it.

```bash
archive_dir="$PWD/reports/0.9.6"
archive=scientific-python-v0.9.6-linux.zip
(cd "$archive_dir" && sha256sum -c "$archive.sha256") &&
bundle=$(mktemp -d /tmp/scientific-python-0.9.6.XXXXXXXX) &&
unzip -q "$archive_dir/$archive" -d "$bundle" &&
cd "$bundle/${archive%.zip}" &&
bash linux/00-menu.sh
```

Use **C** to inspect saved requests and verify the editor workflow. Use **1 — Install/update**, accept missing `h5py` or `structlog` requests if offered, and review the native package plan. Run **1** again to check that the isolation settings and requests remain current. Use **V — Validation** for payloads, Python, Spyder and the configured GPU. Use **G — Graphical validation** for visual confirmation, including Spyder, QtAgg, OpenCV HighGUI and Plotly. Close each test window and record its result. Exit the menu when done.

From that extracted directory, run the attached probe with the existing Niobium root and executable. Adjust those paths if the installer selected different ones. Omit `--torch` for a profile without PyTorch.

```bash
root="$HOME/.local/share/mamba"
mamba="$HOME/.local/bin/micromamba"
probe="$PWD/shared/science_python_acceptance.py"
"$mamba" run -r "$root" -n science python "$probe" --torch \
  --output "$archive_dir/niobium-micromamba-run.json"
"$root/envs/science/bin/python" -Es "$probe" --torch \
  --output "$archive_dir/niobium-direct-python.json"
```

After opening a new terminal, set the same root and executable variables, activate Science with `eval "$("$mamba" shell hook --shell bash --root-prefix "$root")"` and `micromamba activate science`, then follow the module-origin and kernel checks below. Repeat the launch and import checks after a system restart when convenient. Record the ZIP checksum and review the generated reports for local paths before sharing them.

## Owner acceptance

1. In a disposable or approved Science installation, use menu **1** to install or update. Review the package plan and verify the two direct requests. Repeat **1** and open a new terminal.
2. Verify the managed interpreter and imports from an activated shell and from `micromamba run -n science`. Run the following in the platform's activated Science shell, with the path adjusted to the extracted installer. Add `--torch` when PyTorch is selected.

   ```text
   python path/to/shared/science_python_acceptance.py --output science-acceptance.json
   ```

3. Run the same command with Science's absolute Python executable in a new terminal. Use `-Es` when inherited Python variables are present. Check the report for the real NumPy, h5py, Spyder and Jupyter origins, both HDF5 bounds and both HDF5 library versions.
4. Open Spyder once from the activated shell and once from its managed shortcut. In each IPython console and after restarting its kernel, run `import site, sys, numpy; print(site.ENABLE_USER_SITE, sys.prefix, numpy.__file__)`. Expect `False` and paths under Science. Run the same cell in the default Python 3 kernel of JupyterLab.
5. In a separate fixture terminal, set a harmless temporary `PYTHONPATH` and `PYTHONUSERBASE` before activation. Verify that a module found only there is unavailable in Science and that both original values are restored on deactivation. Keep the fixture separate from the real user site.
6. For cross-platform HDF5 exchange, give the Windows data acceptance command copies of Linux default-format and latest-format HDF5 samples using `-SampleHdf5`. Open the Windows samples with Linux h5py using read-only mode. Record the writer's and reader's HDF5 versions and any unsupported format. [Windows data acceptance](windows-hotfix-acceptance.md)

The JSON probe records external origins when it finds them. Review a local report before sharing. The test removes the synthetic files it creates.
