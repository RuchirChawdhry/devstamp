"""Staged selection and centralized identity safety tests."""
from __future__ import annotations

import subprocess
from pathlib import Path

from devstamp import cli, config, profile, reuse


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout


def init(repo, monkeypatch):
    monkeypatch.chdir(repo)
    assert cli.main(["init", "--name", "Alice", "--license", "MIT"]) == 0


def fake_annotate(paths, **kwargs):
    for p in paths:
        p.write_text(
            f"# SPDX-FileCopyrightText: {kwargs['year']} Alice\n"
            "# SPDX-License-Identifier: MIT\n# Alice\n" + p.read_text()
        )
    return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")


def test_profile_copies_identity_and_requires_per_repo_license(git_repo, tmp_path, monkeypatch):
    location = tmp_path / "profile-dir/identity.toml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(location))
    monkeypatch.chdir(git_repo)
    assert cli.main(["profile", "set", "--name", "Alice", "--github", "github.com/alice",
                     "--blog", "https://alice.example"]) == 0
    assert "license" not in location.read_text()
    assert cli.main(["profile", "show"]) == 0
    assert cli.main(["init", "--from-profile"]) == 1
    assert cli.main(["init", "--license", "Apache-2.0"]) == 0
    cfg = config.load_config(git_repo)
    assert cfg.name == "Alice"
    assert cfg.url == "github.com/alice" and cfg.blog == "https://alice.example"
    assert cfg.license_spdx == "Apache-2.0"
    assert cli.main(["profile", "set", "--name", "Bob"]) == 1
    assert cli.main(["profile", "set", "--name", "Bob", "--force"]) == 0
    assert profile.load_profile(location).name == "Bob"
    assert config.load_config(git_repo).name == "Alice"


def test_staged_only_and_git_index_unchanged(git_repo, tracked_file, untracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    monkeypatch.setattr(reuse, "annotate", fake_annotate)
    before = git(git_repo, "ls-files", "-s")
    assert cli.main(["stamp", "--staged"]) == 0
    assert git(git_repo, "ls-files", "-s") == before
    assert "SPDX-" in tracked_file.read_text()
    assert "SPDX-" not in untracked_file.read_text()
    assert cli.main(["check", "--staged"]) == 1
    git(git_repo, "add", "--", tracked_file.name)
    assert cli.main(["check", "--staged"]) == 0


def test_partial_staging_refused_before_any_write(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    tracked_file.write_text("print('unstaged change')\n")
    another = git_repo / "second.py"
    another.write_text("print('second')\n")
    git(git_repo, "add", "--", another.name)
    before = git(git_repo, "ls-files", "-s")
    assert cli.main(["stamp", "--staged"]) == 1
    assert cli.main(["check", "--staged"]) == 1
    assert "SPDX-" not in tracked_file.read_text()
    assert "SPDX-" not in another.read_text()
    assert git(git_repo, "ls-files", "-s") == before


def test_no_eligible_staged_files_success(git_repo, monkeypatch):
    init(git_repo, monkeypatch)
    (git_repo / "readme.md").write_text("docs")
    git(git_repo, "add", "--", "readme.md")
    assert cli.main(["stamp", "--staged"]) == 0
    assert cli.main(["check", "--staged"]) == 0


def test_staged_path_with_spaces_and_unicode(git_repo: Path, monkeypatch):
    init(git_repo, monkeypatch)
    f = git_repo / "hello café.py"
    f.write_text("print('hello')\n", encoding="utf-8")
    git(git_repo, "add", "--", f.name)
    monkeypatch.setattr(reuse, "annotate", fake_annotate)
    assert cli.main(["stamp", "--staged"]) == 0
    assert "SPDX-" in f.read_text()


def test_staged_and_explicit_paths_are_mutually_exclusive(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    assert cli.main(["stamp", "--staged", str(tracked_file)]) == 1
    assert cli.main(["check", "--staged", str(tracked_file)]) == 1


def test_assume_unchanged_does_not_hide_modified_bytes(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    git(git_repo, "update-index", "--assume-unchanged", tracked_file.name)
    tracked_file.write_text("print('hidden edit')\n")
    assert cli.main(["stamp", "--staged"]) == 1
    assert "SPDX-" not in tracked_file.read_text()

def test_plain_init_uses_saved_profile_and_detected_license(git_repo, tmp_path, monkeypatch):
    monkeypatch.chdir(git_repo)
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(tmp_path / "identity.toml"))
    assert cli.main(["profile", "set", "--name", "Alice", "--email", "alice@example.com"]) == 0
    (git_repo / "package.json").write_text('{"license":"MIT"}')
    assert cli.main(["init"]) == 0
    cfg = config.load_config(git_repo)
    assert (cfg.name, cfg.email, cfg.license_spdx) == ("Alice", "alice@example.com", "MIT")


def test_explicit_name_does_not_inherit_profile_contacts(git_repo, tmp_path, monkeypatch):
    monkeypatch.chdir(git_repo)
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(tmp_path / "identity.toml"))
    assert cli.main(["profile", "set", "--name", "Alice", "--email", "alice@example.com"]) == 0
    assert cli.main(["init", "--license", "MIT", "--name", "Bob"]) == 0
    cfg = config.load_config(git_repo)
    assert cfg.name == "Bob" and cfg.email is None


def test_local_email_override_preserves_global_profile(git_repo, tmp_path, monkeypatch):
    monkeypatch.chdir(git_repo)
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(tmp_path / "identity.toml"))
    assert cli.main(["profile", "set", "--name", "Alice", "--email", "alice@example.com"]) == 0
    assert cli.main(["init", "--license", "MIT", "--email", "other@example.com"]) == 0
    assert config.load_config(git_repo).email == "other@example.com"
    assert profile.load_profile(profile.profile_path()).email == "alice@example.com"
