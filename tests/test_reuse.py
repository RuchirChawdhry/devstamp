"""Tests for REUSE resolution and subprocess argument construction."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from devstamp import reuse

UV_PREFIX = [
    "/tools/uv",
    "--no-config",
    "tool",
    "run",
    "--isolated",
    "--from",
    "reuse[charset-normalizer]==6.3.0",
    "reuse",
]


@pytest.fixture(autouse=True)
def _clear_reuse_override(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DEVSTAMP_REUSE", raising=False)


def _mock_which(
    monkeypatch: pytest.MonkeyPatch,
    *,
    reuse_exe: str | None = None,
    uv_exe: str | None = None,
) -> None:
    executables = {"reuse": reuse_exe, "uv": uv_exe}
    monkeypatch.setattr(reuse.shutil, "which", lambda name: executables.get(name))


def _mock_run(monkeypatch: pytest.MonkeyPatch) -> Mock:
    run = Mock(
        return_value=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="", stderr=""
        )
    )
    monkeypatch.setattr(reuse.subprocess, "run", run)
    return run


def test_annotate_uses_uv_isolated_argv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _mock_which(monkeypatch, uv_exe="/tools/uv")
    run = _mock_run(monkeypatch)
    source = tmp_path / "hello.py"
    source.write_text("print('hello')\n", encoding="utf-8")

    reuse.annotate(
        [source],
        license_spdx="MIT",
        copyright_holder="Alice Dev",
        template_name="devstamp",
        repo_root=tmp_path,
        year="2026",
    )

    assert run.call_args.args[0] == UV_PREFIX + [
        "--root",
        str(tmp_path),
        "annotate",
        "--license",
        "MIT",
        "--copyright",
        "Alice Dev",
        "--template",
        "devstamp",
        "--skip-existing",
        "--skip-global",
        "--year",
        "2026",
        "--",
        "hello.py",
    ]
    assert run.call_args.kwargs["cwd"] == tmp_path
    assert run.call_args.kwargs["timeout"] == 60
    assert run.call_args.kwargs["shell"] is False


def test_lint_file_uses_uv_isolated_argv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _mock_which(monkeypatch, uv_exe="/tools/uv")
    run = _mock_run(monkeypatch)
    source = tmp_path / "hello.py"
    source.write_text("print('hello')\n", encoding="utf-8")

    reuse.lint_file(source, repo_root=tmp_path)

    assert run.call_args.args[0] == UV_PREFIX + [
        "--root",
        str(tmp_path),
        "lint-file",
        "--",
        "hello.py",
    ]
    assert run.call_args.kwargs["cwd"] == tmp_path
    assert run.call_args.kwargs["timeout"] == 30
    assert run.call_args.kwargs["shell"] is False


def test_path_reuse_is_preferred_over_uv(monkeypatch: pytest.MonkeyPatch):
    _mock_which(monkeypatch, reuse_exe="/tools/reuse", uv_exe="/tools/uv")

    assert reuse.find_reuse_executable() == ["/tools/reuse"]


def test_override_is_preferred_over_path_and_uv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    override = tmp_path / "custom-reuse"
    override.write_text("", encoding="utf-8")
    _mock_which(monkeypatch, reuse_exe="/tools/reuse", uv_exe="/tools/uv")
    monkeypatch.setenv("DEVSTAMP_REUSE", str(override))

    assert reuse.find_reuse_executable() == [str(override)]


@pytest.mark.parametrize("kind", ["missing", "empty", "directory"])
def test_invalid_override_does_not_fall_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
):
    if kind == "empty":
        override = ""
    elif kind == "directory":
        override = str(tmp_path)
    else:
        override = str(tmp_path / "missing-reuse")
    _mock_which(monkeypatch, reuse_exe="/tools/reuse", uv_exe="/tools/uv")
    monkeypatch.setenv("DEVSTAMP_REUSE", override)
    run = _mock_run(monkeypatch)

    with pytest.raises(reuse.ReuseNotFoundError, match="DEVSTAMP_REUSE"):
        reuse.find_reuse_executable()
    run.assert_not_called()


def test_missing_reuse_and_uv_has_helpful_error(monkeypatch: pytest.MonkeyPatch):
    _mock_which(monkeypatch)
    run = _mock_run(monkeypatch)

    with pytest.raises(reuse.ReuseNotFoundError) as error:
        reuse.find_reuse_executable()

    assert "uv" in str(error.value)
    assert "DEVSTAMP_REUSE" in str(error.value)
    run.assert_not_called()


def test_uv_resolution_does_not_execute_subprocess(monkeypatch: pytest.MonkeyPatch):
    _mock_which(monkeypatch, uv_exe="/tools/uv")
    run = _mock_run(monkeypatch)

    assert reuse.find_reuse_executable() == UV_PREFIX
    run.assert_not_called()
