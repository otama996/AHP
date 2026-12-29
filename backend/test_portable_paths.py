import json
import os
import runpy
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

import codex_local
import codex_sync
import desktop_review
import github_agent
import register_coach


def test_store_uses_stable_local_state_only_for_msix(tmp_path, monkeypatch):
    import coach
    from storage_paths import writable_root
    local = tmp_path / "profile"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    family = "AHP.LocalPreview_nw72t4457j0xg"
    scopes = set()
    for version in ("1.0.0.0", "1.0.1.0"):
        root = tmp_path / version
        (root / "config").mkdir(parents=True)
        marker = root / "config/store-family.txt"
        marker.write_text(family, encoding="ascii")
        assert writable_root(root) == root
        (root / "AppxManifest.xml").touch()
        ledger = coach.local_store(root)
        assert ledger.path == local / "Packages" / family / "LocalState/data/growth/coach.db"
        scopes.add(ledger.scope)
        marker.write_text("../invalid", encoding="ascii")
        with pytest.raises(ValueError):
            writable_root(root)
    assert len(scopes) == 1 and not local.exists()


def test_history_locations(tmp_path, monkeypatch):
    monkeypatch.setattr(codex_local, "ROOT", tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    default = tmp_path / ".codex"
    custom = tmp_path / "Codex 自定义"
    default.mkdir()
    custom.mkdir()
    (default / "state_5.sqlite").touch()
    assert codex_sync.local_sources() == []
    (default / "thread_history_1.sqlite").touch()
    assert codex_sync.local_sources() == [default]
    monkeypatch.setenv("CODEX_HOME", str(custom))
    (tmp_path / "data").mkdir()
    extra = tmp_path / "data/codex-history.txt"
    extra.write_text(str(default), encoding="utf-8-sig")
    for name in ("state_5.sqlite", "thread_history_1.sqlite"):
        (custom / name).touch()
    assert codex_sync.local_sources() == [custom, default]
    monkeypatch.delenv("CODEX_HOME")
    extra.write_text(str(custom), encoding="utf-8")
    assert codex_sync.local_sources() == [default, custom]


def test_store_commands_use_registered_app(tmp_path, monkeypatch):
    root = tmp_path / "AHP 测试's"
    (root / "config").mkdir(parents=True)
    (root / "AppxManifest.xml").touch()
    (root / "config/store-family.txt").write_text("AHP.LocalPreview_nw72t4457j0xg")
    monkeypatch.setattr(github_agent, "ROOT", root)
    monkeypatch.setattr(desktop_review.sample_review, "preview", lambda *_: dict(total=1, snapshot="a"*64))
    file = tmp_path / "chat's $1 & 2.json"
    prefix = "& '" + str(root / "AHP.exe").replace("'", "''") + "' --ahp-cli "
    for english in (True, False):
        request = desktop_review.prepare(None, root, [file], english).prompt
        assert prefix + "sample-review sample --desktop-snapshot " + "a"*64 in request
        assert "chat''s $1 & 2.json' | Out-String -Stream" in request
        assert "python.exe" not in request
        for action in ("github_push", "github_pull", "github_history", "github_create"):
            cmd = SimpleNamespace(action=action, english=english, repo="fixture")
            assert github_agent.prompt(cmd, "fixture").endswith(prefix + "github fixture | Out-String -Stream")


def test_local_tools(tmp_path, monkeypatch):
    cache = runpy.run_path(str(Path(__file__).resolve().parents[1]/"desktop/prepare.py"))["download_cache"]
    for key in ("ProgramFiles","ProgramFiles(x86)","ProgramW6432","AHP_DOWNLOADS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(github_agent.shutil, "which", lambda _: None)
    with pytest.raises(github_agent.Failure, match="need_cli"):
        github_agent.executable()
    for base in (tmp_path/"AHP-desktop-tools", tmp_path/"custom"):
        if base.name == "custom":
            monkeypatch.setenv("AHP_DOWNLOADS", str(base))
        assert cache() == base
        gh = base/"github-cli/bin/gh.exe"
        gh.parent.mkdir(parents=True)
        gh.touch()
        assert github_agent.executable() == str(gh)


def test_project_relocation(tmp_path):
    old = tmp_path/"old"
    root = tmp_path/"new 目录"
    rel = "backend/.venv/Scripts/python.exe"
    (old/rel).parent.mkdir(parents=True)
    (old/rel).touch()
    (old/"backend/coach_bridge.py").touch()
    assert not register_coach.refresh_project(old, old/rel)
    register_coach.register(old, old/rel)
    old.rename(root)
    hooks = root/".codex/hooks.json"
    config = root/".codex/config.toml"
    previous = hooks.read_bytes()
    hooks.write_text('{"hooks":{}}')
    with pytest.raises(ValueError):
        register_coach.refresh_project(root, root/rel)
    assert str(old) == tomllib.loads(config.read_text(encoding="utf8"))["mcp_servers"]["ahp"]["cwd"]
    hooks.write_bytes(previous)
    assert register_coach.refresh_project(root, root/rel)
    assert not register_coach.refresh_project(root, root/rel)
    item = tomllib.loads(config.read_text(encoding="utf8"))["mcp_servers"]["ahp"]
    assert item["cwd"] == str(root) and item["command"] == str(root/rel)
    assert str(root/rel) in json.loads(hooks.read_bytes())["hooks"]["SessionStart"][0]["hooks"][0]["command"]


@pytest.mark.parametrize("runtime", ["backend/.venv", "desktop/dist/runtime"])
def test_copied_paths(tmp_path, monkeypatch, runtime):
    root = tmp_path/"AHP 新目录"
    python = root/runtime/"Scripts/python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(github_agent, "ROOT", root)
    monkeypatch.setattr(desktop_review.sample_review, "preview", lambda *_: dict(total=1, snapshot="a"*64))
    for english in (True, False):
        prompt = desktop_review.prepare(None, root, (), english).prompt
        assert str(root) in prompt and runtime.replace("/", "\\") in prompt
        for action in ("github_push","github_pull","github_history","github_create"):
            cmd = SimpleNamespace(action=action, english=english, repo="fixture")
            assert str(python) in github_agent.prompt(cmd, "fixture")
