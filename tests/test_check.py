"""Tests for devstamp check."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devstamp import cli


def _do_init(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(repo)
    rc = cli.main(["init", "--name", "Alice Dev", "--license", "MIT"])
    assert rc == 0


def test_check_passes_when_stamped(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    f = git_repo / "good.py"
    f.write_text(
        "# SPDX-FileCopyrightText: 2026 Alice Dev\n"
        "# SPDX-License-Identifier: MIT\n"
        "# Alice Dev\n"
        "print('hi')\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "good.py"], cwd=git_repo, check=True, capture_output=True)

    rc = cli.main(["check", str(f)])
    assert rc == 0


def test_check_fails_when_missing(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    rc = cli.main(["check", str(tracked_file)])
    assert rc == 1


def test_check_fails_wrong_license(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    f = git_repo / "wrong.py"
    f.write_text(
        "# SPDX-FileCopyrightText: 2026 Alice Dev\n"
        "# SPDX-License-Identifier: GPL-3.0\n"
        "print('hi')\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "wrong.py"], cwd=git_repo, check=True, capture_output=True)

    rc = cli.main(["check", str(f)])
    assert rc == 1


def test_check_fails_wrong_name(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    f = git_repo / "wrong_name.py"
    f.write_text(
        "# SPDX-FileCopyrightText: Bob 2026\n"
        "# SPDX-License-Identifier: MIT\n"
        "# Alice Dev\n"
        "print('hi')\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "wrong_name.py"], cwd=git_repo, check=True, capture_output=True)

    rc = cli.main(["check", str(f)])
    assert rc == 1


def test_check_no_config(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(git_repo)
    rc = cli.main(["check", str(tracked_file)])
    assert rc == 1
