"""Git file selection and conservative path safety."""
from __future__ import annotations

import fnmatch
import stat
import subprocess
from pathlib import Path

EXCLUDED_DIRNAMES = {
    "vendor", "vendored", "third_party", "third-party", "node_modules", ".venv",
    "venv", "env", ".git", ".reuse", "dist", "build", "target", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "generated", "gen", ".artifacts",
    "thirdparty", "external", "deps", "dependencies", "bin", "obj", "testdata", "fixtures",
}
EXCLUDED_FILE_PATTERNS = {
    "*.min.js", "*.min.css", "*.generated.*", "*.g.js", "*.pb.go",
    "*_pb2.py", "*.designer.cs", "*.g.cs", "*.g.i.cs",
}
SUPPORTED = {
    ".py", ".ps1", ".psm1", ".sh", ".bash", ".js", ".jsx", ".ts", ".tsx",
    ".mjs", ".cjs", ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".go", ".rs",
    ".lua", ".java", ".kt", ".kts",
}


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "--literal-pathspecs", *args], cwd=cwd,
        capture_output=True, timeout=30, check=False,
    )


def get_repo_root(start: Path) -> Path | None:
    result = _run_git(["rev-parse", "--show-toplevel"], cwd=start)
    if result.returncode != 0:
        return None
    return Path(result.stdout.decode("utf-8").strip()).resolve()


def is_tracked(path: Path, repo_root: Path) -> bool:
    rel = path.relative_to(repo_root).as_posix()
    result = _run_git(["ls-files", "--error-unmatch", "--", rel], cwd=repo_root)
    return result.returncode == 0


def is_ignored(path: Path, repo_root: Path) -> bool:
    rel = path.relative_to(repo_root).as_posix()
    return _run_git(["check-ignore", "-q", "--", rel], cwd=repo_root).returncode == 0


def list_tracked_files(directory: Path, repo_root: Path) -> list[Path]:
    rel = directory.relative_to(repo_root).as_posix()
    result = _run_git(["ls-files", "-z", "--", rel], cwd=repo_root)
    if result.returncode != 0:
        raise ValueError("git ls-files failed")
    return [repo_root / p.decode("utf-8") for p in result.stdout.split(b"\0") if p]


def lexical_path(raw: str) -> Path:
    # abspath normalizes .. without resolving symlinks or junctions.
    import os
    return Path(os.path.abspath(raw))


def safe_path(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
        current = root
        for part in rel.parts:
            current /= part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or (
                getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            ):
                return False
        if path.resolve() != path:
            return False
        return not (path.is_file() and path.stat().st_nlink > 1)
    except (OSError, ValueError):
        return False


def is_excluded_path(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    return any(p.lower() in EXCLUDED_DIRNAMES for p in parts) or any(
        fnmatch.fnmatch(path.name.lower(), pattern) for pattern in EXCLUDED_FILE_PATTERNS
    )
