"""Wrapper for the external REUSE CLI (version 6.3.0+).

REUSE is a separate GPL-licensed tool. We invoke it via subprocess only;
we never import, vendor, or auto-install it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


class ReuseNotFoundError(RuntimeError):
    """Raised when the REUSE CLI cannot be found."""


class ReuseError(RuntimeError):
    """Raised when the REUSE CLI exits with an error."""


def find_reuse_executable() -> str:
    """Locate the REUSE executable.

    Checks DEVSTAMP_REUSE environment variable first, then PATH.
    """
    override = os.environ.get("DEVSTAMP_REUSE")
    if override:
        if shutil.which(override):
            return override
        # Maybe it's a direct path
        if Path(override).exists():
            return override
        raise ReuseNotFoundError(
            f"DEVSTAMP_REUSE='{override}' not found. "
            "Set it to a valid REUSE executable path."
        )
    exe = shutil.which("reuse")
    if exe:
        return exe
    raise ReuseNotFoundError(
        "REUSE CLI not found on PATH. "
        "Install it with: uv tool install 'reuse[charset-normalizer]==6.3.0' "
        "or set DEVSTAMP_REUSE to the executable path."
    )


def annotate(
    paths: list[Path],
    *,
    license_spdx: str,
    copyright_holder: str,
    template_name: str,
    repo_root: Path,
    year: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `reuse annotate` on the given paths.

    Uses --skip-existing to preserve preexisting notices and a custom
    Jinja2 template from .reuse/templates/.
    """
    exe = find_reuse_executable()
    cmd = [
        exe,
        "--root",
        str(repo_root),
        "annotate",
        "--license",
        license_spdx,
        "--copyright",
        copyright_holder,
        "--template",
        template_name,
        "--skip-existing",
        "--skip-global",
    ]
    if year:
        cmd.extend(["--year", year])
    # Use relative paths from repo root
    rel_paths = []
    for p in paths:
        try:
            rel_paths.append(str(p.relative_to(repo_root)))
        except ValueError:
            rel_paths.append(str(p))
    cmd.append("--")
    cmd.extend(rel_paths)
    return subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def lint_file(path: Path, *, repo_root: Path) -> subprocess.CompletedProcess[str]:
    """Run `reuse lint-file` on a single file (read-only check)."""
    exe = find_reuse_executable()
    try:
        rel = str(path.relative_to(repo_root))
    except ValueError:
        rel = str(path)
    return subprocess.run(
        [exe, "--root", str(repo_root), "lint-file", "--", rel],
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def has_reuse_info(path: Path) -> bool:
    """Quick check: does the file already contain SPDX or copyright headers?

    Reads only the first few KB of the file.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            head = f.read(8192)
    except (OSError, UnicodeDecodeError):
        return False
    markers = (
        "SPDX-", "copyright", "licensed under", "license:", "all rights reserved",
        "(c)", "©", "auto-generated", "automatically generated", "do not edit",
    )
    return any(m.casefold() in head.casefold() for m in markers)
