"""Read and write explicit per-repository DevStamp identity."""
from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_FILENAME = ".devstamp.toml"
TEMPLATE_DIR = ".reuse/templates"
TEMPLATE_FILENAME = "devstamp.jinja2"
LINK_KEYS = ("website", "linkedin", "pypi", "npm", "luarocks", "nuget")


@dataclass
class DevStampConfig:
    name: str
    email: str | None = None
    url: str | None = None
    blog: str | None = None
    license_spdx: str = ""
    owned_paths: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)

    def validate(self) -> None:
        if not isinstance(self.links, dict) or set(self.links) - set(LINK_KEYS) or any(
            not isinstance(v, str) for v in self.links.values()
        ):
            raise ValueError("invalid author profile links")
        for value in (self.name, self.email, self.url, self.blog, self.license_spdx,
                      *self.links.values()):
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip() or any(
                ord(c) < 32 or ord(c) == 127 for c in value
            ) or any(x in value for x in ("*/", "-->", "{%", "{{", "{#", "]]")):
                raise ValueError("identity and license must be safe, nonempty single-line text")
        if not self.name or not self.license_spdx:
            raise ValueError("name and SPDX license are required")

    def copyright_line(self) -> str:
        return self.name + (f" <{self.email}>" if self.email else "")

    def branding(self) -> list[str]:
        return [v for v in (self.name, self.url, self.links.get("website"), self.blog,
                           *(self.links.get(k) for k in LINK_KEYS if k != "website")) if v]


def load_config(repo_root: Path) -> DevStampConfig | None:
    path = repo_root / CONFIG_FILENAME
    if not path.exists():
        return None
    with path.open("rb") as f:
        data = tomllib.load(f)
    identity = data.get("identity", {})
    license_data = data.get("license", {})
    ownership = data.get("ownership", {})
    if not all(isinstance(section, dict) for section in (identity, license_data, ownership)):
        raise ValueError("identity, license and ownership must be TOML tables")
    include = ownership.get("include", [])
    if not isinstance(include, list) or not all(isinstance(p, str) for p in include):
        raise ValueError("ownership.include must be a list of paths")
    cfg = DevStampConfig(
        name=identity.get("name", ""),
        email=identity.get("email"),
        url=identity.get("url"),
        blog=identity.get("blog"),
        license_spdx=license_data.get("spdx", ""),
        owned_paths=include,
        links=data.get("links", {}),
    )
    cfg.validate()
    return cfg


def config_text(cfg: DevStampConfig) -> str:
    cfg.validate()
    def q(value):
        return json.dumps(value, ensure_ascii=False)
    lines = ["[identity]", f"name = {q(cfg.name)}"]
    for key, value in (("email", cfg.email), ("url", cfg.url), ("blog", cfg.blog)):
        if value:
            lines.append(f"{key} = {q(value)}")
    if cfg.links:
        lines += ["", "[links]"]
        lines += [f"{key} = {q(cfg.links[key])}" for key in LINK_KEYS if key in cfg.links]
    lines += ["", "[license]", f"spdx = {q(cfg.license_spdx)}"]
    if cfg.owned_paths:
        lines += ["", "[ownership]", f"include = {q(cfg.owned_paths)}"]
    return "\n".join(lines) + "\n"


def template_text(cfg: DevStampConfig) -> str:
    cfg.validate()
    return (
        "{% for copyright_line in copyright_lines -%}\n"
        "{{ copyright_line }}\n{% endfor -%}\n"
        "{% for contributor_line in contributor_lines -%}\n"
        "SPDX-FileContributor: {{ contributor_line }}\n{% endfor -%}\n"
        "{% for expression in spdx_expressions -%}\n"
        "SPDX-License-Identifier: {{ expression }}\n{% endfor -%}\n"
        + "\n".join(cfg.branding()) + "\n"
    )


def initialize(repo_root: Path, cfg: DevStampConfig) -> tuple[Path, Path]:
    config = repo_root / CONFIG_FILENAME
    template = repo_root / TEMPLATE_DIR / TEMPLATE_FILENAME
    for path in (config, template):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"{path.name} already exists")
        if path.resolve() != path.absolute():
            raise ValueError(f"unsafe configuration path: {path}")
    contents = config_text(cfg), template_text(cfg)
    template.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation and rollback of only our newly created file.
    with config.open("x", encoding="utf-8") as f:
        f.write(contents[0])
    try:
        with template.open("x", encoding="utf-8") as f:
            f.write(contents[1])
    except (OSError, ValueError):
        config.unlink()
        raise
    return config, template
