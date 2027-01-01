"""User-visible output, safety of previews and the machine-readable check contract."""
import json
import subprocess
import sys
from unittest.mock import Mock

import pytest
from ruamel.yaml import YAML

from devstamp import cli, reuse

HEADER = "# SPDX-FileCopyrightText: 2026 Alice\n# SPDX-License-Identifier: MIT\n# Alice\n"


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


@pytest.fixture
def repo(git_repo, monkeypatch, capsys):
    monkeypatch.chdir(git_repo)
    assert cli.main(["init", "--name", "Alice", "--license", "MIT"]) == 0
    capsys.readouterr()
    return git_repo


def check_json(capsys, code, *args):
    assert cli.main(["check", "--json", *args]) == code
    result = capsys.readouterr()
    assert not result.err
    assert "Alice" not in result.out
    return json.loads(result.out)


def test_mixed_batch(repo, monkeypatch, capsys):
    sources = {
        "good.py": HEADER, "new file.py": "print(42)\n",
        "legacy.py": "# Copyright 2000 Other Author\n", "vendor/lib.py": "pass\n",
    }
    for name, content in sources.items():
        path = repo / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content.encode())
    git("add", "--", *sources)
    index = git("ls-files", "-s")
    annotate = Mock()
    monkeypatch.setattr(reuse, "annotate", annotate)
    for selection in ([".", "good.py"], ["--staged"]):
        assert cli.main(["stamp", *selection, "--dry-run"]) == 0
        output = capsys.readouterr().out
        assert "Would stamp 1, 1 matching, 1 preserved, 1 excluded" in output
        assert "No files changed" in output
        annotate.assert_not_called()
        assert all((repo / p).read_bytes() == text.encode() for p, text in sources.items())
        assert git("ls-files", "-s") == index
    report = check_json(capsys, 1, "--staged")
    assert report["outcome"] == "mismatch"
    assert {row["path"]: row["reason"] for row in report["files"]} == {
        "good.py": "matching_header", "new file.py": "missing_header",
        "legacy.py": "protected_notice", "vendor/lib.py": "excluded_path",
    }

    def write_header(paths, **kwargs):
        assert paths == [repo / "new file.py"]
        paths[0].write_text(HEADER + sources["new file.py"])
        return subprocess.CompletedProcess([], 0)

    annotate.side_effect = write_header
    assert cli.main(["stamp", "--staged"]) == 0
    assert "1 stamped, 1 matching, 1 preserved, 1 excluded" in capsys.readouterr().out
    assert git("ls-files", "-s") == index
    for name in ("good.py", "legacy.py", "vendor/lib.py"):
        assert (repo / name).read_bytes() == sources[name].encode()
    assert cli.main(["check", "."]) == 1
    diagnostic = capsys.readouterr().err
    assert "preserved" in diagnostic and "Review ownership" in diagnostic
    assert check_json(capsys, 0, "new file.py")["outcome"] == "ok"


def test_blocked_preview(repo, tracked_file, monkeypatch, capsys):
    annotate = Mock()
    monkeypatch.setattr(reuse, "annotate", annotate)
    for name in ("another.py", "clean.py"):
        (repo / name).write_text("pass\n")
    git("add", "another.py", "clean.py")
    paths = [tracked_file, repo / "another.py", repo / "clean.py"]
    for path in paths[:2]:
        path.write_text("print('changed')\n")
    before = [p.read_bytes() for p in paths]
    index = git("ls-files", "-s")
    assert cli.main(["stamp", "--staged", "--dry-run"]) == 1
    error = capsys.readouterr().err
    assert error.count("reconcile") == 1
    assert "Batch blocked. No files changed" in error and "would stamp" not in error
    assert all(error.count(path.name) == 1 for path in paths)
    report = check_json(capsys, 1, "--staged")
    assert report["outcome"] == "error" and report["counts"]["error"] == 2
    assert sum(row["reason"] == "partial_stage" for row in report["files"]) == 2
    assert [p.read_bytes() for p in paths] == before
    assert git("ls-files", "-s") == index
    annotate.assert_not_called()


def test_empty_and_invalid_selection(repo, capsys):
    (repo / "docs.md").write_text("hello")
    git("add", "docs.md")
    result = check_json(capsys, 0, "--staged")
    assert result["outcome"] == "empty" and result["counts"]["excluded"] == 1
    result = check_json(capsys, 1, "absent.py")
    assert result["outcome"] == "error" and result["files"][0]["reason"] == "unsafe_path"
    assert check_json(capsys, 1, "--staged", "docs.md")["reason"] == "selection_failed"


def test_missing_and_malformed_configuration(git_repo, monkeypatch, capsys):
    monkeypatch.chdir(git_repo)
    for content in (None, 'identity = "Alice"', "[identity"):
        if content:
            (git_repo / ".devstamp.toml").write_text(content)
        assert check_json(capsys, 1, "--staged")["reason"] == "configuration_error"


def test_setup_hints_only_for_missing_profile(git_repo, monkeypatch, capsys):
    monkeypatch.chdir(git_repo)
    location = git_repo / "profile"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(location))
    assert cli.main(["init", "--license", "MIT"]) == 1
    message = capsys.readouterr().err
    assert 'devstamp profile set --name "Your Name"' in message
    assert 'devstamp init --name "Your Name"' in message
    location.mkdir()
    assert cli.main(["init", "--license", "MIT"]) == 1
    message = capsys.readouterr().err
    assert "unsafe profile" in message and "profile set" not in message


@pytest.mark.parametrize("command,flag", [("stamp", "--dry-run"), ("check", "--json | --yaml")])
def test_help_forms(command, flag, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([command, "--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert f"devstamp {command} <path>..." in help_text
    assert f"devstamp {command} --staged [{flag}]" in help_text


def test_yaml_matches_json(repo, tracked_file, capsys):
    expected = check_json(capsys, 1, "--staged")
    assert cli.main(["check", "--staged", "--yaml"]) == 1
    output = capsys.readouterr()
    assert not output.err
    assert output.out.startswith("outcome: mismatch")
    assert YAML(typ="safe").load(output.out) == expected
    assert cli.main(["check", "--json", "--yaml", "--staged"]) == 1
    assert "choose only one" in capsys.readouterr().err


def test_yaml_configuration_error(git_repo, monkeypatch, capsys):
    monkeypatch.chdir(git_repo)
    assert cli.main(["check", "--yaml", "--staged"]) == 1
    assert YAML(typ="safe").load(capsys.readouterr().out)["reason"] == "configuration_error"


def test_rich_keeps_literal_paths(repo, monkeypatch, capsys):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("FORCE_COLOR", "1")
    path = repo / "[red]literal.py"
    path.write_text("pass\n")
    git("add", "--", path.name)
    assert cli.main(["stamp", "--dry-run", path.name]) == 0
    output = capsys.readouterr().out
    assert path.name in output and "\x1b[" in output


def test_verbose_diagnostics_stay_off_stdout(repo, tracked_file):
    result = subprocess.run(
        [sys.executable, "-m", "devstamp.cli", "check", "--staged", "--json", "-v"],
        cwd=repo, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["outcome"] == "mismatch"
    assert "selection=staged" in result.stderr and "Inspected 1 path" in result.stderr
    assert "Alice" not in result.stderr
