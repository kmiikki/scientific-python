# Windows 11 installation

Scientific Python targets Windows 11 x64 and Windows PowerShell 5.1. Use a standard Windows user session. Keep `windows/` and `shared/` together and double-click **`windows/00-START-HERE.cmd`**. The launcher starts Windows PowerShell with a process-scoped execution-policy bypass. Windows preparation and configuration use the installer scripts and can run before the Science Python exists.

## Select and prepare a layout

Choose **1 — Install/update Scientific Python**. Confirm which root the installer detected or selected before making changes.

| Layout | Root | Installer Micromamba executable |
|---|---|---|
| Home | `%USERPROFILE%\micromamba` | `%LOCALAPPDATA%\micromamba\micromamba.exe` |
| Safe | Dedicated `C:\micromamba\u-<user-id>` | `<root>\bin\micromamba.exe` |

Both layouts use `<root>\envs\science`. Safe is useful when a native tool needs an ASCII path. The Windows launcher applies its PATH compatibility handling to the Spyder process tree. Preparation checks the layout, available permissions and Windows long-path support. Enabling long paths changes the machine policy and may require a separate UAC approval. The elevated command supplies the registry path, setting name and value explicitly. Safe layout preparation may also require elevation to grant the original user access to the selected directory. An existing shared Safe parent keeps its access rules. Long Path-only preparation for an already-writable layout changes only the machine setting. Continue in your original standard user session after either operation. Follow any restart instruction and enter option **1** again under that same account.

For an existing installation, retain its layout and validate the existing configuration. For legacy JSON without a package list, supply the matching old `science-release.ps1`. [Configuration migration](configuration.md#migration-rules)

## Install or update

To move an existing installation to 0.9.6, start the new installer in the original user's session and retain the existing Home or Safe layout. Installer support can be refreshed in place. The selected native package manager presents and confirms any package changes.

The installer checks the executable and selected prefix, reads the active configuration and offers any compatible release-default changes separately. A fresh install uses all 46 default requests, including h5py and structlog. Existing installations can accept missing data requests when Update offers them. Select **No PyTorch**, **PyTorch CPU** or **PyTorch NVIDIA CUDA** when prompted. Use **O — Configure optional packages and install/update** to change that profile later. Inside **O**, use the PyTorch removal action to review the explicit native package plan. The installer records the removed requests after confirming that the approved native removal completed. [PyTorch selection and CUDA requirements](configuration.md#optional-pytorch)

Read the native package manager's actual proposed changes before approving. Review versions, builds and removals. During installation, the package manager displays its native download and transaction progress using the normal package cache. Leave the console open until installer finalization and quick checks complete. Keep your usual Windows security and indexing settings. If an operation is interrupted, look at [recovery](package-recovery.md) before retrying.

### Optional CUDA development tools

Install, Update and PyTorch GPU calculation use the resolved binary packages. For CUDA code compilation, install a Visual Studio Build Tools release or a Community, Professional or Enterprise installation with **Desktop development with C++** (Build Tools workload `Microsoft.VisualStudio.Workload.VCTools`). Select the **MSVC C++ x64/x86 build tools** (`Microsoft.VisualStudio.Component.VC.Tools.x86.x64`), a toolset version supported by the selected NVCC, and an x64 Windows SDK. The Windows 11 SDK 10.0.26100.0 (`Microsoft.VisualStudio.Component.Windows11SDK.26100`) is an example of a tested SDK. For the tested CUDA 12.8 setup, VS 2022 offers the v14.44 x64/x86 toolset as `Microsoft.VisualStudio.Component.VC.14.44.17.14.x86.x64`. Check the guide for the installed CUDA release before choosing a compiler version. [Microsoft Build Tools components](https://learn.microsoft.com/en-us/visualstudio/install/workload-component-id-vs-build-tools?view=vs-2022) · [Microsoft downloads](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio) · [NVIDIA CUDA 12.8 Windows guide](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-installation-guide-microsoft-windows/index.html)

Run **V — Validation** from ordinary Windows PowerShell. **V** selects installed compiler components for the test. If it reports **BLOCKED**, the report identifies the missing CUDA development prerequisite and keeps PyTorch runtime results separate. Install or modify the Microsoft components only if you need CUDA compilation, then retry **V**. Standalone Build Tools are sufficient.

## Launch Spyder

Double-click **Scientific Python science - Spyder** on the desktop, or run `science-spyder.cmd` from a new terminal after PATH setup. Start the first IPython console and verify the interpreter is inside the selected Science prefix. Windows supplies the desktop location, including OneDrive-managed desktops. Use **L — Repair Spyder launchers** from your original user session if the shortcut is missing. [Launcher repair](launcher-repair-context.md)

## Configuration and maintenance

- **C — Configure scientific packages** shows or opens the editable list, usually `%LOCALAPPDATA%\ScientificPython\packages.txt`. [Editing requests and manual package management](configuration.md)
- **D — Diagnostics (redacted)** inspects the selected setup and includes OpenCV OpenCL status. **V — Validation** shows metadata, payload and runtime progress and opens a private automated Spyder window when available. Press Ctrl+C or Esc to preserve partial results and return to the menu. **G — Graphical validation** records your own inspection of the visible applications. [Testing and acceptance](testing.md)
- With **PyTorch NVIDIA CUDA**, watch the phase text during driver checks, dependency solving and verification of the isolated Conda tool. The native Science plan prompts for approval separately. Review every proposed version or build change. [CUDA configuration](configuration.md#cuda-and-cep-46)
- **R — Review or recover an interrupted installation** can finish a verified installation after a hook or launcher failure. It also reviews earlier interrupted package transactions. [Recovery guide](package-recovery.md)
- **2 — Remove Spyder user settings** handles the current user's Spyder settings.
- **U — USB Camera Test (optional)** tests DirectShow capture in a selected Science environment. [Camera testing](camera-testing.md)

### 3 — Remove Science environment

Close Spyder and other Science processes, and deactivate Science in other terminals. Verify the displayed `envs\science` path and confirm removal of that prefix and its managed shortcuts. The installer can remove an incomplete prefix with sufficient ownership evidence. The operation preserves other environments, Micromamba, its cache and the active per-user configuration.

### 4 — Remove Micromamba installed by Scientific Python

Verify the displayed executable and root. Executable removal requires recorded installer ownership and protection against shared use. Choose Science-only removal when your other environments need Micromamba.

### 5 — Total Remove

Read the full inventory and check the exact selected NTFS directory and its registration list. The operation covers all environments, cache archives and any user files inside that directory. The separately located Home executable is outside that target. For a non-default directory, type the displayed path exactly, then answer both explicit confirmations. The installer shows status while checking and deleting entries. Active use, unsafe directory links, conflicting ownership or unresolved access rights can block removal.

## Windows acceptance

Windows 11 native acceptance for 0.9.6 is pending. Use the GitHub download and run the functional checks from Windows PowerShell 5.1. Record the platform, package profile and observed results. The release checklist also tracks Home/Safe, UAC and NTFS variants as extended qualification. [Required checks](release-checklist.md#required-096-checks) · [Extended qualification](release-checklist.md#optional-extended-qualification) · [Windows 0.9.3 timing](windows-update-recovery-performance.md)
