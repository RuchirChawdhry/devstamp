"""Global YAML profile behavior and real Git config isolation."""
from __future__ import annotations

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
    loc = tmp_path / "profile" / "identity.yml"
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


def test_legacy_default_toml_still_reads(tmp_path, monkeypatch):
    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    monkeypatch.setattr(profile, "user_config_path", lambda *a, **k: tmp_path / "devstamp")
    monkeypatch.setattr(profile, "_old_profile_path", lambda: tmp_path / "devstamp/identity.yml")
    path = profile.profile_path()
    legacy = path.with_suffix(".toml")
    legacy.parent.mkdir(parents=True)
    legacy.write_text('[identity]\nname = "Existing"\nblog = "https://example.test"\n')
    cfg = profile.load_profile(path)
    assert cfg.name == "Existing"
    assert cfg.blog == "https://example.test"
    assert not path.exists()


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
    assert profile.profile_path() == user_config_path(
        "devstamp", appauthor=False, roaming=True
    ) / "identity.yml"
    override = tmp_path / "custom.yml"
    monkeypatch.setenv("DEVSTAMP_PROFILE", str(override))
    assert profile.profile_path() == override


@pytest.mark.parametrize("extension", ["yml", "toml"])
def test_old_platform_location_read_only_fallback(tmp_path, monkeypatch, extension):
    monkeypatch.delenv("DEVSTAMP_PROFILE", raising=False)
    new_dir = tmp_path / "new-platform-config"
    old = tmp_path / "old-config" / "identity.yml"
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
