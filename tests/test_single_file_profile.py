from __future__ import annotations

import json
import subprocess
from unittest.mock import Mock

import pytest

from devstamp import cli, config, profile, reuse

HEADER = "# SPDX-FileCopyrightText: 2027 Global User\n# SPDX-License-Identifier: MIT\n# Global User\n"


@pytest.fixture
def global_only(git_repo, monkeypatch, capsys):
    # Test-only profile, never the user's actual profile.
    p = git_repo / ".test-global-profile.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(p))
    profile.save_profile(p, config.DevStampConfig(name="Global User"))
    (git_repo / "package.json").write_text('{"license":"MIT"}', encoding="utf-8")
    monkeypatch.chdir(git_repo)
    capsys.readouterr()
    return git_repo


def test_single_file_preview_stamp_check(global_only, tracked_file, monkeypatch, capsys):
    before = tracked_file.read_bytes()
    index = subprocess.check_output(["git", "ls-files", "-s"], cwd=global_only)

    def annotate(paths, **kwargs):
        copy = paths[0]
        assert copy != tracked_file and copy.name == tracked_file.name
        assert (copy.parent / ".reuse/templates/devstamp.jinja2").is_file()
        assert copy.read_bytes() == before
        copy.write_bytes(HEADER.encode() + before)
        return subprocess.CompletedProcess([], 0)

    mocked = Mock(side_effect=annotate)
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", tracked_file.name, "--dry-run"]) == 0
    mocked.assert_not_called()
    assert tracked_file.read_bytes() == before
    assert cli.main(["stamp", tracked_file.name]) == 0
    mocked.assert_called_once()
    assert tracked_file.read_bytes() == HEADER.encode() + before
    assert subprocess.check_output(["git", "ls-files", "-s"], cwd=global_only) == index
    assert not (global_only / ".devstamp.yml").exists()
    assert not (global_only / ".reuse").exists()
    capsys.readouterr()
    assert cli.main(["check", tracked_file.name, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "ok"
    assert cli.main(["stamp", tracked_file.name]) == 0
    mocked.assert_called_once()


@pytest.mark.parametrize("args", [["."], ["--staged"], ["hello.py", "other.py"]])
def test_batch_requires_repo_config(global_only, tracked_file, monkeypatch, capsys, args):
    other = global_only / "other.py"
    other.write_text("pass\n")
    mocked = Mock()
    monkeypatch.setattr(reuse, "annotate", mocked)
    for command in ("stamp", "check"):
        assert cli.main([command, *args]) == 1
        assert "run devstamp init" in capsys.readouterr().err
    mocked.assert_not_called()


def test_local_config_wins(global_only, tracked_file, monkeypatch, capsys):
    assert cli.main(["init", "--name", "Local User", "--license", "Apache-2.0"]) == 0
    mocked = Mock()
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", tracked_file.name, "--dry-run"]) == 0
    mocked.assert_not_called()
    assert config.load_config(global_only).name == "Local User"
    assert config.load_config(global_only).license_spdx == "Apache-2.0"


def test_malformed_local_config_never_falls_back(global_only, tracked_file, monkeypatch):
    (global_only / ".devstamp.yml").write_text("[broken")
    mocked = Mock()
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", tracked_file.name]) == 1
    mocked.assert_not_called()


def test_legacy_toml_config_is_ignored(global_only, tracked_file, monkeypatch, capsys):
    (global_only / ".devstamp.toml").write_text(
        '[identity]\nname = "Legacy Toml"\n[license]\nspdx = "MIT"\n', encoding="utf-8"
    )
    assert config.load_config(global_only) is None
    # Batch selections still require repository initialization.
    assert cli.main(["stamp", "--staged"]) == 1
    assert "run devstamp init" in capsys.readouterr().err
    # A single explicit file still falls back to the global identity.
    assert cli.main(["stamp", tracked_file.name, "--dry-run"]) == 0


def test_undetected_license_fails_closed(global_only, tracked_file, monkeypatch, capsys):
    (global_only / "package.json").unlink()
    mocked = Mock()
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", tracked_file.name]) == 1
    assert "run devstamp init" in capsys.readouterr().err
    mocked.assert_not_called()


def test_reuse_failure_leaves_original_and_repo_clean(global_only, tracked_file, monkeypatch):
    before = tracked_file.read_bytes()
    mocked = Mock(return_value=subprocess.CompletedProcess([], 1, "", "failure"))
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", tracked_file.name]) == 1
    assert tracked_file.read_bytes() == before
    assert not (global_only / ".reuse").exists()
    assert not (global_only / ".devstamp.yml").exists()


def test_source_changed_while_reuse_running(global_only, tracked_file, monkeypatch):
    edited = b"print('user edits')\n"

    def annotate(paths, **kwargs):
        paths[0].write_bytes(HEADER.encode() + paths[0].read_bytes())
        tracked_file.write_bytes(edited)
        return subprocess.CompletedProcess([], 0)

    monkeypatch.setattr(reuse, "annotate", annotate)
    assert cli.main(["stamp", tracked_file.name]) == 1
    assert tracked_file.read_bytes() == edited
    assert not (global_only / ".reuse").exists()


def test_untracked_file_guard(global_only, untracked_file, monkeypatch):
    mocked = Mock()
    monkeypatch.setattr(reuse, "annotate", mocked)
    assert cli.main(["stamp", untracked_file.name]) == 1
    mocked.assert_not_called()
