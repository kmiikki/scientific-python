# Scientific Python Environment

Scientific Python Environment is a menu-driven frontend for Micromamba on Ubuntu and Windows. It sets up a user-owned scientific Python workspace with Spyder, IPython, JupyterLab, numerical libraries, image and video tools, and optional PyTorch. Micromamba resolves, displays, downloads and applies package changes using its normal cache. For a CUDA profile that needs CEP 46 support, a verified, isolated Conda tool can perform the same operation.

**The installer serves the user, not the other way around.** You own your environment and control its ordinary package requests. Scientific Python handles its installer metadata and leaves package decisions to the native manager.

**0.9.6 pending acceptance.** Niobium passed the local acceptance tests on Ubuntu 26.04 LTS. Native acceptance on Ubuntu 24.04 LTS and Windows 11 is pending. Review the native package plan before approving it, including any downgrades and removals. Quick Check runs after installation, package changes or installer support updates. **V — Validation** checks package payloads, scientific runtime and the Spyder desktop. On Windows, **V** prepares the optional CUDA host compiler when present and reports development checks separately from PyTorch GPU runtime. In **G — Graphical validation**, close each test window and record what you observed. Supported browsers open the synthetic examples in private profiles. [Current results](docs/testing.md#096-verification)

[Ubuntu installation](docs/ubuntu-installation.md) · [Windows installation](docs/windows-installation.md) · [Package configuration and manual management](docs/configuration.md) · [Diagnostics and recovery](docs/package-recovery.md) · [Architecture](docs/architecture.md)

## Quick start

On GitHub, choose **Code → Download ZIP** to get both installers, or use a platform installer ZIP with its matching SHA-256 file. Keep the selected platform directory and its sibling `shared/` together. The bundled manifests verify the installer files.

### Ubuntu 24.04 or 26.04 LTS (x86-64)

1. Open a terminal in the extracted folder as your normal user.
2. Run `bash linux/00-menu.sh`.
3. Choose **1 — Install/update Scientific Python**, select a layout and review the native package plan. A new Recommended installation uses `~/micromamba`. Choose **Existing** to reuse a root and executable.
4. Open **Scientific Python - Spyder** from the application menu or run `science-spyder` in a new terminal.

![Scientific Python 0.9.6 Ubuntu installer main menu](docs/screenshots/ubuntu-main-menu.png)

### Windows 11 (x64)

1. Extract the entire ZIP locally and double-click **`windows/00-START-HERE.cmd`**.
2. Choose **1 — Install/update Scientific Python** and confirm the Home or Safe layout. Continue under the same Windows account. Preparation may request administrator approval for a separate system change.
3. Review the native package plan and approve it in the console.
4. Open **Scientific Python science - Spyder** from the desktop shortcut, or run `science-spyder.cmd` from a new terminal after PATH setup.

The Home prefix is usually `%USERPROFILE%\micromamba\envs\science`. Safe uses a dedicated per-user directory under `C:\micromamba`. The [Windows guide](docs/windows-installation.md) explains preparation and layout selection.

## Included packages

| Work | Examples |
|---|---|
| Scientific computing | NumPy, SciPy, SymPy, Numba, Pint, uncertainties |
| Data analysis | pandas, Polars, Xarray, Statsmodels, PyArrow, h5py, HDF5 and NetCDF tools |
| Scientific reporting | ReportLab, pypdf, Jinja2, Matplotlib PDF and self-contained Plotly HTML |
| Visualization | Matplotlib, Seaborn, Plotly |
| Machine learning | scikit-learn, XGBoost, SHAP, Optuna |
| Images and video | OpenCV, scikit-image, Pillow, ImageIO, PyWavelets, FFmpeg |
| Interactive development and testing | Spyder, JupyterLab, IPython, Hypothesis, structlog |
| Files and instruments | openpyxl, XlsxWriter, pyserial, ExifRead, Shapely |

The [shared default configuration](shared/science-release.default.json) contains 46 direct requests. The foundation includes GIL-enabled Python 3.14, Spyder, OpenCV 5.1 or later with Qt6 and FFmpeg 9.x GPL. The supported version and build constraints are in the configuration. For PyTorch, select **No PyTorch**, **CPU** or **NVIDIA CUDA** on a fresh install or through **O — Configure optional packages and install/update**. See [CUDA compatibility](docs/configuration.md#optional-pytorch), [reporting examples](docs/scientific-reporting.md) and the optional [USB camera test](docs/camera-testing.md).

## Customize and maintain Science

Choose **C — Configure scientific packages** to see the absolute path and open `packages.txt` in your text editor. You can also edit it outside the installer.

| Platform | Editable file |
|---|---|
| Ubuntu | `$XDG_CONFIG_HOME/scientific-python/packages.txt`, usually `~/.config/scientific-python/packages.txt` |
| Windows | `%LOCALAPPDATA%\ScientificPython\packages.txt` |

1. To request a package, add one Conda request per line, such as `pandas>=2.2,<4`. Blank lines and lines beginning with `#` are ignored. Save and choose **1 — Install/update**.
2. To stop requesting a package, delete its line. This preserves the installed package and any dependents. Use **C → Restore default package list** if you want the ordinary release defaults back.
3. To uninstall an installed package, use `micromamba remove -r "<selected-micromamba-root>" -n science pandas` and review Micromamba's removal plan. Close Science kernels before applying package changes.

The installer handles Python and its ABI, Spyder and its kernel, OpenCV Qt6, FFmpeg GPL, the CPU Arrow selector, PyTorch and its CUDA toolchain separately. Use **O** for optional PyTorch. Update migrates saved ordinary requests automatically and preserves custom additions, omissions, channels and constraints. For ordinary package changes, edit `packages.txt`. Use conda-forge for dependencies. A pip exception requires separate review and approval. See [Python isolation](docs/python-isolation.md). [Configuration and package management](docs/configuration.md)

Run **Diagnostics** after a failed or interrupted installation. **Remove Science environment** targets the selected prefix and its managed launchers, including a recognized interrupted fresh installation. Other environments can share the same executable and root. **Total Remove** is a separate, explicitly confirmed whole-directory operation. See the [recovery guide](docs/package-recovery.md) and [known limitations](docs/known-limitations.md).

## Development and license

See the [current handoff and build instructions](docs/release-checklist.md#continue-development) and [deletion log](docs/deletion-log.md). For an issue report, include the OS, Scientific Python version, failing step and redacted diagnostics. Review logs for private paths, credentials and project data before sharing.

Installer source code is licensed under the [MIT License](LICENSE). Downloaded tools and packages retain their own licenses. [Third-party notices](THIRD_PARTY_NOTICES.md)
