"""Global YAML profile behavior and real Git config isolation."""
from __future__ import annotations

import os

import pytest
from ruamel.yaml import YAML

from devstamp import cli, config, profile

yaml = YAML(typ="safe")


@pytest.fixture
def global_git(tmp_path, monkeypatch):
    g = tmp_path / "global.gitconfig"
    g.write_text("[user]\n  name = Global Example\n  email = global@example.test\n")
    system = tmp_path / "system.gitconfig"
    system.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(g))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(system))
    loc = tmp_path / "profile" / "devstamp.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(loc))
    return loc


def test_global_init_outside_repo_and_defaults(tmp_path, global_git, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global"]) == 0
    data = yaml.load(global_git.read_text())
    assert data["identity"]["name"] == "Global Example"
    assert data["identity"]["email"] == "global@example.test"
    assert set(data["handles"]) == set(profile.OPTION_KEYS)
    assert all(v is None for v in data["handles"].values())
    assert data["options"] == dict.fromkeys(profile.OPTION_KEYS, False)
    assert "license" not in data
    assert not (tmp_path / config.CONFIG_FILENAME).exists()
    assert not (tmp_path / config.TEMPLATE_DIR).exists()
    before = global_git.read_bytes()
    assert cli.main(["init", "--global"]) == 1
    assert global_git.read_bytes() == before


def test_global_ignores_repo_local_identity(git_repo, global_git, monkeypatch):
    monkeypatch.chdir(git_repo)
    assert cli.main(["init", "--global"]) == 0
    assert profile.load_profile(global_git).name == "Global Example"
    assert profile.load_profile(global_git).email == "global@example.test"
    assert not (git_repo / config.CONFIG_FILENAME).exists()


def test_system_fallback(tmp_path, global_git, monkeypatch):
    (tmp_path / "global.gitconfig").write_text("")
    (tmp_path / "system.gitconfig").write_text("[user]\n  name = System Example\n"
                                              "  email = sys@example.test\n")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global"]) == 0
    assert profile.load_profile(global_git).name == "System Example"


def test_optional_links_snapshot_and_template(git_repo, global_git, monkeypatch):
    monkeypatch.chdir(git_repo)
    assert cli.main(["init", "--global"]) == 0
    data = yaml.load(global_git.read_text())
    links = {key: f"https://example.test/{key}" for key in profile.OPTION_KEYS}
    data["handles"] = links
    data["options"].update(website=True, linkedin=True, nuget=True)
    with global_git.open("w", encoding="utf-8") as file:
        yaml.dump(data, file)
    assert cli.main(["init", "--license", "MIT"]) == 0
    cfg = config.load_config(git_repo)
    assert cfg.links == {key: links[key] for key in ("website", "linkedin", "nuget")}
    assert cfg.blog is None
    template = (git_repo / config.TEMPLATE_DIR / config.TEMPLATE_FILENAME).read_text()
    for key, value in links.items():
        assert (value in template) is data["options"][key]
    assert cli._header_matches(
        "# SPDX-FileCopyrightText: 2027 Global Example <global@example.test>\n"
        "# SPDX-License-Identifier: MIT\n# Global Example\n"
        + "".join(f"# {links[k]}\n" for k in ("website", "linkedin", "nuget")),
        cfg,
    )
    data["options"]["website"] = False
    with global_git.open("w", encoding="utf-8") as file:
        yaml.dump(data, file)
    assert config.load_config(git_repo).links == cfg.links


@pytest.mark.parametrize("wrong", ["yes", 1, None])
def test_non_boolean_options_are_rejected(global_git, tmp_path, monkeypatch, wrong):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global"]) == 0
    data = yaml.load(global_git.read_text())
    data["options"]["website"] = wrong
    with global_git.open("w", encoding="utf-8") as f:
        yaml.dump(data, f)
    with pytest.raises(ValueError, match="invalid identity"):
        profile.load_profile(global_git)


def test_enabled_missing_url_rejected(global_git, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global"]) == 0
    data = yaml.load(global_git.read_text())
    data["options"]["website"] = True
    with global_git.open("w", encoding="utf-8") as f:
        yaml.dump(data, f)
    with pytest.raises(ValueError, match="requires its profile URL"):
        profile.load_profile(global_git)


def test_missing_git_name_and_explicit_override(global_git, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "global.gitconfig").write_text("")
    assert cli.main(["init", "--global"]) == 1
    assert not global_git.exists()
    assert cli.main(["init", "--global", "--name", "Explicit"]) == 0
    assert profile.load_profile(global_git).name == "Explicit"


@pytest.mark.parametrize("extension", ["yml", "toml"])
def test_legacy_default_profile_still_reads(tmp_path, monkeypatch, extension):
    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    monkeypatch.setattr(profile, "platform", "linux")
    monkeypatch.setattr(profile, "user_config_path", lambda *a, **k: tmp_path / "devstamp")
    monkeypatch.setattr(profile, "_old_profile_path", lambda: tmp_path / "old-config/identity.yml")
    path = profile.profile_path()
    assert path == tmp_path / "devstamp/devstamp.yml"
    legacy = path.with_name(f"identity.{extension}")
    legacy.parent.mkdir(parents=True)
    content = ('[identity]\nname = "Existing"\nblog = "https://example.test"\n'
               if extension == "toml" else
               "identity:\n  name: Existing\nhandles:\n  blog: https://example.test\n"
               "options:\n  blog: true\n")
    legacy.write_text(content, encoding="utf-8")
    cfg = profile.load_profile(path)
    assert cfg.name == "Existing"
    assert cfg.blog == "https://example.test"
    assert not path.exists()
    with pytest.raises(FileExistsError):
        profile.save_profile(path, config.DevStampConfig(name="New"))
    profile.save_profile(path, config.DevStampConfig(name="New"), force=True)
    assert profile.load_profile(path).name == "New"
    assert legacy.read_text(encoding="utf-8") == content


def test_override_and_no_global_license(tmp_path, global_git, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global", "--license", "MIT"]) == 1
    assert not global_git.exists()
    assert cli.main(["init", "--global", "--name", "Override"]) == 0
    assert profile.load_profile(global_git).name == "Override"
    assert cli.main(["init", "--global", "--force"]) == 0
    assert profile.load_profile(global_git).name == "Global Example"

def test_native_platformdirs_path_and_override(tmp_path, monkeypatch):
    from platformdirs import user_config_path

    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    if profile.platform == "darwin":
        from platformdirs.unix import Unix

        expected = Unix("devstamp", appauthor=False, roaming=True).user_config_path
    else:
        expected = user_config_path("devstamp", appauthor=False, roaming=True)
    assert profile.profile_path() == expected / "devstamp.yml"
    override = tmp_path / "custom.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(override))
    assert profile.profile_path() == override


@pytest.mark.parametrize("extension", ["yml", "toml"])
def test_old_platform_location_read_only_fallback(tmp_path, monkeypatch, extension):
    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    new_dir = tmp_path / "new-platform-config"
    old = tmp_path / "old-config" / "identity.yml"
    monkeypatch.setattr(profile, "platform", "linux")
    monkeypatch.setattr(profile, "user_config_path", lambda *a, **k: new_dir)
    monkeypatch.setattr(profile, "_old_profile_path", lambda: old)
    existing = old.with_suffix("." + extension)
    existing.parent.mkdir()
    if extension == "toml":
        content = '[identity]\nname = "Legacy User"\n'
    else:
        content = "identity:\n  name: Legacy User\n"
    existing.write_text(content, encoding="utf-8")
    path = profile.profile_path()
    assert profile.load_profile(path).name == "Legacy User"
    assert not path.exists()
    with pytest.raises(FileExistsError):
        profile.save_profile(path, config.DevStampConfig(name="New"))
    assert existing.read_text() == content
    profile.save_profile(path, config.DevStampConfig(name="New"), force=True)
    assert profile.load_profile(path).name == "New"
    assert existing.read_text() == content
    missing = tmp_path / "explicit.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(missing))
    with pytest.raises(ValueError, match="No saved developer identity"):
        profile.load_profile(missing)


@pytest.fixture
def mac_home(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(profile, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert Path.home() == tmp_path
    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return tmp_path


@pytest.mark.parametrize("custom_xdg", [False, True])
def test_macos_xdg_path(mac_home, monkeypatch, custom_xdg):
    if custom_xdg and os.name == "nt":
        pytest.skip("POSIX XDG paths are tested on the Linux/macOS runners")
    base = mac_home / (".config" if not custom_xdg else "custom-config")
    if custom_xdg:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(base))
    path = profile.profile_path()
    assert path == base / "devstamp/devstamp.yml"
    assert not path.parent.exists()
    profile.save_profile(path, config.DevStampConfig(name="Example"))
    assert profile.load_profile(path).name == "Example"


@pytest.mark.parametrize("extension", ["yml", "toml"])
@pytest.mark.parametrize("custom_xdg", [False, True])
def test_macos_application_support_fallback(mac_home, monkeypatch, extension, custom_xdg):
    if custom_xdg and os.name == "nt":
        pytest.skip("POSIX XDG paths are tested on the Linux/macOS runners")
    base = mac_home / (".config" if not custom_xdg else "custom-config")
    if custom_xdg:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(base))
    native = mac_home / f"Library/Application Support/devstamp/identity.{extension}"
    native.parent.mkdir(parents=True)
    content = ('[identity]\nname = "Previous"\n' if extension == "toml"
               else "identity:\n  name: Previous\n")
    native.write_text(content, encoding="utf-8")
    path = profile.profile_path()
    assert path == base / "devstamp/devstamp.yml"
    assert profile.load_profile(path).name == "Previous"
    assert not path.exists()
    with pytest.raises(FileExistsError):
        profile.save_profile(path, config.DevStampConfig(name="New"))
    profile.save_profile(path, config.DevStampConfig(name="New"), force=True)
    assert profile.load_profile(path).name == "New"
    assert native.read_text(encoding="utf-8") == content


def test_macos_explicit_profile_does_not_fall_back(mac_home, monkeypatch):
    native = mac_home / "Library/Application Support/devstamp/identity.yml"
    native.parent.mkdir(parents=True)
    native.write_text("identity:\n  name: Previous\n", encoding="utf-8")
    override = mac_home / "explicit.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(override))
    with pytest.raises(ValueError, match="No saved developer identity"):
        profile.load_profile(profile.profile_path())


def test_global_init_writes_canonical_filename(tmp_path, global_git, monkeypatch):
    monkeypatch.delenv("DEVSTAMP_PROFILE")
    monkeypatch.setattr(profile, "platform", "linux")
    monkeypatch.setattr(profile, "user_config_path", lambda *a, **k: tmp_path / "devstamp")
    monkeypatch.setattr(profile, "_old_profile_path", lambda: tmp_path / "old/identity.yml")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "--global"]) == 0
    path = tmp_path / "devstamp/devstamp.yml"
    assert path.is_file()
    assert profile.load_profile(path).name == "Global Example"
    assert not path.with_name("identity.yml").exists()
