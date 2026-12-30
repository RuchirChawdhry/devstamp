"""Shared fixtures for devstamp tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


@pytest.fixture()
def git_repo(tmp_path: Path) -> Path:
    """Create a temporary Git repository."""
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    return tmp_path


@pytest.fixture()
def tracked_file(git_repo: Path) -> Path:
    """Create and Git-track a Python file."""
    f = git_repo / "hello.py"
    f.write_text('print("hello")\n', encoding="utf-8")
    subprocess.run(["git", "add", "hello.py"], cwd=git_repo, check=True, capture_output=True)
    return f


@pytest.fixture()
def untracked_file(git_repo: Path) -> Path:
    """Create an untracked file."""
    f = git_repo / "scratch.py"
    f.write_text('print("scratch")\n', encoding="utf-8")
    return f
