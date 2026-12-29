"""M26 project removal uses disposable ledgers and synthetic sync providers only."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
import coach
import codex_sync as sync
import first_work
import global_access as hub
from main import create_app
from report_view import ViewProof
from test_coach import ledger, proof_headers, send
from test_codex_sync import Source, poll
from test_companion import enabled, edit, view, DENIED
from test_fieldwork import user, clock
from test_global_access import action, dispatch, grant, launch, ready
from test_onboarding import preview, request


def remove(store, pid):
    return action(store, "remove", "remove-and-block", pid)


def drop(store, pid):
    return action(store, "drop_copy", "delete-project-copy", pid)


def state(store):
    return send(store, "view")["hub"]


def start(db, token):
    return dispatch(db, "work_start", dict(session=token, ticket=ready(db, token), kind="fix"))


def deliver(db, token, d):
    return dispatch(db, "work_step", dict(session=token, handle=d["handle"], rev=1, event="deliver"))


def test_revoke_only_one_project_retain_tasks_and_anonymous_draft(enabled, tmp_path):
    db = enabled
    action(db, "live", "on")
    a, b = tmp_path/"private-one", tmp_path/"public-two"
    a.mkdir()
    b.mkdir()
    t, u = grant(db, a), grant(db, b)
    deliver(db, t, start(db, t))
    edit(db, "confirm", view(db)["drafts"][0], "confirm")
    tasks = send(db, "view")["tasks"]
    assert len(tasks) == 1
    da, du = start(db, t), start(db, u)
    pid = hub.project(str(a), db.scope)[0]
    removed = remove(db, pid)
    assert removed["live"] and [x["label"] for x in removed["projects"]] == [b.name]
    assert removed["removed"] == [dict(project=pid, threads=0)]
    assert a.name not in str(send(db, "view"))
    assert send(db, "view")["tasks"] == tasks
    assert any(x["project"] == "已移除项目 · "+pid[:6] and not x["linked"] for x in view(db)["drafts"])
    with pytest.raises(PermissionError):
        deliver(db, t, da)
    assert not launch(db, a)
    assert deliver(db, u, du)["state"] == "review"
    assert action(db, "restore", str(a), pid)["projects"][0]["excluded"]
    assert not launch(db, a)
    action(db, "include", task=pid)
    with pytest.raises(PermissionError):
        ready(db, t)
    fresh = grant(db, a)
    with pytest.raises(PermissionError):
        deliver(db, fresh, da)
    assert ready(db, fresh)


def test_trial_removed_matching_root_no_grant_restored(user, tmp_path):
    repo = tmp_path/"private"
    child = repo/"src"
    child.mkdir(parents=True)
    (repo/".git").mkdir()
    c = request(user, child, active=True)
    user.execute(c)
    t = grant(user, child)
    d = start(user, t)
    remove(user, c.task)
    assert view(user)["first"]["phase"] == "off"
    assert preview(user, child)["status"] == "excluded"
    assert not view(user)["drafts"][0]["linked"]
    with pytest.raises(PermissionError):
        deliver(user, t, d)
    for op, value in [("restore", str(tmp_path)), ("restore", "relative"), ("include", ""),
                      ("restore", "//host/share"), ("restore", str(repo/"unknown")), ("remove", "remove-and-block")]:
        with pytest.raises(DENIED):
            action(user, op, value, c.task)
    assert not state(user)["projects"]
    cfg = action(user, "restore", str(child), c.task)
    assert cfg["projects"][0]["label"] == repo.name and cfg["projects"][0]["excluded"]
    assert not cfg["removed"] and not cfg["live"] and not cfg["sync"]
    assert str(tmp_path).encode() not in user.path.read_bytes()
    assert preview(user, child)["status"] == "excluded"


def test_excluded_labels_cannot_reappear_by_pause_preview_or_purge(user, tmp_path):
    pid = action(user, "exclude", str(tmp_path))["projects"][0]["project"]
    action(user, "paused", "on")
    assert remove(user, pid)["paused"]
    action(user, "purge", "delete-sync")
    send(user, "disable")
    send(user, "enable")
    assert state(user)["removed"][0]["project"] == pid
    with pytest.raises(DENIED):
        action(user, "exclude", str(tmp_path))
    action(user, "paused", "off")
    assert preview(user, tmp_path)["status"] == "excluded"
    send(user, "erase", value="erase-growth")
    assert not send(user, "enable")["hub"]["removed"]


def test_invalid_stale_and_cross_scope_commands(user, tmp_path):
    source = action(user, "exclude", str(tmp_path))
    pid = source["projects"][0]["project"]
    c = coach.Command(action="global_remove", plan=source["tag"], nonce=hub.uid(), task=pid, value="remove-and-block")
    for updates in [dict(plan=""), dict(nonce=""), dict(task=""), dict(value=""), dict(task="bad"),
                    dict(title="name"), dict(criterion="test"), dict(rev=1)]:
        with pytest.raises(DENIED):
            user.execute(c.model_copy(update=updates))
    other = coach.Ledger(user.path, "other")
    send(other, "enable")
    action(other, "exclude", str(tmp_path))
    with pytest.raises(DENIED):
        other.execute(c)
    with user.tx() as db, pytest.raises(PermissionError):
        user.apply(db, c, "codex", ())
    user.execute(c)
    with pytest.raises(DENIED):
        user.execute(c)
    assert not state(other)["removed"] and state(other)["projects"]
    assert not state(user)["projects"]


def test_local_ahp_is_not_a_removable_external_project(user):
    row = action(user, "exclude", str(first_work.ROOT))["projects"][0]
    assert row["local"]
    with pytest.raises(PermissionError):
        remove(user, row["project"])
    assert state(user)["projects"] == [row]


def test_concurrent_confirmations_only_one_commits(user, tmp_path):
    h = action(user, "exclude", str(tmp_path))
    pid = h["projects"][0]["project"]
    def try_remove(_):
        try:
            user.execute(coach.Command(action="global_remove", task=pid, value="remove-and-block",
                                       plan=h["tag"], nonce=hub.uid()))
            return True
        except DENIED:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(try_remove, range(2))) == 1
    assert len(state(user)["removed"]) == 1


class Separate(Source):
    def threads(self):
        yield self.root.name, str(self.root), self.modified, True, "index", self.owner


def test_project_only_purge_keeps_other_copies_evidence_and_owner(user, tmp_path):
    a, b = Separate(tmp_path/"alpha"), Separate(tmp_path/"beta")
    action(user, "sync", "on")
    sync.synchronize(user, [a, b])
    pid = hub.project(str(a.root), user.scope)[0]
    with pytest.raises(DENIED):
        drop(user, pid)
    old = poll(user)
    assert old["messages"] == 2
    removed = remove(user, pid)
    assert removed["removed"] == [dict(project=pid, threads=1)]
    assert removed["history"] == old
    sync.synchronize(user, [a, b], full=True)
    assert a.reads == 1 and b.reads == 2
    cfg = drop(user, pid)
    assert cfg["sync"] == 1 and cfg["removed"] == [dict(project=pid, threads=0)]
    assert cfg["history"]["messages"] == cfg["history"]["threads"] == 1
    assert pid not in cfg["history"]["sizes"]
    with pytest.raises(DENIED):
        drop(user, pid)
    sync.synchronize(user, [a, b], full=True)
    assert a.reads == 1 and b.reads == 3 and poll(user)["messages"] == 1
    with user.tx(readonly=True) as db:
        assert db.execute("SELECT owner FROM hub_runs").fetchone()[0] == a.owner
        assert db.execute("SELECT count(*) FROM hub_messages").fetchone()[0] == 1


def test_retained_excluded_thread_cannot_switch_project(user, tmp_path):
    src = Source(tmp_path)
    action(user, "sync", "on")
    sync.synchronize(user, [src])
    pid = state(user)["projects"][0]["project"]
    remove(user, pid)
    src.root = tmp_path/"elsewhere"
    result = sync.synchronize(user, [src], full=True)
    assert src.reads == 1 and result["last"]["excluded"] == 1
    assert result["sizes"] == {pid:1}


def test_inflight_sync_cannot_restore_removed_project(user, tmp_path):
    src = Source(tmp_path)
    action(user, "sync", "on")
    sync.synchronize(user, [src])
    pid = state(user)["projects"][0]["project"]
    def revoke(tid):
        remove(user, pid)
        yield ("second", "userMessage", 1, [dict(type="text", text="discard")])
    src.items = revoke
    with pytest.raises(PermissionError):
        sync.synchronize(user, [src], full=True)
    assert poll(user)["messages"] == 1 and not state(user)["projects"]
    assert state(user)["removed"] == [dict(project=pid, threads=1)]


def test_removal_and_detach_roll_back_together(enabled, tmp_path, monkeypatch):
    action(enabled, "live", "on")
    token = grant(enabled, tmp_path)
    old = state(enabled)
    def fail(*args, **kwargs):
        raise RuntimeError("rollback test")
    monkeypatch.setattr(hub.contextual, "withdraw", fail)
    with pytest.raises(RuntimeError):
        remove(enabled, old["projects"][0]["project"])
    assert state(enabled) == old and ready(enabled, token)


def test_same_source_scoped_purge_does_not_touch_other_user(user, tmp_path):
    other = coach.Ledger(user.path, "different-account")
    send(other, "enable")
    for db in (user, other):
        sync.synchronize(db, [Source(tmp_path)], direct=True)
    before = state(other)
    pid = state(user)["projects"][0]["project"]
    assert pid != before["projects"][0]["project"]
    remove(user, pid)
    assert drop(user, pid)["history"]["threads"] == 0
    assert state(other) == before and poll(other)["messages"] == 1


def test_copy_deletion_requires_fresh_signed_app_confirmation(user, tmp_path):
    sync.synchronize(user, [Source(tmp_path)], direct=True)
    pid = state(user)["projects"][0]["project"]
    tag = remove(user, pid)["tag"]
    secret = b"m"*32
    key = tmp_path/"test.key"
    key.write_bytes(secret)
    app = create_app("sqlite://", coach_store=user)
    app.state.view_proof = ViewProof(key)
    url = "/api/v1/local/coach"
    def payload(version):
        return coach.Command(action="global_drop_copy", task=pid, plan=version,
                             nonce=hub.uid(), value="delete-project-copy").model_dump_json().encode()
    with TestClient(app, base_url="http://127.0.0.1") as client:
        body = payload(tag)
        assert client.post(url, content=body).status_code == 403
        new_tag = action(user, "paused", "on")["tag"]
        assert client.post(url, headers=proof_headers(secret, body), content=body).status_code == 409
        assert poll(user)["messages"] == 1
        body = payload(new_tag)
        headers = proof_headers(secret, body)
        response = client.post(url, headers=headers, content=body)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["hub"]["history"]["messages"] == 0
        assert client.post(url, headers=headers, content=body).status_code == 403
        assert state(user)["paused"] and state(user)["removed"]
