# DevStamp

Give your own source code a consistent developer identity and machine-readable license header without reimplementing language-specific comments.

DevStamp is an MIT-licensed Python CLI. It invokes the separately installed [REUSE](https://reuse.software/) CLI (GPL-3.0-or-later) as an external process; it does not bundle or import REUSE. Python 3.11 or later and Git are required.

## Install locally

```powershell
uv tool install 'reuse[charset-normalizer]==6.3.0'
uv tool install --from . devstamp
```

For development: `task setup`, `task test`, `task lint`, `task dogfood`, `task build`.
Set `DEVSTAMP_REUSE` to the full path of a separate REUSE executable if it is not on PATH.

## Example

Run in a Git repository containing source you own. Supply the actual license and only identity details you want to make public.

```powershell
devstamp init --name "Example Developer" --email "dev@example.com" --github "github.com/example" --blog "https://example.com" --license MIT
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

## Safety and scope

- Explicit files or directories; directory expansion includes tracked, supported source files only. Use `--include-untracked` only for explicitly selected new source you own.
- Keeps existing copyright/SPDX notices rather than replacing or claiming anyone else's work. Vendor, generated, ignored untracked files, non-source files and symlinks/reparse points are not stamped.
- The Git index stays untouched. Review the working-tree diff before staging. `check` validates actual DevStamp header lines and does not write. Other valid ownership/licensing headers are intentionally skipped by stamp and may fail this personal-branding check.
- This is not a license migration utility or complete REUSE compliance verifier. Run REUSE lint for repository-wide license compliance. Review ownership of source before invoking stamp.
- No global identity, Git-history year calculation, staged-file hook, package metadata synchronization, automatic registry publishing or mandatory CI integration yet.

## License

MIT. REUSE is separately obtained and remains under its own licensing terms.
