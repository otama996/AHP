"""Assemble a clean install tree. Never copy a working .venv, .env, dist or data directory."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile


DESKTOP = Path(__file__).resolve().parent
PROJECT = DESKTOP.parent
PAYLOAD = DESKTOP / "src-tauri" / "payload"
VERSION = "3.13.17"
SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"


def download_cache():
    local = Path(os.getenv("LOCALAPPDATA") or Path.home())
    return Path(os.getenv("AHP_DOWNLOADS") or local / "AHP-desktop-tools")


def runtime(dest, work):
    cache = download_cache()
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / f"python-{VERSION}-embed-amd64.zip"
    if not archive.exists():
        urllib.request.urlretrieve(f"https://www.python.org/ftp/python/{VERSION}/{archive.name}",
                                   work / archive.name)
        shutil.move(work / archive.name, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"Incorrect Python archive checksum: {archive}")
    scripts = dest / "backend/.venv/Scripts"
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(scripts)
    (scripts / "python313._pth").write_text(
        "python313.zip\n.\n..\\Lib\\site-packages\n..\\..\n", encoding="ascii")
    req = work / "requirements.txt"
    subprocess.run(["uv", "export", "--locked", "--no-dev", "--no-emit-project",
                    "--no-header", "--output-file", req], cwd=PROJECT / "backend",
                   stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["uv", "pip", "install", "--require-hashes", "--only-binary=:all:", "--link-mode", "copy",
                    "--python-version", "3.13", "--target", scripts.parent / "Lib/site-packages",
                    "-r", req], check=True)
    # Console entry points embed the build machine's interpreter path.
    packages = scripts.parent / "Lib/site-packages"
    for extra in (packages / "bin", packages / "fastapi/.agents"):
        if extra.is_dir() and extra.resolve().is_relative_to(dest.resolve()):
            shutil.rmtree(extra)


def sources(dest, *, smoke_python=None):
    pending = {"context_mcp", "desktop_host", "codex_report", "model_review", "sample_review", "github_agent"}
    included = set()
    while pending:
        name = pending.pop()
        path = PROJECT / "backend" / (name + ".py")
        if name in included or not path.is_file():
            continue
        included.add(name)
        shutil.copyfile(path, dest / "backend" / path.name)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Import):
                pending.update(item.name.partition(".")[0] for item in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                pending.add(node.module.partition(".")[0])
    for name in ["LICENSE", "PRIVACY.md", "open-ahp.ps1", ".agents/skills/ahp-report/SKILL.md"]:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT / name, target)
    (dest / "config").mkdir()
    (dest / "config/local.json").write_text(json.dumps(dict(
        host="127.0.0.1", port=18761, apiVersion="v1", database="data/ahp.db")), encoding="utf-8")
    # Loading modules is safe. Starting the host here would initialize personal databases.
    subprocess.run([smoke_python or dest / "backend/.venv/Scripts/python.exe", "-B", "-c",
                    "import desktop_host, model_review, sample_review, codex_report, context_mcp"],
                   cwd=dest / "backend", check=True)


def notices(dest, *, store_env=None):
    parts = []
    for name in ("react", "react-dom", "scheduler"):
        package = PROJECT / "extension/node_modules" / name
        version = json.loads((package / "package.json").read_bytes())["version"]
        parts.extend([f"{name} {version}", (package / "LICENSE").read_text(encoding="utf-8")])
    cargo = shutil.which("cargo", path=store_env["PATH"]) if store_env else "cargo"
    meta = subprocess.check_output(
        [cargo or "cargo", "metadata", "--format-version", "1", "--locked",
         *([] if store_env else ["--features", "standalone-updater"]),
         "--filter-platform", "x86_64-pc-windows-msvc"], cwd=DESKTOP / "src-tauri", env=store_env)
    for package in json.loads(meta)["packages"]:
        if not package["source"]:
            continue
        parts.append(f'{package["name"]} {package["version"]}  {package["license"] or ""}')
        root = Path(package["manifest_path"]).parent
        for file in sorted(root.iterdir()):
            if file.is_file() and file.name.lower().startswith(("license", "copying", "notice")):
                parts.append(file.read_text(encoding="utf-8", errors="replace"))
    (dest / "THIRD-PARTY.txt").write_text("\n\n".join(parts), encoding="utf-8")


def local_runtime():
    target = DESKTOP / "dist/runtime"
    if target.exists():
        if target.resolve() != target or not (target / "Scripts/python313._pth").is_file():
            raise ValueError("Unexpected runtime directory")
        shutil.rmtree(target)
    shutil.copytree(PAYLOAD / "backend/.venv", target)
    (target / "Scripts/python313._pth").write_text(
        "python313.zip\n.\n..\\Lib\\site-packages\n..\\..\\..\\..\\backend\n", encoding="ascii")


def build(*, stage_only=False):
    tools = DESKTOP / ".tools"
    tools.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tools) as directory:
        work = Path(directory)
        dest = work / "install"
        runtime(dest, work)
        sources(dest)
        notices(dest)
        if PAYLOAD.exists():
            if PAYLOAD.resolve() != PAYLOAD or (PAYLOAD / "data").exists():
                raise ValueError("Unexpected installation directory. Preserve its data before rebuilding.")
            shutil.rmtree(PAYLOAD)
        dest.rename(PAYLOAD)
    if not stage_only:
        local_runtime()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage-only", action="store_true")
    build(stage_only=parser.parse_args().stage_only)
