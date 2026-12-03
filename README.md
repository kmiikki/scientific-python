# Scientific Python Environment

Scientific Python Environment is a menu-driven frontend for Micromamba on Ubuntu and Windows. It sets up a user-owned scientific Python workspace with Spyder, IPython, JupyterLab, numerical libraries, image and video tools, and optional PyTorch. Micromamba resolves, displays, downloads and applies package changes using its normal cache. For a CUDA profile that needs CEP 46 support, a verified, isolated Conda tool can perform the same operation.

**0.9.4 RC5 development candidate.** Review the native package plan before approving it, including any downgrades and removals. Quick Check runs after installation. **V — Validation** checks package payloads, scientific runtime and the Spyder desktop. On Windows, **V** prepares the optional CUDA host compiler when present and reports development checks separately from PyTorch GPU runtime. **G — Graphical validation** records your visible checks. [Current results](docs/testing.md#094-rc5-verification)

[Ubuntu installation](docs/ubuntu-installation.md) · [Windows installation](docs/windows-installation.md) · [Package configuration and manual management](docs/configuration.md) · [Diagnostics and recovery](docs/package-recovery.md) · [Architecture](docs/architecture.md)

## Quick start

Download **Code → Download ZIP** from the project's GitHub page, or use a versioned installer ZIP. Keep the platform directory and its sibling `shared/` together. Start with a trusted source copy. The local SHA-256 manifests check consistency with that copy.

### Ubuntu 24.04 or 26.04 LTS (x86-64)

1. Open a terminal in the extracted folder as your normal user.
2. Run `bash linux/00-menu.sh`.
3. Choose **1 — Install/update Scientific Python**, select a layout and review the native package plan. A new Recommended installation uses `~/micromamba`. Choose **Existing** to reuse a root and executable.
4. Open **Scientific Python - Spyder** from the application menu or run `science-spyder` in a new terminal.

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
| Data analysis | pandas, Polars, Xarray, Statsmodels, PyArrow, HDF5 and NetCDF tools |
| Scientific reporting | ReportLab, pypdf, Jinja2, Matplotlib PDF and self-contained Plotly HTML |
| Visualization | Matplotlib, Seaborn, Plotly |
| Machine learning | scikit-learn, XGBoost, SHAP, Optuna |
| Images and video | OpenCV, scikit-image, Pillow, ImageIO, PyWavelets, FFmpeg |
| Interactive development and testing | Spyder, JupyterLab, IPython, Hypothesis |
| Files and instruments | openpyxl, XlsxWriter, pyserial, ExifRead, Shapely |

The [shared default configuration](shared/science-release.default.json) contains 45 direct requests. The foundation includes GIL-enabled Python 3.14, Spyder, OpenCV 5.1 or later with Qt6 and FFmpeg 9.x GPL. The supported version and build constraints are in the configuration. For PyTorch, select **No PyTorch**, **CPU** or **NVIDIA CUDA** on a fresh install or through **O — Configure optional packages and install/update**. See [CUDA compatibility](docs/configuration.md#optional-pytorch), [reporting examples](docs/scientific-reporting.md) and the optional [USB camera test](docs/camera-testing.md).

## Customize and maintain Science

Menu **Package configuration location** shows the active per-user `science-release.json`. Edit the package list to add a request or apply a version or build constraint. The installer can offer release-default changes separately and preserves your choices unless you approve a configuration change.

You can also use Micromamba directly to add or remove packages, or use the selected Science interpreter with pip for packages unavailable through your Conda channels. Close Science kernels before changing packages. Install/update keeps independent user-installed packages unless the native solver proposes a dependency change you approve. Deleting a request only changes future Install/update requests. To uninstall an installed optional package, select its removal where offered or use [the explicit native removal procedure](docs/configuration.md#manual-package-management).

Run **Diagnostics** after a failed or interrupted installation. **Remove Science environment** targets the selected prefix and its managed launchers, including a recognized interrupted fresh installation. Other environments can share the same executable and root. **Total Remove** is a separate, explicitly confirmed whole-directory operation. See the [recovery guide](docs/package-recovery.md) and [known limitations](docs/known-limitations.md).

## Development and license

See the [current handoff and build instructions](docs/release-checklist.md#continue-development) and [deletion log](docs/deletion-log.md). For an issue report, include the OS, Scientific Python version, failing step and redacted diagnostics. Review logs for private paths, credentials and project data before sharing.

Installer source code is licensed under the [MIT License](LICENSE). Downloaded tools and packages retain their own licenses. [Third-party notices](THIRD_PARTY_NOTICES.md)
