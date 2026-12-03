# Diagnostics and recovery

Close Spyder, kernels, activated shells and any running package manager before recovery. Select the same root and Science prefix you were using. Start with **D — Diagnostics**, which can report prefix ownership and metadata problems even when Science Python cannot start. Check the exact paths, package manager result and installation state. Keep relevant logs and backups while deciding how to proceed.

| Situation | What to do |
|---|---|
| Fresh installation stopped and the installer can identify its incomplete prefix | Open the recovery menu, inspect the target and use **Remove Science environment** when prompted or from the main menu. After confirming selected-prefix removal, run **Install/update** again. |
| Windows 0.9.3 verification stopped after approving a fresh installation and the prefix contains files | Use **R** to review moving it aside. The original directory is preserved under the same root. Use **1 — Install/update Scientific Python** after the move. |
| Update stopped in an existing environment and its metadata remains readable | Preserve the prefix. Inspect the reported changes and the native package history. Use the supported recovery action to review a native repair or rerun Install/update as directed, then run **Validation**. |
| Package work completed and installer finalization stopped | Use **R** to finish setup. Diagnostics identifies the Windows finalization stage and may include the file and line. On Ubuntu, `finalization_pending` identifies outstanding launcher and runtime setup. |
| Package database or installed payload is damaged | Preserve the prefix and backups. Read Diagnostics and native history. If the package manager cannot safely repair the prefix, restore a verified backup or build a fresh prefix with the saved configuration and manual requirements after an explicit recovery decision. |
| Working prefix contains manual changes | Keep using the environment. The solver can report genuine compatibility problems with future requests. See [manual package management](configuration.md#manual-package-management). |
| Prefix ownership is unknown or evidence conflicts | Confirm the selected paths and identify the original installer or owner. Do not remove the prefix without sufficient ownership evidence. Inspect any offered adoption separately from approval of package work. |

**R — Review or recover an interrupted installation** displays the state of the selected prefix. It offers native reinstallation if an interrupted Update has readable metadata. The native package manager displays its own plan and confirmation. **3 — Remove Science environment** targets prefixes with verified deletion ownership. Use **V — Validation** to inspect the repaired environment.

After a native manager starts applying changes, recovery uses the surviving package records, payload and verified backups. Resume pending setup with **R** when the installer verifies that the package operation completed. Use **L — Repair Spyder launchers** on Windows when the working environment needs only launcher repair.

## Inspecting 0.9.3 remnants

Earlier versions may leave `science-transaction-*` directories, approved plans, locked preflight and commit verification files, package-record backups, and temporary environments. An approved plan or preliminary verification file does not establish that the transaction completed. The 0.9.4 installer uses current ownership and prefix evidence for recovery. A missing historical `committed-plan.json` alone does not determine the current state.

On Windows, **R** checks that the saved user's preparation state binds the selected prefix to the SHA-256 of the approved plan. The plan must record a fresh create. For a partially populated prefix the transaction also needs a recorded incomplete commit verification. Review the exact destination and confirm the same-volume move. The path beginning with `.science-legacy-science-` retains all old files for inspection and manual package recovery.

Review listed remnants without modifying them first. Keep diagnostic records, active roots and backup evidence required for recovery. The recovery menus can offer cleanup of verified installer-owned working directories once the selected environment is ready. Windows preserves the old approved plan, archive channel and other recovery evidence. Ubuntu removes only verified disposable subdirectories inside its owned transaction tree. Review the exact targets and approve only after checking the current environment. The earlier Niobium recovery archive with an unexplained SHA-256 discrepancy stays unverified and is retained for separate investigation. See the [historical 0.9.3 recovery procedure](https://github.com/kmiikki/scientific-python/blob/f8b56c849247aeec5e6b1982418e36fbc8b1ec75/docs/package-recovery.md) for the formats used by that version.

## Rebuild or restore

If in-place recovery is unsafe, save the active JSON, the native history and any available package inventory from the selected prefix. Record manually installed Conda and pip requests where possible. Verify the backup and its restore target. For a known installer-owned prefix, use **Remove Science environment** only after you have explicitly decided to rebuild, then run Install/update and restore the saved manual requests. Validate the new Science environment before retiring the backup. Use the [Ubuntu](ubuntu-installation.md#configuration-and-maintenance) or [Windows](windows-installation.md#configuration-and-maintenance) selected-prefix removal instructions.

## Spyder text-layout failure after a Linux upgrade

The incident workstation retained its Science prefix across an Ubuntu 24.04 → 26.04 upgrade. Spyder's debugger pane contains U+23EF (⏯). Adding that character to an otherwise working Qt5 label triggered SIGSEGV in `FcCharSetHasChar` during `QFontEngineMulti::stringToCMap` and `QLabel::minimumSizeHint`. The process mapped Fontconfig 2.18.4, FreeType and HarfBuzz from the Science prefix. Ubuntu's Fontconfig was 2.17.1. The Qt offscreen reproduction used the same font libraries as the reported XCB stack and did not load Qt6.

A copied user Fontconfig cache reproduced the crash. Fresh caches and a copy of the prefix cache alone passed. Of 208 native user cache files, one cache for `/usr/share/fonts/woff/ebgaramond` was sufficient to reproduce the crash. All other 207 together passed. Science's fc-cat decoded both files. All eight records in the 1,720-byte native cache-12 file contained only the WOFF wrapper attribute, with no charset. The 24,104-byte replacement described the same eight fonts and included charset data in all eight records. The original producer could not be established. The OS upgrade changed several system font directories. The Spyder failure preceded the package update.

The Linux procedure selects the installed Qt and Fontconfig and requires a reproduced native failure. The operator can test suspect files individually. Use a user-owned regular cache leaf from the implicated directory. A read-only preview runs clean, suspect and replacement trials with isolated copies. It displays the loaded library, the selected path and both SHA-256 values. A healthy candidate returns without a change. Ordinary startup and validation collect evidence and leave cache repair to the operator.

```bash
prefix="$HOME/.local/share/mamba/envs/science"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/fontconfig"
# Filename on the incident workstation. Preview each candidate independently.
file="$cache/6fe8b0d39a161d19087fe931545dda13-le64.cache-12"
/usr/bin/python3 -EsB linux/science_fontconfig.py --prefix "$prefix" --cache-file "$file"
# Use the original SHA-256 printed by that preview after reviewing the target.
/usr/bin/python3 -EsB linux/science_fontconfig.py --prefix "$prefix" --cache-file "$file" --yes --expect-sha256 ORIGINAL_SHA256
```

For the same WOFF signature with an unknown filename, inspect the native user-cache leaves with the Science copy of fc-cat. This read-only filter lists candidates for the isolated preview. Missing charset data alone does not authorize applying a repair.

```bash
(
  ulimit -c 0
  for candidate in "$cache"/*.cache-*; do
    [ -f "$candidate" ] && [ ! -L "$candidate" ] || continue
    if "$prefix/bin/fc-cat" "$candidate" | awk '/fontwrapper=WOFF/ && !/charset=/ { found=1 } END { exit !found }'; then
      printf '%s\n' "$candidate"
    fi
  done
)
```

Application saves the original bytes and permissions under the user's Scientific Python state directory. It verifies the backup before atomically replacing the single selected leaf. Keep the printed backup path through desktop acceptance. To restore, run `/usr/bin/python3 -EsB linux/science_fontconfig.py --restore-backup BACKUP`, review the target and confirm. Restoration rejects an unexpected current digest. Keep a pre-0.9.3 backup if the earlier installer rebuilt multiple caches. Its restore command remains supported.

Use `SCIENCE_TEST_FONT_PREFIX="$prefix" python3 -B tests/test_font_cache_recovery.py` for the native regression on a Linux system with the EB Garamond WOFF fixture. A temporary Fontconfig scan rule creates wrapper-only records from the public system fonts and reproduces the character-set crash without user data. The test verifies preview, replacement, healthy recheck and byte-exact rollback. Other systems can run the four portable filesystem and approval tests.

From a graphical session, run `"$prefix/bin/python" -B tests/spyder_desktop_acceptance.py`. This opens a real Spyder window with a temporary profile, an isolated copy of the user's Fontconfig cache and synthetic Python input. The test verifies an actual IPython command, editor Run action and computed result, breakpoint/step/continue, a rendered Sphinx Help page inside QtWebEngine, a new kernel PID after restart and orderly window closure. Validate each installed desktop entry separately. Recheck acceptance after Update.
