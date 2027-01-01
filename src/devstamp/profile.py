"""Per-user developer identity; repository licenses remain explicit."""
from __future__ import annotations

import io
import os
import subprocess
import tempfile
from pathlib import Path
from sys import platform

from platformdirs import user_config_path
from platformdirs.unix import Unix
from ruamel.yaml.error import YAMLError

from .config import LINK_KEYS, DevStampConfig, _yaml

OPTION_KEYS = ("blog", *LINK_KEYS)


def profile_path() -> Path:
    override = os.environ.get("DEVSTAMP_PROFILE")
    if override:
        return Path(override).expanduser().absolute()
    # Follow developer CLI conventions on macOS while keeping platformdirs.
    if platform == "darwin":
        return Unix("devstamp", appauthor=False, roaming=True).user_config_path / "devstamp.yml"
    return user_config_path("devstamp", appauthor=False, roaming=True) / "devstamp.yml"


def _validate_identity(cfg: DevStampConfig) -> None:
    DevStampConfig(name=cfg.name, email=cfg.email, url=cfg.url, blog=cfg.blog,
                   links=cfg.links, license_spdx="MIT").validate()


def _validate_path(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("unsafe profile path")


def _profile_data(cfg: DevStampConfig) -> dict:
    values = {"blog": cfg.blog, **cfg.links}
    return {
        "identity": {"name": cfg.name, "email": cfg.email, "url": cfg.url},
        "handles": {key: values.get(key) for key in OPTION_KEYS},
        "options": {key: bool(values.get(key)) for key in OPTION_KEYS},
    }


def read_profile(path: Path) -> dict:
    _validate_path(path)
    if not path.exists():
        raise ValueError(
            'No saved developer identity found.\n\n'
            'Create a global profile from Git, then initialize this repository\n'
            '  devstamp init --global\n'
            '  devstamp init\n\n'
            'Or save an explicit identity\n'
            '  devstamp profile set --name "Your Name"\n'
            '  devstamp init --name "Your Name"'
        )
    content = path.read_text(encoding="utf-8-sig")
    try:
        data = _yaml().load(content)
    except YAMLError as exc:
        raise ValueError("invalid identity profile YAML") from exc
    if not isinstance(data, dict) or set(data) - {"identity", "handles", "options"}:
        raise ValueError("invalid identity profile")
    identity = data.get("identity")
    handles = data.get("handles", {})
    options = data.get("options", {})
    if (not isinstance(identity, dict) or set(identity) - {"name", "email", "url"}
            or not isinstance(handles, dict) or set(handles) - set(OPTION_KEYS)
            or not isinstance(options, dict) or set(options) - set(OPTION_KEYS)
            or any(type(v) is not bool for v in options.values())):
        raise ValueError("invalid identity, handles or options in profile")
    # Even inactive values must be safe strings, not arbitrary YAML objects.
    _validate_identity(DevStampConfig(name=identity.get("name", ""),
                       email=identity.get("email"), url=identity.get("url"),
                       blog=handles.get("blog"),
                       links={k: v for k, v in handles.items() if k in LINK_KEYS and v is not None}))
    for key in OPTION_KEYS:
        if options.get(key, False) and not handles.get(key):
            raise ValueError(f"enabled option {key} requires its profile URL in handles")
    return {
        "identity": identity,
        "handles": {k: handles.get(k) for k in OPTION_KEYS},
        "options": {k: options.get(k, False) for k in OPTION_KEYS},
    }


def load_profile(path: Path) -> DevStampConfig:
    data = read_profile(path)
    identity, handles, options = data["identity"], data["handles"], data["options"]
    return DevStampConfig(
        name=identity["name"], email=identity.get("email"), url=identity.get("url"),
        blog=handles["blog"] if options["blog"] else None,
        links={key: handles[key] for key in LINK_KEYS if options[key]},
    )


def git_identity(cwd: Path) -> tuple[str | None, str | None]:
    """Read the user's Git identity, never a repository-local identity."""
    def setting(key: str) -> str | None:
        for scope in ("--global", "--system"):
            result = subprocess.run(
                ["git", "config", scope, "--get", key], cwd=cwd,
                capture_output=True, timeout=30, check=False, encoding="utf-8",
            )
            if result.returncode == 0:
                return result.stdout.strip() or None
            if result.returncode != 1:
                raise ValueError(f"could not read {scope} Git {key}")
        return None
    return setting("user.name"), setting("user.email")


def save_profile(path: Path, cfg: DevStampConfig, *, force: bool = False) -> None:
    _validate_identity(cfg)
    _validate_path(path)
    if (path.exists() or path.is_symlink()) and not force:
        raise FileExistsError("identity profile already exists; use --force to replace it")
    content = display_profile(_profile_data(cfg))
    path.parent.mkdir(parents=True, exist_ok=True)
    if not force:
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(content)
        return
    fd, name = tempfile.mkstemp(prefix=".devstamp-", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(content)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def display_profile(data: dict) -> str:
    stream = io.StringIO()
    _yaml().dump(data, stream)
    return stream.getvalue()
