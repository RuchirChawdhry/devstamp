from pathlib import Path

from devstamp import cli


def init(repo, monkeypatch):
    monkeypatch.chdir(repo)
    assert cli.main(["init", "--name", "Alice", "--license", "MIT"]) == 0


def test_existing_template_blocks_init_without_partial_config(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    template = git_repo / ".reuse/templates/devstamp.jinja2"
    template.parent.mkdir(parents=True)
    template.write_text("existing")
    assert cli.main(["init", "--name", "Alice", "--license", "MIT"]) == 1
    assert not (git_repo / ".devstamp.toml").exists()
    assert template.read_text() == "existing"


def test_mixed_invalid_paths_fail_before_mutation(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    before = tracked_file.read_bytes()
    assert cli.main(["stamp", str(tracked_file), "missing.py"]) == 1
    assert tracked_file.read_bytes() == before


def test_hardlink_refused(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    link = git_repo / "linked.py"
    try:
        link.hardlink_to(tracked_file)
    except OSError:
        import pytest
        pytest.skip("filesystem does not support hardlinks")
    assert cli.main(["stamp", "--include-untracked", str(link)]) == 1


def test_wrong_spdx_cannot_be_satisfied_by_body(git_repo, tracked_file, monkeypatch):
    init(git_repo, monkeypatch)
    tracked_file.write_text(
        "# SPDX-FileCopyrightText: 2026 Alice\n"
        "# SPDX-License-Identifier: Apache-2.0\n"
        "# Alice\n"
        "print('MIT')\n"
    )
    assert cli.main(["check", str(tracked_file)]) == 1


def test_non_source_refused(git_repo: Path, monkeypatch):
    init(git_repo, monkeypatch)
    path = git_repo / "secrets.json"
    path.write_text('{"value":"test"}')
    assert cli.main(["stamp", "--include-untracked", str(path)]) == 1
    assert path.read_text() == '{"value":"test"}'
