"""Tests for devstamp stamp."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from devstamp import cli, reuse


def _do_init(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(repo)
    rc = cli.main(["init", "--name", "Alice Dev", "--license", "MIT"])
    assert rc == 0


def _mock_reuse_success(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Mock reuse.annotate to return success and optionally modify files."""
    def fake(paths, **kwargs):
        for p in paths:
            p.write_text(
                f"# SPDX-FileCopyrightText: {kwargs['year']} {kwargs['copyright_holder']}\n"
                f"# SPDX-License-Identifier: {kwargs['license_spdx']}\n"
                "# Alice Dev\n" + p.read_text()
            )
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    mock = MagicMock(side_effect=fake)
    monkeypatch.setattr(reuse, "annotate", mock)
    monkeypatch.setattr(reuse, "find_reuse_executable", lambda: ["/fake/reuse"])
    return mock


def test_stamp_tracked_file(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    mock = _mock_reuse_success(monkeypatch)

    rc = cli.main(["stamp", str(tracked_file)])
    assert rc == 0
    mock.assert_called_once()
    # Verify the right file was passed
    call_args = mock.call_args
    assert tracked_file in call_args[0][0]


def test_stamp_untracked_refused(
    git_repo: Path, untracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    rc = cli.main(["stamp", str(untracked_file)])
    assert rc == 1


def test_stamp_untracked_with_flag(
    git_repo: Path, untracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    _mock_reuse_success(monkeypatch)
    rc = cli.main(["stamp", "--include-untracked", str(untracked_file)])
    assert rc == 0


def test_stamp_symlink_refused(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    link = git_repo / "link.py"
    try:
        link.symlink_to(tracked_file)
    except OSError:
        pytest.skip("Cannot create symlinks on this platform")
    rc = cli.main(["stamp", str(link)])
    assert rc == 1


def test_stamp_vendor_dir_refused(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    _do_init(git_repo, monkeypatch)
    vendor_dir = git_repo / "vendor"
    vendor_dir.mkdir()
    vendor_file = vendor_dir / "lib.py"
    vendor_file.write_text("# vendored\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "vendor/lib.py"], cwd=git_repo, check=True, capture_output=True
    )

    rc = cli.main(["stamp", str(vendor_file)])
    assert rc == 1


def test_stamp_preserves_shebang(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    _do_init(git_repo, monkeypatch)
    script = git_repo / "script.py"
    script.write_text('#!/usr/bin/env python3\nprint("hi")\n', encoding="utf-8")
    subprocess.run(
        ["git", "add", "script.py"], cwd=git_repo, check=True, capture_output=True
    )

    def fake_annotate(paths, **kwargs):
        for p in paths:
            content = p.read_text()
            lines = content.splitlines(keepends=True)
            header = (
                f"# SPDX-FileCopyrightText: {kwargs['year']} Alice Dev\n"
                "# SPDX-License-Identifier: MIT\n"
                "# Alice Dev\n"
            )
            if lines and lines[0].startswith("#!"):
                p.write_text(lines[0] + header + "".join(lines[1:]))
            else:
                p.write_text(header + content)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    monkeypatch.setattr(reuse, "annotate", fake_annotate)
    monkeypatch.setattr(reuse, "find_reuse_executable", lambda: ["/fake/reuse"])

    rc = cli.main(["stamp", str(script)])
    assert rc == 0
    content = script.read_text()
    assert content.startswith("#!/usr/bin/env python3\n")
    assert "SPDX-FileCopyrightText" in content


def test_stamp_skips_existing_notices(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    _do_init(git_repo, monkeypatch)
    already = git_repo / "already.py"
    already.write_text(
        "# SPDX-FileCopyrightText: Someone Else 2020\n"
        "# SPDX-License-Identifier: GPL-3.0\n"
        "print('hi')\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["git", "add", "already.py"], cwd=git_repo, check=True, capture_output=True
    )

    mock = _mock_reuse_success(monkeypatch)

    rc = cli.main(["stamp", str(already)])
    # Should succeed but not call REUSE (file already has notices)
    assert rc == 0
    mock.assert_not_called()
    # Original content unchanged
    content = already.read_text()
    assert "Someone Else" in content
    assert "GPL-3.0" in content


def test_stamp_deterministic_repeat(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)

    def fake_annotate(paths, **kwargs):
        for p in paths:
            content = p.read_text()
            if "SPDX-FileCopyrightText" not in content:
                p.write_text(f"# SPDX-FileCopyrightText: {kwargs['year']} Alice Dev\n"
                             "# SPDX-License-Identifier: MIT\n# Alice Dev\n" + content)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    monkeypatch.setattr(reuse, "annotate", fake_annotate)
    monkeypatch.setattr(reuse, "find_reuse_executable", lambda: ["/fake/reuse"])

    rc1 = cli.main(["stamp", str(tracked_file)])
    assert rc1 == 0
    content1 = tracked_file.read_text()

    rc2 = cli.main(["stamp", str(tracked_file)])
    assert rc2 == 0
    content2 = tracked_file.read_text()

    # Second run should not change anything (already has notices)
    assert content1 == content2


def test_stamp_reuse_not_found(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)

    def raise_not_found():
        raise reuse.ReuseNotFoundError("reuse not found")

    monkeypatch.setattr(reuse, "find_reuse_executable", raise_not_found)

    rc = cli.main(["stamp", str(tracked_file)])
    assert rc == 1


def test_stamp_reuse_fails(
    git_repo: Path, tracked_file: Path, monkeypatch: pytest.MonkeyPatch
):
    _do_init(git_repo, monkeypatch)
    mock = MagicMock(
        return_value=subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="error: something went wrong"
        )
    )
    monkeypatch.setattr(reuse, "annotate", mock)
    monkeypatch.setattr(reuse, "find_reuse_executable", lambda: ["/fake/reuse"])

    rc = cli.main(["stamp", str(tracked_file)])
    assert rc == 1
