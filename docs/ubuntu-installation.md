# Ubuntu installation

Scientific Python targets Ubuntu 24.04 LTS and 26.04 LTS on x86-64. Start the installer as your ordinary user in an interactive terminal. It uses Bash and Ubuntu's system Python. Desktop shortcuts require a supported desktop session.

## Start and select a layout

Keep the extracted `linux/` and `shared/` directories together and run:

```bash
bash linux/00-menu.sh
```

Choose **1 — Install/update Scientific Python**. Select the same root when updating an existing installation.

![Ubuntu installer layout selection with Recommended, XDG, Existing and Custom options](screenshots/ubuntu-installation-layout.png)

| Layout | Use |
|---|---|
| Recommended | `~/micromamba` for a new standard installation |
| XDG | Application data under `XDG_DATA_HOME`, normally `~/.local/share/mamba` |
| Existing | The selected existing Micromamba executable and root |
| Custom | A dedicated writable root you choose |

Review the displayed executable, root and `envs/science` prefix. Micromamba's root can also contain other environments. Bootstrap verifies the installer-provided executable against release metadata. A verified executable update, when offered, has its own confirmation.

## Install or update

To move an existing installation to 0.9.6, start the new installer and select the existing Micromamba root. Installer support can be refreshed in place. Micromamba proposes package changes through the normal Update flow and requests approval when changes are needed.

The installer reads or migrates the active package configuration. A clean default installation requests all 46 direct packages, including h5py, structlog, ReportLab, pypdf and Jinja2. If Update offers a missing h5py or structlog request, choose whether to add it before reviewing the native package plan. A configuration that cannot safely be associated with an older Science installation needs review before update. [Configuration and migration](configuration.md)

A fresh installation offers **No PyTorch**, **PyTorch CPU** and **PyTorch NVIDIA CUDA**. Choose **O — Configure optional packages and install/update** to change the selection later. Within **O**, use **R — Remove optional PyTorch packages** to review their native removal. If the solver would also remove another package, the installer stops and leaves the existing selection available for review. [PyTorch selection and CUDA compatibility](configuration.md#optional-pytorch)

Review and approve the package manager's actual plan in the console. It shows the package names and available version, build and source details. Review upgrades, downgrades and removals. Decline at its prompt to avoid applying the proposed work. Declining a fresh plan can leave an empty owned Science prefix. Use **R** or **3 — Remove Science environment** before starting over. Leave the terminal open while the package manager downloads, extracts and installs packages. It uses the normal cache and progress display. The installer then performs quick package and runtime checks and updates managed launchers.

Launch **Scientific Python - Spyder** from the application menu or run `science-spyder` in a new terminal. When the installer offers a desktop shortcut, follow the desktop's trust prompt. In the IPython console and after restarting its kernel, confirm that NumPy imports from the selected Science prefix and that the Python user site is disabled. [Python isolation checks](python-isolation.md)

## Configuration and maintenance

- **C — Configure scientific packages** shows or opens the editable list, usually `~/.config/scientific-python/packages.txt`. [Editing requests and manual package management](configuration.md)
- **I — Info** shows the detected setup. **D — Diagnostics** reports the installation state and OpenCV OpenCL support. **V — Validation** reports package and payload progress, runs scientific checks and opens a private automated Spyder window when a desktop is available. Ctrl+C preserves partial results in `<root>/science-validation.json`. **G — Graphical validation** records your observations from a desktop terminal. [Testing and acceptance](testing.md)
- Use **R — Review or recover an interrupted installation** or **Diagnostics** first after an interruption. Preserve old logs and backups while deciding how to proceed. [Recovery](package-recovery.md)
- **U — USB Camera Test (optional)** uses V4L2. Cameras are optional for installation. [Camera selection and preview](camera-testing.md)
- **2 — Remove Spyder settings** handles the user's Spyder settings separately.

![Ubuntu package configuration menu with options to show, edit or restore packages.txt](screenshots/ubuntu-package-menu.png)

The path in the screenshot is from a temporary demonstration profile.

### 3 — Remove Science environment

Close Spyder, kernels and other Science processes. Deactivate Science in any terminal using it. Verify the selected `envs/science` path and approve removal of that prefix and its managed launchers. This also handles a known installer-owned incomplete creation. Micromamba, its cache, neighboring environments and the per-user package configuration remain available.

### 4 — Remove Micromamba installed by Scientific Python

This action applies to a verified installer-owned executable in a supported layout. Verify the two displayed paths. The executable is protected when there is evidence of other environments or shared use. Use Science-only removal when the root or executable serves other environments.

### 5 — Total Remove

Read the entire inventory and verify the exact selected root and its registration list. The operation includes every environment, cache and file inside that directory, including files you created there. A non-default root requires you to enter its exact path. Proceed only if you intend to delete that directory and answer both explicit confirmations. The terminal prints elapsed time while work continues. Mounts, external links, active use, shared resources or uncertain ownership can block removal.

## Ubuntu acceptance

Niobium passed 0.9.6 owner acceptance on Ubuntu 26.04 LTS. Native Ubuntu 24.04 LTS acceptance remains pending. The [native checklist](release-checklist.md#native-acceptance-checklist) records the remaining work. For the separate Ubuntu Fontconfig issue and single-cache repair, see [Fontconfig recovery](package-recovery.md#spyder-text-layout-failure-after-a-linux-upgrade).
