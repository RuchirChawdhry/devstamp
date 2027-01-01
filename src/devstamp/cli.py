"""DevStamp CLI: explicit developer identity and source attribution."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated

from cyclopts import App, CycloptsError, Parameter
from loguru import logger
from rich.console import Console
from rich.text import Text
from ruamel.yaml import YAML

from . import __version__, gitutil, license_detect, profile, reuse
from . import config as config_mod
from .config import DevStampConfig

app = App(
    name="devstamp", version=f"devstamp {__version__}", help_format="plaintext",
    help="Explicit developer identity and language-aware attribution.",
    help_epilogue='Example workflow\n  devstamp init --name "Your Name"\n'
                  '  devstamp stamp --staged --dry-run\n  devstamp stamp --staged\n'
                  '  # Review and stage the updated files before checking\n  devstamp check --staged',
    default_parameter=Parameter(negative=False, show_default=False),
)
profiles = App(name="profile", help="Manage your reusable developer identity.")
app.command(profiles)

AuthorURL = Annotated[str | None, Parameter(name=["--github", "--url"], help="Primary author URL")]
Email = Annotated[str | None, Parameter(help="Public author email")]
Blog = Annotated[str | None, Parameter(help="Second author URL")]
Verbose = Annotated[bool, Parameter(name=["--verbose", "-v"], help="Log batch diagnostics to stderr")]
Staged = Annotated[bool, Parameter(help="Select staged sources only. Partial staging blocks the batch.")]
SourcePath = Annotated[str, Parameter(help="Files or directories (tracked by default)")]


@dataclass(frozen=True)
class Selection:
    command: str
    paths: tuple[str, ...]
    staged: bool
    verbose: bool
    include_untracked: bool = False
    dry_run: bool = False
    output: str = "text"


def _repository() -> Path:
    root = gitutil.get_repo_root(Path.cwd())
    if root is None:
        raise ValueError("not inside a Git repository")
    return root


@app.command
def init(
    *,
    name: Annotated[str | None, Parameter(help="Use a separate identity without saved contacts")] = None,
    email: Email = None,
    url: AuthorURL = None,
    blog: Blog = None,
    license_spdx: Annotated[str | None, Parameter(name="--license", help="Override license detection")] = None,
    from_profile: Annotated[bool, Parameter(show=False)] = False,
    global_config: Annotated[bool, Parameter(name="--global", help="Create a global YAML identity from Git")] = False,
    force: Annotated[bool, Parameter(help="Replace the global profile (with --global only)")] = False,
) -> int:
    """Initialize using your saved identity and detected license.

    --global writes the reusable YAML profile from Git without initializing a repository.
    Your name, email and enabled profile links can appear in public source headers.
    Contact overrides apply only to this repository.
    """
    if global_config:
        if from_profile or license_spdx is not None:
            raise ValueError("--global does not accept a repository license or --from-profile")
        git_name, git_email = profile.git_identity(Path.cwd())
        identity_name = name if name is not None else git_name
        if not identity_name:
            raise ValueError("Git user.name is not set; use --name or configure Git globally")
        cfg = DevStampConfig(name=identity_name, email=email if email is not None else git_email,
                             url=url, blog=blog)
        path = profile.profile_path()
        profile.save_profile(path, cfg, force=force)
        print(f"Saved global identity: {path}")
        print("Identity can appear in public headers. Review the YAML before stamping.")
        return 0
    if force:
        raise ValueError("--force is only supported with --global")
    root = _repository()
    if from_profile and any(v is not None for v in (name, email, url, blog)):
        raise ValueError("--from-profile cannot be combined with direct identity options")
    if license_spdx is None:
        license_spdx, source = license_detect.detect_license(root)
        print(f"Detected license: {license_spdx} ({source})")
    if name is None:
        cfg = profile.load_profile(profile.profile_path())
        cfg.license_spdx = license_spdx
        for field, value in (("email", email), ("url", url), ("blog", blog)):
            if value is not None:
                setattr(cfg, field, value)
        print("Using saved identity profile.")
    else:
        cfg = DevStampConfig(name=name, email=email, url=url, blog=blog, license_spdx=license_spdx)
    for path in config_mod.initialize(root, cfg):
        print(f"wrote {path}")
    return 0


@profiles.command(name="set")
def set_profile(
    *, name: str, email: Email = None, url: AuthorURL = None, blog: Blog = None,
    force: Annotated[bool, Parameter(help="Replace the saved identity")] = False,
) -> int:
    """Save an identity without a default repository license."""
    path = profile.profile_path()
    profile.save_profile(path, DevStampConfig(name=name, email=email, url=url, blog=blog), force=force)
    print(f"Saved identity profile: {path}")
    return 0


@profiles.command(name="show")
def show_profile() -> int:
    """Show the saved identity."""
    print(profile.display_profile(profile.read_profile(profile.profile_path())), end="")
    return 0


def _header_matches(source: str, cfg: DevStampConfig) -> bool:
    """Read only the initial comment header; never match strings in program bodies."""
    lines = source.splitlines()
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


@dataclass(frozen=True)
class Finding:
    status: str
    reason: str


REASONS = {
    "matching_header": "",
    "missing_header": "no DevStamp header",
    "protected_notice": "existing notice or generation marker",
    "excluded_path": "excluded by path policy",
    "jinja_template": "Jinja template ignored",
    "unsupported_source": "unsupported source type",
    "unsafe_path": "unsafe or missing path",
    "untracked": "untracked file requires explicit ownership",
    "ignored": "ignored by Git",
    "nested_repository": "nested repository",
    "unreadable": "not a readable UTF-8 source file",
    "partial_stage": "partially staged or modified after staging",
}


def _inspect(path: Path, root: Path, cfg: DevStampConfig, *, allow_new: bool,
             staged: bool, explicit: bool) -> Finding:
    skip = "error" if explicit else "excluded"
    if not path.is_relative_to(root) or not gitutil.safe_path(path, root):
        return Finding("error" if staged or explicit else "excluded", "unsafe_path")
    if path.is_file() and gitutil.is_jinja_template(path):
        return Finding("excluded", "jinja_template")
    if gitutil.is_excluded_path(path, root):
        return Finding(skip, "excluded_path")
    if not path.is_file() or path.suffix.lower() not in gitutil.SUPPORTED:
        return Finding(skip, "unsupported_source")
    if not gitutil.is_tracked(path, root):
        if not allow_new:
            return Finding("error", "untracked")
        if gitutil.is_ignored(path, root):
            return Finding("error", "ignored")
        if gitutil.get_repo_root(path.parent) != root:
            return Finding("error", "nested_repository")
    if staged and gitutil.has_unstaged_changes(path, root):
        return Finding("error", "partial_stage")
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return Finding("error", "unreadable")
    if "\x00" in source:
        return Finding("error", "unreadable")
    if _header_matches(source, cfg):
        return Finding("matching", "matching_header")
    if reuse.has_reuse_info(source):
        return Finding("preserved", "protected_notice")
    return Finding("missing", "missing_header")


def _select_targets(args: Selection, root: Path, cfg: DevStampConfig) -> dict[Path, Finding]:
    include_new = args.include_untracked
    if args.staged and (args.paths or include_new):
        raise ValueError("use --staged alone or supply paths without --staged")
    if not args.staged and not args.paths:
        raise ValueError(f"specify source paths or run devstamp {args.command} --staged")

    owned = {Path(item).as_posix() for item in cfg.owned_paths}
    candidates: dict[Path, bool] = {}  # Explicit selections take priority over directory scans.
    findings = {}
    if args.staged:
        for path in gitutil.staged_files(root):
            if gitutil.is_jinja_template(path):
                findings[path] = Finding("excluded", "jinja_template")
            elif gitutil.is_excluded_path(path, root):
                findings[path] = Finding("excluded", "excluded_path")
            elif path.suffix.lower() not in gitutil.SUPPORTED:
                findings[path] = Finding("excluded", "unsupported_source")
            else:
                candidates[path] = False
    else:
        for raw in args.paths:
            path = gitutil.lexical_path(raw)
            if (gitutil.safe_path(path, root) and not gitutil.is_excluded_path(path, root)
                    and path.is_dir()):
                for child in gitutil.list_tracked_files(path, root):
                    candidates.setdefault(child, False)
                if include_new or args.command == "check":
                    for item in sorted(owned):
                        child = gitutil.lexical_path(str(root / item))
                        if child.is_relative_to(path):
                            candidates.setdefault(child, False)
            else:
                candidates[path] = True

    for path, explicit in candidates.items():
        configured = path.is_relative_to(root) and path.relative_to(root).as_posix() in owned
        findings[path] = _inspect(
            path, root, cfg, staged=args.staged, explicit=explicit,
            allow_new=configured or (explicit and (include_new or args.command == "check")),
        )
    return findings


def _write_result(output: str, outcome: str, reason: str, findings: dict[Path, Finding], root: Path | None):
    files = [
        {"path": p.relative_to(root).as_posix() if root and p.is_relative_to(root) else None,
         "status": item.status, "reason": item.reason}
        for p, item in findings.items()
    ]
    counts = Counter(item.status for item in findings.values())
    report = {
        "outcome": outcome, "reason": reason,
        "counts": {k: counts[k] for k in ("matching", "missing", "preserved", "excluded", "error")},
        "files": files,
    }
    if output == "yaml":
        yaml = YAML(typ="safe", pure=True)
        yaml.default_flow_style = False
        yaml.sort_base_mapping_type_on_output = False
        yaml.dump(report, sys.stdout)
    else:
        print(json.dumps(report))


def _report(findings: dict[Path, Finding], root: Path, *, stamp: bool, dry: bool,
            blocked: bool, staged: bool) -> None:
    counts = Counter(item.status for item in findings.values())
    action = "would stamp" if dry else "stamped"
    mismatch = counts["missing"] or counts["preserved"]
    stream = sys.stderr if blocked or (not stamp and mismatch) else sys.stdout
    console = Console(file=stream, highlight=False)
    styles = {"error": "bold red", "preserved": "yellow", "excluded": "dim",
              "matching": "green", "missing": "red", "stamped": "bold green", "would stamp": "cyan"}
    for path, item in findings.items():
        label = item.status
        detail = REASONS[item.reason]
        if stamp and item.status == "missing" and not blocked:
            label, detail = action, ""
        name = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
        row = Text(f"{label:12}", style=styles[label])
        row.append(f" {name}", style="default")
        if detail:
            row.append(f"  ({detail})", style="dim")
        console.print(row, soft_wrap=True)
    labels = ["missing", "matching", "preserved", "excluded"]
    if counts["error"]:
        labels.append("error")
    summary = [f"{counts[k]} {k}" for k in labels]
    if stamp and not blocked:
        summary[0] = f"{counts['missing']} stamped" if not dry else f"Would stamp {counts['missing']}"
    console.print(Text(", ".join(summary), style="bold"), soft_wrap=True)
    if any(item.reason == "partial_stage" for item in findings.values()):
        print("Review git diff and reconcile staged changes before retrying.", file=stream)
    if counts["preserved"]:
        print("Review ownership. Preserved files fail strict check and stay unchanged.", file=stream)
    if blocked and stamp:
        print("Batch blocked. No files changed.", file=stream)
    elif dry:
        print("Dry run complete. No files changed.", file=stream)
    elif stamp and counts["missing"]:
        print("Git index unchanged. Review the diff before staging the updated files.", file=stream)
    if staged and not blocked and not (mismatch or counts["matching"]):
        print("No eligible staged source files.", file=stream)


def _stamp(files: list[Path], root: Path, cfg: DevStampConfig) -> None:
    result = reuse.annotate(
        files, license_spdx=cfg.license_spdx, copyright_holder=cfg.copyright_line(),
        template_name="devstamp", repo_root=root, year=str(datetime.now().year),
    )
    if result.returncode:
        raise ValueError(f"REUSE annotate failed (exit {result.returncode}): {result.stderr}")
    missing = [p.relative_to(root) for p in files
               if not _header_matches(p.read_text(encoding="utf-8-sig"), cfg)]
    if missing:
        raise ValueError("REUSE did not produce verified headers: " + ", ".join(map(str, missing)))


def _stamp_single_from_global(path: Path, root: Path, cfg: DevStampConfig) -> None:
    """Use a temporary REUSE project; never initialize the selected repository."""
    if not gitutil.safe_path(path, root) or not path.is_file():
        raise ValueError("unsafe source path")
    original = path.read_bytes()
    source = original.decode("utf-8-sig")
    if _header_matches(source, cfg) or reuse.has_reuse_info(source):
        raise ValueError("source changed during selection; retry")
    mode = stat.S_IMODE(path.stat().st_mode)
    if not os.access(path, os.W_OK):
        raise ValueError("source is not writable")

    # REUSE resolves custom templates relative to its project root. Isolate
    # both the source copy and template so no .reuse files are left in the repo.
    with tempfile.TemporaryDirectory(prefix="devstamp-single-") as directory:
        scratch = Path(directory)
        template = scratch / config_mod.TEMPLATE_DIR / config_mod.TEMPLATE_FILENAME
        template.parent.mkdir(parents=True)
        template.write_text(config_mod.template_text(cfg), encoding="utf-8")
        candidate = scratch / path.name
        candidate.write_bytes(original)
        _stamp([candidate], scratch, cfg)
        updated = candidate.read_bytes()
    if not gitutil.safe_path(path, root) or path.read_bytes() != original:
        raise ValueError("source changed during stamping; retry")
    fd, name = tempfile.mkstemp(prefix=".devstamp-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(updated)
        temporary.chmod(mode)
        if not gitutil.safe_path(path, root) or path.read_bytes() != original:
            raise ValueError("source changed during stamping; retry")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _run_sources(args: Selection, root: Path, cfg: DevStampConfig, *,
                 global_fallback: bool = False) -> int:
    stamp = args.command == "stamp"
    dry = args.dry_run
    if stamp and not global_fallback:
        template = root / config_mod.TEMPLATE_DIR / config_mod.TEMPLATE_FILENAME
        if not gitutil.safe_path(template, root) or (
            template.read_text(encoding="utf-8") != config_mod.template_text(cfg)
        ):
            raise ValueError("missing, unsafe or stale DevStamp REUSE template; review configuration")
    if args.verbose:
        logger.info("{} selection={} dry_run={}", args.command,
                    "staged" if args.staged else "paths", dry)
    findings = _select_targets(args, root, cfg)
    if args.verbose:
        logger.info("Inspected {} path{}: {}", len(findings), "" if len(findings) == 1 else "s",
                    dict(Counter(item.status for item in findings.values())))
    statuses = {item.status for item in findings.values()}
    if "error" in statuses:
        outcome, reason = "error", "selection_failed"
    elif not statuses - {"excluded"}:
        # A batch containing only ignored Jinja/non-source files is a successful
        # no-op; retain the normal empty-path error for other path selections.
        has_jinja = any(item.reason == "jinja_template" for item in findings.values())
        outcome, reason = ("empty" if args.staged or has_jinja else "error"), "no_eligible_files"
    elif not stamp and statuses & {"missing", "preserved"}:
        outcome, reason = "mismatch", "header_mismatch"
    else:
        outcome, reason = "ok", "completed"

    if args.output != "text":
        _write_result(args.output, outcome, reason, findings, root)
    else:
        if stamp and not dry and outcome == "ok":
            files = [p for p, item in findings.items() if item.status == "missing"]
            if files:
                if global_fallback:
                    _stamp_single_from_global(files[0], root, cfg)
                else:
                    _stamp(files, root, cfg)
        _report(findings, root, stamp=stamp, dry=dry, blocked=outcome == "error", staged=args.staged)
        if reason == "no_eligible_files" and not args.staged:
            if outcome == "empty":
                print("No eligible source files; Jinja templates ignored.")
            else:
                print("error: no eligible source files", file=sys.stderr)
    return int(outcome in {"error", "mismatch"})


ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


def _execute(args: Selection) -> int:
    reason = "repository_error"
    try:
        root = _repository()
        reason = "configuration_error"
        config_path = root / config_mod.CONFIG_FILENAME
        global_fallback = False
        if config_path.exists() or config_path.is_symlink():
            if not gitutil.safe_path(config_path, root):
                raise ValueError("missing or unsafe .devstamp.toml; run devstamp init")
            cfg = config_mod.load_config(root)
            if cfg is None:
                raise ValueError("run devstamp init first")
        else:
            # Deliberately limit implicit global identity to one concrete file.
            # Directories, multiple paths and --staged must be opted in per repo.
            candidate = (gitutil.lexical_path(args.paths[0])
                         if len(args.paths) == 1 and not args.staged else None)
            if (candidate is None or not gitutil.safe_path(candidate, root)
                    or not candidate.is_file()):
                raise ValueError("missing or unsafe .devstamp.toml; run devstamp init")
            cfg = profile.load_profile(profile.profile_path())
            try:
                cfg.license_spdx, _ = license_detect.detect_license(root)
            except ValueError as exc:
                raise ValueError(f"{exc}; run devstamp init with an explicit --license") from exc
            cfg.validate()
            global_fallback = True
        reason = "selection_failed"
        return _run_sources(args, root, cfg, global_fallback=global_fallback)
    except ERRORS:
        if args.output == "text":
            raise
        _write_result(args.output, "error", reason, {}, None)
        return 1


@app.command(
    usage="devstamp stamp <path>... [--include-untracked] [--dry-run] [-v]\n"
          "       devstamp stamp --staged [--dry-run] [-v]",
    help_epilogue="Examples\n  devstamp stamp src/\n  devstamp stamp main.py utils.py\n"
                  "  devstamp stamp --staged --dry-run\n  devstamp stamp . --dry-run",
)
def stamp(
    *paths: SourcePath,
    staged: Staged = False,
    include_untracked: Annotated[bool, Parameter(help="Allow named or configured untracked files you own")] = False,
    dry_run: Annotated[bool, Parameter(help="Preview without writing or running REUSE")] = False,
    verbose: Verbose = False,
) -> int:
    """Add headers using external REUSE."""
    return _execute(Selection("stamp", paths, staged, verbose, include_untracked, dry_run))


@app.command(
    usage="devstamp check <path>... [--json | --yaml] [-v]\n"
          "       devstamp check --staged [--json | --yaml] [-v]",
    help_epilogue="Examples\n  devstamp check src/\n  devstamp check --staged --json\n"
                  "  devstamp check . --yaml",
)
def check(
    *paths: SourcePath,
    staged: Staged = False,
    as_json: Annotated[bool, Parameter(name="--json", help="Write a JSON report")] = False,
    as_yaml: Annotated[bool, Parameter(name="--yaml", help="Write a YAML report")] = False,
    verbose: Verbose = False,
) -> int:
    """Check exact headers without writing files."""
    if as_json and as_yaml:
        raise ValueError("choose only one of --json and --yaml")
    output = "json" if as_json else "yaml" if as_yaml else "text"
    return _execute(Selection("check", paths, staged, verbose, output=output))


def main(argv: list[str] | None = None) -> int:
    try:
        result = app(argv, exit_on_error=False, result_action="return_value")
        if result is None:  # Help or version
            raise SystemExit(0)
        return result
    except CycloptsError as exc:
        raise SystemExit(2) from exc
    except ERRORS as exc:
        Console(stderr=True).print(Text(f"error: {exc}", style="bold red"), soft_wrap=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
