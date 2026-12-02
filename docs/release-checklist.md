# Development and publication

GitHub’s default branch, `main`, tracks the current development state. Work directly on local `main` and stage, review and commit in small, focused changes. Run relevant tests and preserve the installer’s transaction and ownership safety checks. Record known defects and pending platform acceptance.

## Unreleased reporting acceptance

1. Stage the implementation, tests, checksums and draft notes. The maintainer runs the staged installer and functional reporting checks on Niobium.
2. After Niobium acceptance and explicit maintainer authorization, commit and push to `main`. Verify the remote commit, both installer trees, shared files and manifests. Keep the status **Unreleased**.
3. On physical Windows 11, install from that GitHub source with Windows PowerShell 5.1. Verify Python 3.14, the three packages, functional PDF and HTML output and the platform regressions. Correct any failure and repeat the affected acceptance checks.
4. After physical Linux and Windows acceptance and explicit release authorization, record the actual results, finalize the notes, create the tag and publish the GitHub Release. Verify the published artifacts and their SHA-256 checksums.

The [reporting guide](scientific-reporting.md) gives the commands and the current verification scope.

## Development session

Begin in the canonical checkout on `main` with a fast-forward-only update.

```bash
git fetch origin
git pull --ff-only origin main
```

During development, stage selected files and review the staged diff. Commit locally once the changes form a coherent unit. Work in progress can remain staged or unstaged.

```bash
git add -- README.md docs/release-checklist.md
git diff --cached
git commit -m "Describe the changes"
```

At the end of the session, report the implementation, tests and commits queued for public `main`. Obtain explicit user approval before running `git push origin main`. Verify the remote commit after the push. GitHub repository settings changes also require explicit user approval.

GitHub’s **Code → Download ZIP** downloads `scientific-python-main.zip` from the current default branch.

## Versioned installer archives

From the verified source checkout on Ubuntu, run `python3 -B tools/build_distributions.py OUTPUT_DIRECTORY`. The builder checks both platform version declarations and the source and platform manifests. For 0.9.3 it produces `scientific-python-v0.9.3-linux.zip` and `scientific-python-v0.9.3-windows.zip`. Each archive contains its installer directory and the matching `shared/` directory. Unpack the whole archive before using the installer.

For an unpublished complete candidate, run `python3 -B tools/build_distributions.py OUTPUT_DIRECTORY --candidate rc1`. The output is `scientific-python-0.9.3-rc1.zip` with both platforms, shared resources, documentation, tests, manifests and maintenance tools. Verify its SHA-256 and audit the extracted copy before use.

The [0.9.2 acceptance record](testing.md#v092-ubuntu-2404-lts-acceptance) lists the verified Ubuntu 24.04 LTS results, including the progress test. [Native Windows 11 / PowerShell 5.1 acceptance](testing.md#windows-11-native-acceptance-pending) remains pending.

## Milestones

A version tag such as `v0.9.0` identifies an exact revision. Obtain separate explicit user approval before creating or pushing a release tag or creating, publishing, modifying, replacing or deleting a GitHub Release. Preserve published tags, artifacts and commit history.

For an approved milestone, record its commit, the tests and platforms verified, and known limitations. Build the release archive from that commit and verify its contents and SHA-256 checksum.
