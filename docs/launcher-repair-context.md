# Windows Spyder launcher repair

Use **L — Repair Spyder launchers** in `00-START-HERE.cmd` when the selected working environment's Spyder script, command or desktop shortcut needs attention. Close Spyder and its kernels and deactivate the environment first. The repair uses the current user's Windows Desktop Known Folder, including a OneDrive-managed Desktop. Confirm the selected paths in the same Windows account that will use Spyder.

Maintainers can inspect the same operation from the extracted source tree. Specify `Safe` instead of `Home` for that layout.

```powershell
.\windows\09-repair-launchers.ps1 -Mode Home
.\windows\09-repair-launchers.ps1 -Mode Home -Apply
```

The check displays the selected prefix and exact launcher paths. `-Apply` requires an interactive confirmation. The repair validates recorded installer ownership, Science Python and Spyder executables, Micromamba's release checksum and any existing desktop shortcut. It locks and rechecks the selected root before applying. A verified shortcut already targeting this layout can be reused. A conflicting shortcut remains in place for you to review.

## Maintainer notes

The repair reads the verified `Install-SpyderLauncher` function from the normal Windows installer. It supplies the verified source directory explicitly because evaluating the function's text does not retain the original script's `$PSScriptRoot`. Both entry points therefore use the same launcher generation and WScript code. Earlier transaction-era launcher evidence is available at [the 0.9.3 revision](https://github.com/kmiikki/scientific-python/blob/f8b56c849247aeec5e6b1982418e36fbc8b1ec75/docs/launcher-repair-context.md).

The [repair fixture](../tests/test_launcher_repair.ps1) runs the actual entry point with disposable paths and inert executables. Cases cover check-only, approval, repeat, empty or declined confirmation, noninteractive execution, ownership and executable mismatches, missing Spyder, an active Science session, changed input, a foreign shortcut and an active installer lock. PowerShell on Linux uses an inert WScript substitute. The same fixture on native Windows creates and validates a real `.lnk` in a disposable directory. The [native acceptance checklist](release-checklist.md#native-acceptance-checklist) also requires launching Spyder in the original user's desktop session.
