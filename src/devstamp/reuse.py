"""Wrapper for the external REUSE CLI (version 6.3.0+).

REUSE is a separate GPL-licensed tool. We invoke it via subprocess only;
we never import, vendor, or globally install it.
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


REUSE_REQUIREMENT = "reuse[charset-normalizer]==6.3.0"


def find_reuse_executable() -> list[str]:
    """Return the complete subprocess argv prefix for REUSE.

    Checks DEVSTAMP_REUSE environment variable first, then PATH, then uv.
    """
    override = os.environ.get("DEVSTAMP_REUSE")
    if override is not None:
        if override:
            if shutil.which(override):
                return [override]
            # Maybe it's a direct path to an executable file.
            if Path(override).is_file():
                return [override]
        raise ReuseNotFoundError(
            f"DEVSTAMP_REUSE='{override}' not found. "
            "Set it to a valid REUSE executable file."
        )
    exe = shutil.which("reuse")
    if exe:
        return [exe]
    uv = shutil.which("uv")
    if uv:
        return [
            uv,
            "--no-config",
            "tool",
            "run",
            "--isolated",
            "--from",
            REUSE_REQUIREMENT,
            "reuse",
        ]
    raise ReuseNotFoundError(
        "REUSE CLI not found on PATH and uv is not available. "
        "Install REUSE 6.3.0 or uv, or set DEVSTAMP_REUSE to a valid REUSE executable file."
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
    cmd = find_reuse_executable() + [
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
        shell=False,
    )


def lint_file(path: Path, *, repo_root: Path) -> subprocess.CompletedProcess[str]:
    """Run `reuse lint-file` on a single file (read-only check)."""
    try:
        rel = str(path.relative_to(repo_root))
    except ValueError:
        rel = str(path)
    cmd = find_reuse_executable() + [
        "--root",
        str(repo_root),
        "lint-file",
        "--",
        rel,
    ]
    return subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        shell=False,
    )


def has_reuse_info(source: str) -> bool:
    """Conservatively protect existing notices and generation markers."""
    head = source[:8192].casefold()
    markers = (
        "SPDX-", "copyright", "licensed under", "license:", "all rights reserved",
        "(c)", "©", "auto-generated", "automatically generated", "do not edit",
    )
    return any(m.casefold() in head for m in markers)
