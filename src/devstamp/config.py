"""Read and write explicit per-repository DevStamp identity."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

CONFIG_FILENAME = ".devstamp.yml"
TEMPLATE_DIR = ".reuse/templates"
TEMPLATE_FILENAME = "devstamp.jinja2"
LINK_KEYS = ("website", "linkedin", "pypi", "npm", "luarocks", "nuget")


def _yaml() -> YAML:
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.sort_base_mapping_type_on_output = False
    return yaml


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
    content = path.read_text(encoding="utf-8-sig")
    try:
        data = _yaml().load(content)
    except YAMLError as exc:
        raise ValueError("invalid DevStamp configuration YAML") from exc
    if not isinstance(data, dict) or not data:
        raise ValueError("DevStamp configuration must be a nonempty YAML mapping")
    identity = data.get("identity", {})
    license_data = data.get("license", {})
    ownership = data.get("ownership", {})
    if not all(isinstance(section, dict) for section in (identity, license_data, ownership)):
        raise ValueError("identity, license and ownership must be YAML mappings")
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
    identity = {"name": cfg.name}
    for key, value in (("email", cfg.email), ("url", cfg.url), ("blog", cfg.blog)):
        if value:
            identity[key] = value
    data = {"identity": identity}
    if cfg.links:
        data["links"] = {key: cfg.links[key] for key in LINK_KEYS if key in cfg.links}
    data["license"] = {"spdx": cfg.license_spdx}
    if cfg.owned_paths:
        data["ownership"] = {"include": list(cfg.owned_paths)}
    stream = io.StringIO()
    _yaml().dump(data, stream)
    return stream.getvalue()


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
