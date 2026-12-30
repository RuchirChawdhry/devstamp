"""DevStamp CLI: explicit developer identity and source attribution."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, gitutil, reuse
from . import config as config_mod
from .config import DevStampConfig


def _cmd_init(args: argparse.Namespace, root: Path) -> int:
    cfg = DevStampConfig(
        name=args.name, email=args.email, url=args.url, blog=args.blog, license_spdx=args.license
    )
    for path in config_mod.initialize(root, cfg):
        print(f"wrote {path}")
    return 0


def _resolve_stamp_targets(
    paths: list[str], root: Path, cfg: DevStampConfig, include_untracked: bool
) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    errors: list[str] = []
    owned = {str(Path(p).as_posix()) for p in cfg.owned_paths}
    for raw in paths:
        path = gitutil.lexical_path(raw)
        if not gitutil.safe_path(path, root) or gitutil.is_excluded_path(path, root):
            errors.append(f"unsafe, missing, or excluded path: {raw}")
            continue
        if path.is_dir():
            candidates = gitutil.list_tracked_files(path, root)
            if include_untracked:
                for item in owned:
                    p = gitutil.lexical_path(str(root / item))
                    if p.is_relative_to(path):
                        candidates.append(p)
        else:
            candidates = [path]
        for f in candidates:
            if not gitutil.safe_path(f, root) or gitutil.is_excluded_path(f, root):
                if not path.is_dir():
                    errors.append(f"unsafe or excluded file: {f}")
                continue
            if not f.is_file() or f.suffix.lower() not in gitutil.SUPPORTED:
                if not path.is_dir():
                    errors.append(f"unsupported source file: {f}")
                continue
            if not gitutil.is_tracked(f, root):
                explicit = f.relative_to(root).as_posix() in owned or (
                    include_untracked and f == path
                )
                if not explicit or gitutil.is_ignored(f, root):
                    errors.append(f"untracked file requires explicit ownership: {f}")
                    continue
                if gitutil.get_repo_root(f.parent) != root:
                    errors.append(f"nested repository: {f}")
                    continue
            try:
                f.read_bytes().decode("utf-8-sig")
            except (OSError, UnicodeDecodeError):
                errors.append(f"not a readable UTF-8 source file: {f}")
                continue
            if f not in files:
                files.append(f)
    return files, errors


def _header_matches(path: Path, cfg: DevStampConfig) -> bool:
    """Read only the initial comment header; never match strings in program bodies."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    values: list[str] = []
    in_block = False
    for i, line in enumerate(lines[:60]):
        line = line.strip()
        if not line or (i == 0 and line.startswith("#!")) or (
            i < 2 and re.match(r"^#.*coding[:=]", line)
        ):
            continue
        if in_block:
            if line.endswith(("*/", "]]")):
                line = line[:-2].strip()
                in_block = False
            line = line.lstrip("*").strip()
        elif line.startswith(("/*", "--[[")):
            n = 2 if line.startswith("/*") else 4
            line = line[n:].strip()
            if line.endswith(("*/", "]]")):
                line = line[:-2].strip()
            else:
                in_block = True
        elif line.startswith(("#", "//", "--")):
            line = re.sub(r"^(#|//|--)\s*", "", line)
        else:
            break
        if line:
            values.append(line)
    expected = ["SPDX-License-Identifier: " + cfg.license_spdx, *cfg.branding()]
    for i, line in enumerate(values):
        if not re.fullmatch(
            r"SPDX-FileCopyrightText:\s+\d{4}(?:-\d{4})?\s+"
            + re.escape(cfg.copyright_line()), line
        ):
            continue
        j = i + 1
        while j < len(values) and values[j].startswith("SPDX-FileContributor:"):
            j += 1
        if values[j:j + len(expected)] == expected:
            return True
    return False


def _cmd_stamp(args: argparse.Namespace, root: Path, cfg: DevStampConfig) -> int:
    template = root / config_mod.TEMPLATE_DIR / config_mod.TEMPLATE_FILENAME
    if not gitutil.safe_path(template, root) or (
        template.read_text(encoding="utf-8") != config_mod.template_text(cfg)
    ):
        raise ValueError("missing, unsafe or stale DevStamp REUSE template; review configuration")
    files, errors = _resolve_stamp_targets(args.paths, root, cfg, args.include_untracked)
    if errors or not files:
        raise ValueError("; ".join(errors) or "no eligible source files")
    to_stamp = [f for f in files if not reuse.has_reuse_info(f)]
    for f in files:
        if f not in to_stamp:
            print(f"skipping existing notice: {f.relative_to(root)}")
    if not to_stamp:
        return 0
    result = reuse.annotate(
        to_stamp, license_spdx=cfg.license_spdx, copyright_holder=cfg.copyright_line(),
        template_name="devstamp", repo_root=root, year=str(datetime.now().year),
    )
    if result.returncode:
        raise ValueError(f"REUSE annotate failed (exit {result.returncode}): {result.stderr}")
    if result.stdout:
        print(result.stdout.rstrip())
    missing = [f.relative_to(root) for f in to_stamp if not _header_matches(f, cfg)]
    if missing:
        raise ValueError("REUSE did not produce verified headers: " + ", ".join(map(str, missing)))
    print(f"Stamped {len(to_stamp)} file(s).")
    return 0


def _cmd_check(args: argparse.Namespace, root: Path, cfg: DevStampConfig) -> int:
    files, errors = _resolve_stamp_targets(args.paths, root, cfg, True)
    if errors or not files:
        raise ValueError("; ".join(errors) or "no eligible source files")
    missing = [f.relative_to(root) for f in files if not _header_matches(f, cfg)]
    if missing:
        print("Missing or incorrect DevStamp header:", file=sys.stderr)
        for f in missing:
            print(f"  {f}", file=sys.stderr)
        return 1
    print(f"OK: {len(files)} file(s) have correct branding.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devstamp", description="Explicit developer identity and language-aware attribution."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Initialize identity and REUSE template")
    init.add_argument("--name", required=True)
    init.add_argument("--email")
    init.add_argument("--github", "--url", dest="url", help="GitHub or primary author URL")
    init.add_argument("--blog", help="Second author URL")
    init.add_argument("--license", required=True, help="Actual SPDX license of your source")
    stamp = sub.add_parser("stamp", help="Add headers using external REUSE")
    stamp.add_argument("paths", nargs="+")
    stamp.add_argument("--include-untracked", action="store_true",
                       help="Allow explicitly named untracked files; not ignored files")
    check = sub.add_parser("check", help="Read-only exact header check")
    check.add_argument("paths", nargs="+")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        root = gitutil.get_repo_root(Path.cwd())
        if root is None:
            raise ValueError("not inside a Git repository")
        if args.command == "init":
            return _cmd_init(args, root)
        path = root / config_mod.CONFIG_FILENAME
        if not gitutil.safe_path(path, root):
            raise ValueError("missing or unsafe .devstamp.toml; run devstamp init")
        cfg = config_mod.load_config(root)
        if cfg is None:
            raise ValueError("run devstamp init first")
        if args.command == "stamp":
            return _cmd_stamp(args, root, cfg)
        return _cmd_check(args, root, cfg)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
