"""M25 permissions, directory preview and one-task trials on disposable ledgers."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

import coach
import first_work
import global_access as hub
from main import create_app
from report_view import ViewProof
from test_coach import ledger, send, command, proof_headers
from test_companion import enabled, view, edit, start, DENIED
from test_fieldwork import user, clock, PRE
from test_first_work import begin, stop
from test_global_access import action, grant, launch, dispatch, ready


def token(db):
    data = send(db, "view")
    return data["companion"]["first"]["version"] if data["enabled"] else data["entry"]["version"]


def quick(db):
    return command("first_quick", plan=token(db), value="enable-one-task-24h")


def preview(db, path):
    return send(db, "first_preview", plan=token(db), value=str(path))


def request(db, path, *, active=False):
    result = preview(db, path)
    assert result["status"] == "ok"
    return coach.Command(action="first_directory" if active else "first_quick_directory",
                         value=str(path), task=result["project"], plan=result["plan"], nonce=uuid4().hex)


def isolated(state):
    assert state["enabled"] and not state["share"] and not state["hooks"]
    assert state["fieldwork"]["settings"]["mode"] == "off"
    assert not state["companion"]["enabled"] and not state["companion"]["coaching"]["enabled"]
    assert not state["hub"]["live"] and not state["hub"]["sync"] and not state["memory"]["enabled"]


def test_default_choice_remains_local_only(ledger):
    assert send(ledger, "view")["entry"]["local"]
    assert not ledger.path.exists()
    state = send(ledger, "enable")
    isolated(state)
    assert state["companion"]["first"]["phase"] == "off"
    with pytest.raises(PermissionError):
        start(ledger)


def test_combined_trial_one_click_and_stale_replay(ledger, clock):
    old = quick(ledger)
    state = ledger.execute(old)
    isolated(state)
    assert state["companion"]["first"]["phase"] == "ready"
    start(ledger)
    with pytest.raises(PermissionError):
        start(ledger)
    stop(ledger)
    assert send(ledger, "view")["enabled"]
    with pytest.raises(DENIED):
        ledger.execute(old)
    send(ledger, "disable")
    with pytest.raises(DENIED):
        ledger.execute(old)
    assert not send(ledger, "view")["enabled"]


def test_preview_empty_store_discloses_only_effective_root(ledger, tmp_path):
    repo = tmp_path / "项目甲"
    child = repo / "client"
    child.mkdir(parents=True)
    (repo / ".git").write_text("unread-marker-contents")
    before = preview(ledger, child)
    pid, label = hub.project(str(child), ledger.scope)
    assert before["root"] == str(repo.resolve())
    assert before["project"] == pid and before["label"] == label
    assert "unread-marker-contents" not in str(before)
    assert not ledger.path.exists()


def test_unknown_repo_trial_works_without_sync_and_only_first_session(ledger, tmp_path, clock):
    repo = tmp_path / "用户项目"
    (repo / ".git").mkdir(parents=True)
    child = repo / "src"
    child.mkdir()
    cmd = request(ledger, child)
    state = ledger.execute(cmd)
    isolated(state)
    assert state["companion"]["first"]["phase"] == "waiting"
    assert len(state["hub"]["projects"]) == 1
    assert state["hub"]["projects"][0]["project"] == cmd.task
    assert str(tmp_path) not in str(state)
    assert str(tmp_path).encode() not in ledger.path.read_bytes()
    with pytest.raises(PermissionError):
        start(ledger)
    assert not launch(ledger, tmp_path / "other")
    key = grant(ledger, repo)
    assert not launch(ledger, child, "wrong")
    d = dispatch(ledger, "work_start", dict(session=key, ticket=ready(ledger, key), kind="review"))
    assert view(ledger)["drafts"][0]["project"].startswith(repo.name)
    with pytest.raises(PermissionError):
        ready(ledger, key)
    stop(ledger)
    with pytest.raises(PermissionError):
        dispatch(ledger, "work_step", dict(session=key, handle=d["handle"], rev=1, event="deliver"))
    assert send(ledger, "view")["hub"]["projects"] == state["hub"]["projects"]
    begin(ledger, cmd.task)
    clock(1)
    assert view(ledger)["first"]["phase"] == "expired"


@pytest.mark.parametrize("path", ["relative", "//host/share", r"\\host\share", r"\\?\C:\folder",
                                   r"\\.\PhysicalDrive0", "project/../project", "https://localhost", "x\u202epath"])
def test_reject_non_local_before_metadata(ledger, path, monkeypatch):
    monkeypatch.setattr(Path, "lstat", lambda *_: pytest.fail("unexpected access"))
    assert preview(ledger, path) == {"status": "invalid"}
    assert not ledger.path.exists()


def test_invalid_directory_cannot_grant_and_local_is_explicit(ledger, tmp_path):
    regular = tmp_path / "file"
    regular.write_text("text")
    for path in (tmp_path / "missing", regular, Path(tmp_path.anchor), tmp_path/".."/tmp_path.name):
        assert preview(ledger, path) == {"status": "invalid"}
    assert preview(ledger, first_work.ROOT) == {"status": "local"}
    assert not ledger.path.exists()


def test_reparse_point_rejected_before_resolving(ledger, tmp_path, monkeypatch):
    import stat
    from types import SimpleNamespace
    path = tmp_path / "redirect"
    path.mkdir()
    original = Path.lstat
    def metadata(p):
        if p == path:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(p)
    monkeypatch.setattr(Path, "lstat", metadata)
    assert preview(ledger, path) == {"status": "invalid"}


def test_changed_repository_and_replaced_input_rejected(ledger, tmp_path):
    repo = tmp_path / "demo"
    a, b = repo / "one", repo / "two"
    a.mkdir(parents=True)
    b.mkdir()
    (repo / ".git").mkdir()
    cmd = request(ledger, a)
    with pytest.raises(ValueError):
        ledger.execute(cmd.model_copy(update={"value": str(b)}))
    (a / ".git").mkdir()
    with pytest.raises(ValueError):
        ledger.execute(cmd)
    assert not send(ledger, "view")["enabled"]
    state = ledger.execute(request(ledger, a))
    assert state["hub"]["projects"][0]["label"] == "one"


def test_rollback_on_trial_failure_preserves_permissions_and_projects(user, tmp_path, monkeypatch):
    cmd = request(user, tmp_path, active=True)
    before = user.path.read_bytes()
    def fail(*_):
        raise ValueError("test rollback")
    monkeypatch.setattr(first_work, "start", fail)
    with pytest.raises(ValueError, match="test rollback"):
        user.execute(cmd)
    assert before == user.path.read_bytes()
    assert not send(user, "view")["hub"]["projects"]
    send(user, "disable")
    cmd = request(user, tmp_path)
    with pytest.raises(ValueError, match="test rollback"):
        user.execute(cmd)
    assert not send(user, "view")["enabled"]


def test_respects_pause_exclusions_and_invalidated_preview(user, tmp_path):
    before = request(user, tmp_path, active=True)
    action(user, "paused", "on")
    assert preview(user, tmp_path) == {"status":"paused"}
    action(user, "paused", "off")
    with pytest.raises(DENIED):
        user.execute(before)
    action(user, "exclude", str(tmp_path))
    assert preview(user, tmp_path) == {"status":"excluded"}
    action(user, "exclude", str(first_work.ROOT))
    send(user, "disable")
    assert not send(user, "view")["entry"]["local"]
    with pytest.raises(PermissionError):
        user.execute(quick(user))
    assert not send(user, "view")["enabled"] and preview(user, tmp_path) == {"status":"excluded"}


def test_existing_grants_mute_and_sync_request_preserved(enabled, tmp_path):
    edit(enabled, "mute", value="on")
    edit(enabled, "disable")
    action(enabled, "once", "")
    previous = send(enabled, "view")
    old = enabled.path.read_bytes()
    cmd = request(enabled, tmp_path, active=True)
    assert enabled.path.read_bytes() == old
    state = enabled.execute(cmd)
    assert state["fieldwork"]["settings"] == previous["fieldwork"]["settings"]
    assert state["hub"]["sync"] == previous["hub"]["sync"] == 2
    assert state["companion"]["muted"] and not state["hub"]["live"]


def test_reject_active_modes_and_assessment(enabled, tmp_path):
    with pytest.raises(PermissionError):
        send(enabled, "first_preview", plan="bad", value=str(tmp_path))
    edit(enabled, "disable")
    cmd = request(enabled, tmp_path, active=True)
    begin(enabled)
    with pytest.raises(DENIED):
        enabled.execute(cmd)
    stop(enabled)
    send(enabled, "assess", plan=PRE)
    with pytest.raises(PermissionError):
        preview(enabled, tmp_path)


def test_scope_command_and_origin_binding(ledger, tmp_path):
    cmd = request(ledger, tmp_path)
    with ledger.tx() as db, pytest.raises(PermissionError):
        ledger.apply(db, cmd, "codex", ())
    for updates in (dict(action="first_directory"), dict(plan="stale"), dict(nonce=""), dict(task="other"),
                    dict(rev=2), dict(title="name"), dict(criterion="text")):
        with pytest.raises(DENIED):
            ledger.execute(cmd.model_copy(update=updates))
    with pytest.raises(DENIED):
        coach.Ledger(ledger.path, "other").execute(cmd)
    assert not send(ledger, "view")["enabled"]


def test_concurrent_different_projects_only_one_authorization(ledger, tmp_path):
    paths = [tmp_path / str(i) for i in range(3)]
    for path in paths:
        path.mkdir()
    cmds = [request(ledger, p) for p in paths]
    def attempt(cmd):
        try:
            ledger.execute(cmd)
            return cmd.task
        except DENIED:
            return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        accepted = list(filter(None, pool.map(attempt, cmds)))
    assert len(accepted) == 1
    state = send(ledger, "view")
    assert state["companion"]["first"]["project"] == state["hub"]["projects"][0]["project"] == accepted[0]
    assert len(state["hub"]["projects"]) == 1


def test_signed_preview_and_commit_reject_replays_and_extras(ledger, tmp_path):
    secret = b"q"*32
    key = tmp_path / "key"
    key.write_bytes(secret)
    app = create_app("sqlite://", coach_store=ledger)
    app.state.view_proof = ViewProof(key)
    url = "/api/v1/local/coach"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        body = command("first_preview", value=str(tmp_path), plan=token(ledger)).model_dump_json().encode()
        assert client.post(url, content=body).status_code == 403
        headers = proof_headers(secret, body)
        reply = client.post(url, headers=headers, content=body)
        assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
        assert client.post(url, headers=headers, content=body).status_code == 403
        assert not ledger.path.exists()
        grant_data = reply.json()
        data = dict(action="first_quick_directory", value=str(tmp_path), plan=grant_data["plan"],
                    task=grant_data["project"], nonce=uuid4().hex)
        extra = json.dumps(dict(data, extra="unexpected")).encode()
        assert client.post(url, headers=proof_headers(secret, extra), content=extra).status_code == 422
        body = json.dumps(data).encode()
        headers = proof_headers(secret, body)
        reply = client.post(url, headers=headers, content=body)
        assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
        isolated(reply.json())
        assert client.post(url, headers=headers, content=body).status_code == 403
