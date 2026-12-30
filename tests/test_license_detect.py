"""Automatic detection never guesses a license from just its title or filename."""
import shutil
from pathlib import Path

import pytest

from devstamp import cli, config, license_detect

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("source", "expected"), [
    (ROOT / "LICENSE", "MIT"),
    (ROOT / "tests/fixtures/licenses/Apache-2.0.txt", "Apache-2.0"),
    (ROOT / "tests/fixtures/licenses/BSD-3-Clause.txt", "BSD-3-Clause"),
])
def test_detect_full_license(git_repo, monkeypatch, source, expected):
    monkeypatch.chdir(git_repo)
    shutil.copyfile(source, git_repo / "LICENSE.txt")
    assert cli.main(["init", "--name", "Alice"]) == 0
    assert config.load_config(git_repo).license_spdx == expected


def test_detect_explicit_metadata(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    (git_repo / "package.json").write_text('{"license":"MIT"}')
    assert cli.main(["init", "--name", "Alice"]) == 0
    assert config.load_config(git_repo).license_spdx == "MIT"


def test_conflicting_metadata(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    shutil.copyfile(ROOT / "LICENSE", git_repo / "LICENSE")
    (git_repo / "pyproject.toml").write_text('[project]\nlicense = "Apache-2.0"\n')
    assert cli.main(["init", "--name", "Alice"]) == 1
    assert not (git_repo / ".devstamp.toml").exists()


def test_modified_license_not_guessed(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    (git_repo / "LICENSE").write_text(
        (ROOT / "LICENSE").read_text() + "\nCommercial use is prohibited.\n"
    )
    (git_repo / "package.json").write_text('{"license":"MIT"}')
    assert cli.main(["init", "--name", "Alice"]) == 1
    assert not (git_repo / ".devstamp.toml").exists()


def test_multiple_root_licenses_are_ambiguous(git_repo):
    shutil.copyfile(ROOT / "LICENSE", git_repo / "LICENSE-MIT")
    shutil.copyfile(
        ROOT / "tests/fixtures/licenses/Apache-2.0.txt", git_repo / "LICENSE-APACHE"
    )
    with pytest.raises(ValueError, match="conflicting"):
        license_detect.detect_license(git_repo)


def test_explicit_fallback_when_no_license(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    assert cli.main(["init", "--name", "Alice"]) == 1
    assert cli.main(["init", "--name", "Alice", "--license", "MIT"]) == 0
    assert config.load_config(git_repo).license_spdx == "MIT"
