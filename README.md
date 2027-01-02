# DevStamp

Give your own source code a consistent developer identity and machine-readable license header without reimplementing language-specific comments.

DevStamp is an MIT-licensed Python CLI. It invokes the separate [REUSE](https://reuse.software/) CLI (GPL-3.0-or-later) as an external process; it does not bundle or import REUSE. Python 3.11 or later and Git are required.

## Install

Install from PyPI using uv (recommended):

```powershell
uv tool install devstamp
```

Alternatively: `python -m pip install devstamp`. For automatic REUSE provisioning, install uv; otherwise install the separately pinned REUSE CLI as described below.

For contributors working from a local checkout:

```powershell
task install
```

`task install` refreshes the global executable from the current checkout, even
when the version number has not changed. Pull the desired Git revision first;
it does not switch branches or pull code. Without Task, run
`uv tool install --force --reinstall-package devstamp --from . devstamp`.

REUSE remains a separate pip-only requirement (`reuse[charset-normalizer]==6.3.0`);
DevStamp does not bundle or import it. An existing `reuse` executable on PATH is
preferred. Set `DEVSTAMP_REUSE` to the full path of another REUSE executable file
to override both PATH and uv; missing paths and directories are rejected.

With uv but no existing REUSE, the first executing `devstamp stamp` provisions the
pinned requirement through an isolated `uv tool run` environment. This uses uv's
cache rather than a global REUSE tool installation and may download on first use.
`init`, dry-run and `check` do not invoke REUSE.

For development, use `task setup`, `task test`, `task lint`, `task dogfood`,
`task dogfood:auto-reuse` and `task build`.
The test task writes pytest-context diagnostics to `.artifacts/pytest-context.jsonl`.
Inspect a failing run with `uv run pytest-context first --file .artifacts/pytest-context.jsonl`.
The plugin is a development dependency only.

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

Email, GitHub/primary URL and blog are optional; the year defaults to the current calendar year. The generated template (`.reuse/templates/devstamp.jinja2`) and identity (`.devstamp.yml`) are local to the repository. `init` will not overwrite them.

The repository identity is YAML:

```yaml
identity:
  name: Example Developer
  email: dev@example.com
license:
  spdx: MIT
```

Repository configuration is YAML only; existing `.devstamp.toml` files are not read.

## One identity, many repositories

Create your global YAML profile once, from your machine's Git configuration:

```powershell
devstamp init --global
devstamp profile show
# Once in each Git repository:
devstamp init
```

Global initialization reads Git's global (then system) user.name and user.email,
never a repository-local identity. It works outside repositories. Review the
identity before stamping: the name and email may appear in public source headers.
Optional profile links are disabled by default.

Edit `devstamp.yml` directly. Set the URL under `handles` and turn on the
corresponding boolean in `options` to include it in newly initialized repositories.

```yaml
identity:
  name: Example Developer
  email: dev@example.com
  url: null
handles:
  blog: null
  website: https://example.com
  linkedin: null
  pypi: null
  npm: null
  luarocks: null
  nuget: null
options:
  blog: false
  website: true
  linkedin: false
  pypi: false
  npm: false
  luarocks: false
  nuget: false
```

The example enables the website only; the generated profile starts with all
seven options off. Use full public profile URLs, not credentials. An enabled
option needs a nonempty URL. `identity.url` is the optional primary author
URL (e.g. GitHub), also empty by default.

Global profile paths use platformdirs (with Windows roaming config):

- Windows: `%APPDATA%/devstamp/devstamp.yml`
- Linux and macOS: `${XDG_CONFIG_HOME:-~/.config}/devstamp/devstamp.yml`

`DEVSTAMP_PROFILE` overrides the path. Only the canonical `devstamp.yml` is read:
legacy `identity.yml` and `identity.toml` profiles and older locations are not
read as fallbacks. A forceful global initialization explicitly
creates or replaces the current YAML profile.
Alternatively, `devstamp profile set --name "Example Developer" --github "github.com/example"`
writes an explicit profile rather than using Git.

For one explicitly named file, you can skip repository initialization:
```powershell
devstamp stamp src/main.py --dry-run
devstamp stamp src/main.py
devstamp check src/main.py
```
An existing valid repository configuration takes precedence. Otherwise, DevStamp
uses the saved global profile and detects the repository's license without
creating a local configuration or template. If the license cannot be detected,
initialize the repository with an explicit license. Directory, multiple-file,
whole-repo and staged selections still require `devstamp init`.
A malformed or unsafe local configuration is an error, never a reason to fall back.

Normal init uses the saved profile automatically, detects the repository license,
and snapshots only enabled links. Pass --name for a separate identity or
--email, --github or --blog for local overrides. Later global edits never
modify existing repository configs/templates or headers. No default license is
set globally.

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

The command selects eligible staged additions, changes and renames. It refuses partially staged files or files changed after staging before mutating anything, skips Jinja templates, vendor/generated sources and non-source files, and does not stage its edits. The read-only check refuses a mismatch between index and working tree instead of checking the wrong contents. With no eligible staged files, both commands succeed. Review existing attribution before choosing a repo-wide check policy.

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
| Excluded | Skips a file discovered in a directory or staged selection; also explicitly selected Jinja templates | Skips |
| Error | Blocks the batch, including explicitly requested excluded paths other than Jinja templates | Fails |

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

Exit 0 covers `ok` (all eligible files match) and `empty` (no eligible staged files or a batch containing only ignored Jinja/non-source files). Exit 1 covers `mismatch` and `error`. An error takes precedence over any header findings. Its reason is `repository_error`, `configuration_error`, `selection_failed` or `no_eligible_files` for an empty path selection. Cyclopts parsing errors exit 2 with human-readable diagnostics.

File paths use repository-relative forward slashes. An outside path is reported as `null`. File reasons distinguish `matching_header`, `missing_header`, `protected_notice`, `excluded_path`, `jinja_template`, `unsupported_source`, `unsafe_path`, `untracked`, `ignored`, `nested_repository`, `unreadable` and `partial_stage`. Counts describe files only. Repository and configuration errors have an empty file list. No identity fields or source lines are included.

## Safety and scope

- Explicit files or directories; directory expansion includes tracked, supported source files only. Use `--include-untracked` only for explicitly selected new source you own.
- Keeps existing copyright/SPDX notices rather than replacing or claiming anyone else's work. Vendor, generated, ignored untracked files, non-source files and symlinks/reparse points are not stamped.
- Files ending in `.jinja` (case-insensitive, including `main.py.jinja`) are always ignored by stamp, dry-run and check, even when explicitly named. A template-only batch succeeds without writing or invoking REUSE.
- The Git index stays untouched. Review the working-tree diff before staging. `check` validates actual DevStamp header lines and does not write. Other valid ownership/licensing headers are intentionally skipped by stamp and may fail this personal-branding check.
- This is not a license migration utility or complete REUSE compliance verifier. Run REUSE lint for repository-wide license compliance. Review ownership of source before invoking stamp.
- No Git-history year calculation, automatic Git-hook installation, package metadata synchronization, automatic registry publishing or mandatory CI integration yet.

## License

MIT. REUSE is separately obtained and remains under its own licensing terms.

## Repository workflow

Changes to the default branch go through pull requests. The required CI gate,
`required-ci`, runs on Windows and Linux and fails if any quality job
does not succeed. Use squash merging and enable auto-merge after the PR is ready:

```powershell
gh pr merge --auto --squash
```

No human approval is required for the solo-maintainer workflow. Direct pushes,
force pushes, and deletion of the default branch are blocked.
