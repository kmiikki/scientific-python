# Shared contract fixtures

`configuration-cases.json` applies small changes to the one shared default template; it is not another package profile or runtime default list. Both native validators use these same positive and negative cases.

`linux-legacy.json`, `windows-legacy.json` and `windows-legacy-release.ps1` are unmodified copies of the original reference configuration/package-definition inputs. They exist only to test migration. Runtime does not source or execute the legacy PowerShell file.

`approved-linux-records.json` contains the 42 direct records from the earlier `ubuntu2404-x86_64-seven.json` dry solve and the three reporting records from the historical Ubuntu 24.04 conda-forge dry solve. It tests the inherited no-removal policy without installing packages or repeating a solver matrix. It is not a package specification, lock file or ownership manifest for production.

`release-upgrade-cases.json` drives the same opt-in default-addition cases in Python and PowerShell, including identity matching, preserved constraints/channels, decline and non-interactive behavior. It does not define another runtime package list.
