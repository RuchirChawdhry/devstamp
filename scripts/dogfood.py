"""Build, install and exercise the actual wheel with a separate REUSE CLI."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ruamel.yaml import YAML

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
               "PYTHONIOENCODING": "utf-8", "DEVSTAMP_PROFILE": str(temp / "devstamp.yml")}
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
            "main.py.jinja": "{{ project_name }}\n",
            "config.JINJA": "{% if enabled %}true{% endif %}\n",
        }
        for name, data in files.items():
            file = repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(data, encoding="utf-8")
        shutil.copyfile(ROOT / "LICENSE", repo / "LICENSE")
        run(["git", "add", "."], cwd=repo)
        index_before = run(["git", "ls-files", "-s"], cwd=repo)
        def dev(*args, code=0):
            return run([cli, *args], cwd=repo, env=env, code=code)
        git_profile = temp / "gitconfig"
        git_profile.write_text("[user]\n  name = Example Dev\n  email = dev@example.com\n")
        env["GIT_CONFIG_GLOBAL"] = str(git_profile)
        run([cli, "init", "--global"], cwd=temp, env=env)
        location = Path(env["DEVSTAMP_PROFILE"])
        yaml = YAML(typ="safe")
        data = yaml.load(location.read_text())
        assert all(v is False for v in data["options"].values())
        data["identity"]["url"] = "github.com/example"
        data["handles"].update(blog="https://example.com", pypi="https://pypi.org/user/example/",
                               nuget="https://www.nuget.org/profiles/example")
        data["options"].update(blog=True, pypi=True)
        with location.open("w", encoding="utf-8") as f:
            yaml.dump(data, f)
        dev("profile", "show")
        dev("init")
        dev("check", "main.py", code=1)
        chosen = ["main.py", "hello.ps1", "main.c", "app.ts", "main.lua"]
        before = {name: (repo / name).read_bytes() for name in files}
        assert "Would stamp 5" in dev("stamp", "--staged", "--dry-run")
        assert all((repo / name).read_bytes() == data for name, data in before.items())
        assert run(["git", "ls-files", "-s"], cwd=repo) == index_before
        report = json.loads(dev("check", "--staged", "--json", code=1))
        yaml_report = dev("check", "--staged", "--yaml", "-v", code=1)
        assert YAML(typ="safe").load(yaml_report) == report
        assert report["counts"] == {
            "missing": 5, "matching": 0, "preserved": 1, "excluded": 5, "error": 0,
        }
        # Mix partial staging and another clean staged source: fail before any write.
        (repo / "main.py").write_text("#!/usr/bin/env python3\nprint('unstaged')\n")
        dev("stamp", "--staged", code=1)
        assert "SPDX-" not in (repo / "hello.ps1").read_text()
        (repo / "main.py").write_text(files["main.py"], encoding="utf-8")
        # Staged selection must skip legacy attribution, vendor and generated files.
        dev("stamp", "--staged")
        assert json.loads(dev("check", "--json", *chosen))["outcome"] == "ok"
        dev("check", *chosen)
        assert (repo / "main.py").read_text().startswith("#!/usr/bin/env python3\n")
        for name in chosen:
            assert "SPDX-License-Identifier: MIT" in (repo / name).read_text()
            assert "github.com/example" in (repo / name).read_text()
            assert "https://example.com" in (repo / name).read_text()
            assert "https://pypi.org/user/example/" in (repo / name).read_text()
            assert "https://www.nuget.org/profiles/example" not in (repo / name).read_text()
        for name in ("legacy.py", "vendor/lib.py", "gen/auto.py", "main.py.jinja", "config.JINJA"):
            assert (repo / name).read_text() == files[name]
        before = {name: (repo / name).read_bytes() for name in chosen}
        dev("stamp", *chosen)
        assert all((repo / n).read_bytes() == before[n] for n in chosen)
        dev("stamp", "vendor/lib.py", code=1)
        dev("stamp", "gen/auto.py", code=1)
        dev("stamp", "main.py.jinja", "config.JINJA")
        check_templates = json.loads(dev("check", "--json", "main.py.jinja", "config.JINJA"))
        assert check_templates["outcome"] == "empty"
        assert all(f["reason"] == "jinja_template" for f in check_templates["files"])
        assert all((repo / name).read_text() == files[name]
                   for name in ("main.py.jinja", "config.JINJA"))
        assert run(["git", "ls-files", "-s"], cwd=repo) == index_before
        dev("check", "--staged", code=1)
        run(["git", "add", "--", *chosen], cwd=repo)
        # Existing third-party attribution should not be rewritten; its strict
        # personal-branding check still fails unless excluded by path selection.
        dev("check", *chosen)
        dev("init", "--name", "Different", "--license", "MIT", code=1)
        second = temp / "second repo"
        second.mkdir()
        run(["git", "init", "-q"], cwd=second)
        shutil.copyfile(ROOT / "tests/fixtures/licenses/Apache-2.0.txt", second / "LICENSE")
        single = second / "single.py"
        single.write_text("print('global fallback')\n", encoding="utf-8")
        run(["git", "add", "--", single.name], cwd=second)
        original = single.read_bytes()
        index = run(["git", "ls-files", "-s"], cwd=second)
        run([cli, "stamp", ".", "--dry-run"], cwd=second, env=env, code=1)
        run([cli, "stamp", single.name, "--dry-run"], cwd=second, env=env)
        assert single.read_bytes() == original
        run([cli, "stamp", single.name], cwd=second, env=env)
        assert "SPDX-License-Identifier: Apache-2.0" in single.read_text()
        assert "Example Dev" in single.read_text()
        assert not (second / ".devstamp.toml").exists()
        assert not (second / ".reuse").exists()
        assert run(["git", "ls-files", "-s"], cwd=second) == index
        run([cli, "check", single.name], cwd=second, env=env)
        run(["git", "add", "--", single.name], cwd=second)
        run([cli, "init"], cwd=second, env=env)
        assert 'spdx = "Apache-2.0"' in (second / ".devstamp.toml").read_text()
        assert 'name = "Example Dev"' in (second / ".devstamp.toml").read_text()
        (second / "new file.py").write_text("print('second')\n", encoding="utf-8")
        run(["git", "add", "--", "new file.py"], cwd=second)
        run([cli, "stamp", "--staged"], cwd=second, env=env)
        run(["git", "add", "--", "new file.py"], cwd=second)
        run([cli, "check", "--staged"], cwd=second, env=env)
        assert "SPDX-License-Identifier: Apache-2.0" in (second / "new file.py").read_text()
        print("PASS: clean wheel, real REUSE, five languages, idempotence, exclusions, index, staged safety, reusable profile.")


if __name__ == "__main__":
    sys.exit(main())
