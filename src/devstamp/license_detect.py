"""Conservative offline repository license detection.

Fingerprints derived from SPDX License List v3.26.0, not filename guesses:
https://github.com/spdx/license-list-data/tree/v3.26.0/text
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

from .gitutil import safe_path

_TITLES = {
    "mit license", "bsd 2-clause license", "bsd 3-clause license",
    "bsd 2-clause \"simplified\" license", "bsd 3-clause \"new\" or \"revised\" license",
    "isc license", "0bsd license", "zero clause bsd license", "zlib license",
}
_LICENSE_FILE = re.compile(r"^(license|licence|copying)(?:[._-].*)?$", re.IGNORECASE)


def fingerprint(text: str) -> str:
    """Ignore leading license titles, copyright holders and whitespace only."""
    lines = text.lstrip("\ufeff").splitlines()
    while lines:
        line = lines[0].strip()
        if (not line or line.lower().rstrip(":") in _TITLES or
                re.match(r"^copyright\s+(?:\(c\)\s*|©\s*|\d{4}\b)", line, re.IGNORECASE)):
            lines.pop(0)
        else:
            break
    normalized = " ".join(" ".join(lines).split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


# Generated from the full canonical texts (including all substantive terms).
_FINGERPRINTS = {
    "05d9f1a0af61535887a399e161c9d14d1f898043b61d05fe4854ed8c6460179c": "CC0-1.0",
    "0ffddef9e48f8a09aed5caf2d44f7ba1c1be2d9b8e0a6f693b1635b2d5566645": "Apache-2.0",
    "1fc595850815e2afbaf6b3aa49edaa2fb51a99028bc3a78d0ebe834ead586914": "0BSD",
    "2069c208cba553e43cd0b730df8a0c10bf1b1101b96f661e2f1307c73b9722e3": "Unlicense",
    "444399c3da8f18f32878c6f8b7348110f33985558ca7abe98d4c8ed26f013109": "Zlib",
    "59d8f0ba87ad9a2f1a431123c8d16646e5b89ba53653e818f16d136d77263c99": "Apache-2.0",
    "70435d703f5e4bdca9a1fa6b9291501b0dd850d2ad5457b491ce936217b1e063": "BSD-3-Clause",
    "971850f7f84e5dc88bd6b52e0d0c1fbffdaec4eae2fd311b1511d42bf7855c51": "BSD-2-Clause",
    "b5ae9dd7ed223a4abad7b534db90a1b14e2758916cd21fb01e4c690d8104503e": "ISC",
    "e8ba82e63ba908724aaee6043943c5a2629b9ebf1af581ea0eea19a713123685": "MPL-2.0",
    "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5": "MIT",
}

# Metadata can specify a single known SPDX identifier unambiguously.
_KNOWN = set(_FINGERPRINTS.values()) | {
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later",
    "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later",
    "AGPL-3.0-only", "AGPL-3.0-or-later", "BSL-1.0",
}


def _read(path: Path, root: Path) -> str:
    if not safe_path(path, root) or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError(f"unsafe or unsupported license evidence: {path.name}; specify --license")
    return path.read_text(encoding="utf-8-sig")


def detect_license(root: Path) -> tuple[str, str]:
    """Return the single detected license and evidence; fail closed on uncertainty."""
    evidence: dict[str, str] = {}
    for path in sorted(root.iterdir()):
        if not _LICENSE_FILE.fullmatch(path.name):
            continue
        matched = _FINGERPRINTS.get(fingerprint(_read(path, root)))
        if not matched:
            raise ValueError(f"unrecognized license text in {path.name}; specify --license")
        evidence[path.name] = matched

    for name in ("pyproject.toml", "package.json"):
        path = root / name
        if not path.exists() and not path.is_symlink():
            continue
        data = _read(path, root)
        if name == "pyproject.toml":
            raw = tomllib.loads(data).get("project", {}).get("license")
            if isinstance(raw, dict):
                # Legacy PEP 621 {file = ...}: only trust the already matched root file.
                if "file" in raw and raw["file"] in evidence:
                    raw = evidence[raw["file"]]
                else:
                    raw = raw.get("text", "")
        else:
            raw = json.loads(data).get("license")
            if isinstance(raw, str) and raw.startswith("SEE LICENSE IN "):
                raw = evidence.get(raw.removeprefix("SEE LICENSE IN "), "")
        if raw is None:
            continue
        if not isinstance(raw, str) or raw not in _KNOWN:
            raise ValueError(f"ambiguous or unsupported license in {name}; specify --license")
        evidence[name] = raw

    # REUSE's LICENSES directory lists available license texts, not which applies.
    if not evidence:
        raise ValueError("could not detect repository license; specify --license <SPDX identifier>")
    if len(set(evidence.values())) != 1:
        details = ", ".join(f"{name}: {license_id}" for name, license_id in evidence.items())
        raise ValueError(f"conflicting repository licenses ({details}); specify --license")
    return next(iter(evidence.values())), ", ".join(evidence)
