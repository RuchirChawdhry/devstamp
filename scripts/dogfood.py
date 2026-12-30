"""Build, install and exercise the actual wheel with a separate REUSE CLI."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(args, *, cwd=ROOT, env=None, code=0):
    print(">", " ".join(map(str, args)), flush=True)
    result = subprocess.run(
        list(map(str, args)), cwd=cwd, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180, check=False,
    )
    print(result.stdout, result.stderr, sep="", end="")
    assert result.returncode == code, (result.returncode, code)
    return result.stdout


def main():
    uv = shutil.which("uv")
    assert uv
    artifacts = ROOT / ".artifacts"
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dogfood-", dir=artifacts) as path:
        temp = Path(path)
        dist = temp / "dist"
        run([uv, "build", "--out-dir", dist])
        wheel = next(dist.glob("*.whl"))
        venv = temp / "venv"
        run([uv, "venv", venv])
        bindir = venv / ("Scripts" if os.name == "nt" else "bin")
        python = bindir / ("python.exe" if os.name == "nt" else "python")
        cli = bindir / ("devstamp.exe" if os.name == "nt" else "devstamp")
        run([uv, "pip", "install", "--python", python, wheel])
        reuse_venv = temp / "reuse"
        run([uv, "venv", reuse_venv])
        reuse_bin = reuse_venv / ("Scripts" if os.name == "nt" else "bin")
        reuse_python = reuse_bin / ("python.exe" if os.name == "nt" else "python")
        run([uv, "pip", "install", "--python", reuse_python, "reuse[charset-normalizer]==6.3.0"])
        exe = reuse_bin / ("reuse.exe" if os.name == "nt" else "reuse")
        env = {**os.environ, "DEVSTAMP_REUSE": str(exe), "PYTHONUTF8": "1",
               "PYTHONIOENCODING": "utf-8"}
        repo = temp / "example repo"
        repo.mkdir()
        run(["git", "init", "-q"], cwd=repo)
        files = {
            "main.py": "#!/usr/bin/env python3\nprint('hi')\n",
            "hello.ps1": "Write-Output 'hi'\n",
            "main.c": "int main(void){return 0;}\n",
            "app.ts": "console.log('hi');\n",
            "main.lua": "print('hi')\n",
            "legacy.py": "# Copyright 2010 Other Author\nprint('legacy')\n",
            "vendor/lib.py": "print('third-party')\n",
            "gen/auto.py": "print('generated')\n",
        }
        for name, data in files.items():
            file = repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(data, encoding="utf-8")
        run(["git", "add", "."], cwd=repo)
        index_before = run(["git", "ls-files", "-s"], cwd=repo)
        def dev(*args, code=0):
            return run([cli, *args], cwd=repo, env=env, code=code)
        dev("init", "--name", "Example Dev", "--email", "dev@example.com",
            "--github", "github.com/example", "--blog", "https://example.com", "--license", "MIT")
        dev("check", "main.py", code=1)
        chosen = ["main.py", "hello.ps1", "main.c", "app.ts", "main.lua"]
        dev("stamp", *chosen, "legacy.py")
        dev("check", *chosen)
        assert (repo / "main.py").read_text().startswith("#!/usr/bin/env python3\n")
        for name in chosen:
            assert "SPDX-License-Identifier: MIT" in (repo / name).read_text()
            assert "github.com/example" in (repo / name).read_text()
            assert "https://example.com" in (repo / name).read_text()
        for name in ("legacy.py", "vendor/lib.py", "gen/auto.py"):
            assert (repo / name).read_text() == files[name]
        before = {name: (repo / name).read_bytes() for name in chosen}
        dev("stamp", *chosen)
        assert all((repo / n).read_bytes() == before[n] for n in chosen)
        dev("stamp", "vendor/lib.py", code=1)
        dev("stamp", "gen/auto.py", code=1)
        assert run(["git", "ls-files", "-s"], cwd=repo) == index_before
        dev("init", "--name", "Different", "--license", "MIT", code=1)
        print("PASS: clean wheel, real REUSE, five languages, idempotence, exclusions, index.")


if __name__ == "__main__":
    sys.exit(main())
