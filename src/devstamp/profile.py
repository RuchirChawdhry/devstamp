"""Per-user developer identity; repository licenses remain explicit."""
from __future__ import annotations

import json
import os
import tempfile
import tomllib
from pathlib import Path

from .config import DevStampConfig


def profile_path() -> Path:
    override = os.environ.get("DEVSTAMP_PROFILE")
    if override:
        return Path(override).expanduser().absolute()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "devstamp" / "identity.toml"


def _identity(cfg: DevStampConfig) -> dict[str, str]:
    return {k: v for k, v in (
        ("name", cfg.name), ("email", cfg.email), ("url", cfg.url), ("blog", cfg.blog)
    ) if v}


def _validate_identity(cfg: DevStampConfig) -> None:
    # Reuse config validation while keeping a license out of the global profile.
    DevStampConfig(name=cfg.name, email=cfg.email, url=cfg.url, blog=cfg.blog,
                   license_spdx="MIT").validate()


def load_profile(path: Path) -> DevStampConfig:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("unsafe profile path")
    if not path.exists():
        raise ValueError(
            'No saved developer identity found.\n\n'
            'Save a reusable identity, then initialize this repository\n'
            '  devstamp profile set --name "Your Name"\n'
            '  devstamp init\n\n'
            'Or initialize only this repository\n'
            '  devstamp init --name "Your Name"'
        )
    with path.open("rb") as file:
        data = tomllib.load(file)
    identity = data.get("identity")
    if not isinstance(identity, dict) or not set(identity) <= {"name", "email", "url", "blog"}:
        raise ValueError("invalid identity profile")
    cfg = DevStampConfig(name=identity.get("name", ""), email=identity.get("email"),
                         url=identity.get("url"), blog=identity.get("blog"))
    _validate_identity(cfg)
    return cfg


def save_profile(path: Path, cfg: DevStampConfig, *, force: bool = False) -> None:
    _validate_identity(cfg)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("unsafe profile path")
    if path.exists() and not force:
        raise FileExistsError("identity profile already exists; use --force to replace it")
    content = "[identity]\n" + "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in _identity(cfg).items()
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    if not force:
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(content)
        return
    # A replacement is explicit and atomic, leaving the prior profile intact on failure.
    fd, name = tempfile.mkstemp(prefix=".identity-", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(content)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def display_profile(cfg: DevStampConfig) -> str:
    return "\n".join(f"{key}: {value}" for key, value in _identity(cfg).items())
