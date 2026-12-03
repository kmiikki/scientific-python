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

The installer checks the executable and selected prefix, reads the active configuration and offers any compatible release-default changes separately. A fresh install uses the full accepted request list. Select **No PyTorch**, **PyTorch CPU** or **PyTorch NVIDIA CUDA** when prompted. Use **O — Configure optional packages and install/update** to change that profile later. Inside **O**, use the PyTorch removal action to review the explicit native package plan. The installer records the removed requests after confirming that the approved native removal completed. [PyTorch selection and CUDA requirements](configuration.md#optional-pytorch)

Read the native package manager's actual proposed changes before approving. Review versions, builds and removals. During installation, the package manager displays its native download and transaction progress using the normal package cache. Leave the console open until installer finalization and quick checks complete. Keep your usual Windows security and indexing settings. If an operation is interrupted, look at [recovery](package-recovery.md) before retrying.

## Launch Spyder

Double-click **Scientific Python science - Spyder** on the desktop, or run `science-spyder.cmd` from a new terminal after PATH setup. Start the first IPython console and verify the interpreter is inside the selected Science prefix. Check the activation and OpenCL patch status when testing Spyder or OpenCV. For missing or damaged shortcuts with a working prefix, see [standalone launcher repair](launcher-repair-context.md).

## Configuration and maintenance

- **Package configuration** is displayed in the menu. It usually resides at `%LOCALAPPDATA%\ScientificPython\science-release.json`. [Editing requests and manual package management](configuration.md)
- **D — Diagnostics (redacted)** inspects the selected setup. Review output before sharing. Run **V — Validation (full runtime and payload checks)** for separate deeper package or runtime testing. [Testing and acceptance](testing.md)
- **2 — Apply/repair the OpenCL patch** and **3 — Show OpenCL patch status** handle the Spyder/OpenCV activation patch. Check the selected environment and installed build before applying it. If the required OpenCV build is absent or has changed, read the reported status before attempting a repair.
- **R — Review recovery** reviews the selected installation state after an interruption. Follow the [recovery guide](package-recovery.md).
- **4 — Remove Spyder user settings** is an operation on the current user's Spyder settings.
- **U — USB Camera Test (optional)** tests DirectShow capture in a selected Science environment. [Camera testing](camera-testing.md)

### 5 — Remove Science environment

Close Spyder and other Science processes, and deactivate Science in other terminals. Verify the displayed `envs\science` path and confirm removal of that prefix and its managed shortcuts. The installer can remove an incomplete prefix with sufficient ownership evidence. The operation preserves other environments, Micromamba, its cache and the active per-user configuration.

### M — Remove Micromamba installed by Scientific Python

Verify the displayed executable and root. Executable removal requires recorded installer ownership and protection against shared use. Choose Science-only removal when your other environments need Micromamba.

### 6 — Total Remove

Read the full inventory and check the exact selected NTFS directory. The operation covers all environments, cache archives and any user files inside that directory. The separately located Home executable is outside that target. For a non-default directory, type the displayed path exactly, then answer both explicit confirmations. Active use, unsafe directory links, conflicting ownership or unresolved access rights can block removal.

## Windows acceptance

The Windows 11 installer needs native acceptance under Windows PowerShell 5.1, including Home/Safe, UAC, actual NTFS rights and launchers. See the [native checklist](release-checklist.md#native-acceptance-checklist). The earlier Windows timing failures and limits are documented separately. [Windows 0.9.3 timing](windows-update-recovery-performance.md)
