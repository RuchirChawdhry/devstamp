"""Tests for devstamp init."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devstamp import cli


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    return tmp_path


def test_init_creates_config_and_template(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(git_repo)
    rc = cli.main([
        "init",
        "--name", "Alice Dev",
        "--email", "alice@example.com",
        "--url", "https://github.com/alice",
        "--license", "MIT",
    ])
    assert rc == 0
    config_file = git_repo / ".devstamp.toml"
    template_file = git_repo / ".reuse" / "templates" / "devstamp.jinja2"
    assert config_file.exists()
    assert template_file.exists()
    content = config_file.read_text()
    assert 'name = "Alice Dev"' in content
    assert 'email = "alice@example.com"' in content
    assert 'url = "https://github.com/alice"' in content
    assert 'spdx = "MIT"' in content


def test_init_minimal(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(git_repo)
    rc = cli.main(["init", "--name", "Bob", "--license", "Apache-2.0"])
    assert rc == 0
    content = (git_repo / ".devstamp.toml").read_text()
    assert 'name = "Bob"' in content
    assert 'spdx = "Apache-2.0"' in content
    assert "email" not in content
    assert "url" not in content


def test_init_refuses_overwrite(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(git_repo)
    rc1 = cli.main(["init", "--name", "Alice", "--license", "MIT"])
    assert rc1 == 0
    rc2 = cli.main(["init", "--name", "Bob", "--license", "MIT"])
    assert rc2 == 1
    # Original config should be unchanged
    content = (git_repo / ".devstamp.toml").read_text()
    assert 'name = "Alice"' in content


def test_init_requires_profile_or_name(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(git_repo)
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(git_repo / "missing-profile.toml"))
    assert cli.main(["init", "--license", "MIT"]) == 1
    assert not (git_repo / ".devstamp.toml").exists()


def test_init_requires_license(git_repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(git_repo)
    assert cli.main(["init", "--name", "Alice"]) == 1
    assert not (git_repo / ".devstamp.toml").exists()


def test_init_outside_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["init", "--name", "Alice", "--license", "MIT"])
    assert rc == 1
