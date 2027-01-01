# DevStamp

Give your own source code a consistent developer identity and machine-readable license header without reimplementing language-specific comments.

DevStamp is an MIT-licensed Python CLI. It invokes the separately installed [REUSE](https://reuse.software/) CLI (GPL-3.0-or-later) as an external process; it does not bundle or import REUSE. Python 3.11 or later and Git are required.

## Install locally

```powershell
uv tool install 'reuse[charset-normalizer]==6.3.0'
uv tool install --from . devstamp
```

For development, use `task setup`, `task test`, `task lint`, `task dogfood` and `task build`.
The test task writes pytest-context diagnostics to `.artifacts/pytest-context.jsonl`.
Inspect a failing run with `uv run pytest-context first --file .artifacts/pytest-context.jsonl`.
The plugin is a development dependency only.
Set `DEVSTAMP_REUSE` to the full path of a separate REUSE executable if it is not on PATH.

## Example

Run in a Git repository containing source you own. Provide only identity details you want to make public. DevStamp detects the existing repository license.

```powershell
devstamp init --name "Example Developer" --email "dev@example.com" --github "github.com/example" --blog "https://example.com"
devstamp stamp src/main.py
devstamp check src/main.py
```

A Python file receives:

```python
# SPDX-FileCopyrightText: 2026 Example Developer <dev@example.com>
# SPDX-License-Identifier: MIT
# Example Developer
# github.com/example
# https://example.com
```

Email, GitHub/primary URL and blog are optional; the year defaults to the current calendar year. The generated template and identity are local to the repository. `init` will not overwrite them.

## One identity, many repositories

Set up your profile once, then initialize each repository:

```powershell
devstamp profile set --name "Example Developer" --github "github.com/example" --blog "https://example.com"
devstamp profile show
devstamp init
```

By default, init uses your saved profile; pass --name for a completely separate identity or supply --email, --github or --blog to override just that field locally. The profile itself stays unchanged.

The profile is stored in `%APPDATA%/devstamp/identity.toml` on Windows and `${XDG_CONFIG_HOME:-~/.config}/devstamp/identity.toml` on Linux/macOS. You can override its location with `DEVSTAMP_PROFILE`. `profile set --force` explicitly replaces the saved identity; existing repositories keep their own snapshot. No default license is set globally.

License detection runs offline: DevStamp matches the complete text of common licenses in root LICENSE, LICENCE or COPYING files against canonical SPDX fingerprints and checks explicit single-license declarations in pyproject.toml and package.json for consistency. If evidence is missing, unrecognized or conflicting, initialization stops without writing anything. Use `devstamp init --license MIT` only to explicitly select the actual license. This does not apply a license to the repository or change existing license files.

### Staged files

```powershell
git add src/main.py
devstamp stamp --staged --dry-run
devstamp stamp --staged
git diff
git add src/main.py
devstamp check --staged
```

The command selects eligible staged additions, changes and renames. It refuses partially staged files or files changed after staging before mutating anything, skips vendor/generated sources and non-source files, and does not stage its edits. The read-only check refuses a mismatch between index and working tree instead of checking the wrong contents. With no eligible staged files, both commands succeed. Review existing attribution before choosing a repo-wide check policy.

### Preview and interpret a batch

```powershell
devstamp stamp . --dry-run
devstamp stamp src/main.py src/util.py --dry-run
devstamp stamp --include-untracked new.py --dry-run
```

Choose paths or `--staged`. Preview uses the same template, selection, ownership and header checks as stamp. It never invokes REUSE, so it cannot predict executable or annotation failures. A partially staged source blocks the entire staged batch. Review the listed paths with `git diff` and `git diff --cached` before reconciling them.

| Finding | Stamp behavior | Strict check |
| --- | --- | --- |
| Missing | Preview says `would stamp`. A real run reports `stamped` after verification. | Fails |
| Matching | Leaves the existing header intact | Passes |
| Preserved | Leaves an existing notice or generation marker intact | Fails. Review ownership and scope. |
| Excluded | Skips a file discovered in a directory or staged selection | Skips |
| Error | Blocks the batch, including explicitly requested excluded paths | Fails |

### Use check in scripts

Choose `--json` or `--yaml` for the same machine-readable result. Add `--verbose` (`-v`) to
check or stamp to log the selection mode and counts to stderr. Normal output stays on stdout
for structured reports, including when the check fails.

```powershell
devstamp check --staged --yaml
devstamp stamp --staged --dry-run -v
$report = devstamp check --staged --json | ConvertFrom-Json
$report.outcome
$report.files | Where-Object status -eq 'preserved'
```

For a parsed check command, `--json` writes one object to stdout. For example, a staged file without a header produces

```json
{
  "outcome": "mismatch",
  "reason": "header_mismatch",
  "counts": {"matching": 0, "missing": 1, "preserved": 0, "excluded": 0, "error": 0},
  "files": [{"path": "src/main.py", "status": "missing", "reason": "missing_header"}]
}
```

Exit 0 covers `ok` (all eligible files match) and `empty` (no eligible staged files). Exit 1 covers `mismatch` and `error`. An error takes precedence over any header findings. Its reason is `repository_error`, `configuration_error`, `selection_failed` or `no_eligible_files` for an empty path selection. Cyclopts parsing errors exit 2 with human-readable diagnostics.

File paths use repository-relative forward slashes. An outside path is reported as `null`. File reasons distinguish `matching_header`, `missing_header`, `protected_notice`, `excluded_path`, `unsupported_source`, `unsafe_path`, `untracked`, `ignored`, `nested_repository`, `unreadable` and `partial_stage`. Counts describe files only. Repository and configuration errors have an empty file list. No identity fields or source lines are included.

## Safety and scope

- Explicit files or directories; directory expansion includes tracked, supported source files only. Use `--include-untracked` only for explicitly selected new source you own.
- Keeps existing copyright/SPDX notices rather than replacing or claiming anyone else's work. Vendor, generated, ignored untracked files, non-source files and symlinks/reparse points are not stamped.
- The Git index stays untouched. Review the working-tree diff before staging. `check` validates actual DevStamp header lines and does not write. Other valid ownership/licensing headers are intentionally skipped by stamp and may fail this personal-branding check.
- This is not a license migration utility or complete REUSE compliance verifier. Run REUSE lint for repository-wide license compliance. Review ownership of source before invoking stamp.
- No Git-history year calculation, automatic Git-hook installation, package metadata synchronization, automatic registry publishing or mandatory CI integration yet.

## License

MIT. REUSE is separately obtained and remains under its own licensing terms.
