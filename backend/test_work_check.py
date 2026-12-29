"""M24. Real signed reads and disposable work records, no user configuration."""
import json
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import coach
import runtime_status
import work_check
from main import create_app
from report_view import ViewProof
from test_coach import ledger, send, proof_headers
from test_companion import enabled, edit, view, run, start, step
from test_contextual import history, control, panel, REDO
from test_fieldwork import user, clock, PRE
from test_first_work import begin, known
from test_global_access import action, grant, ready, dispatch
from test_guidance import switch
from test_long_term import change as memory
from test_strategy import pin
from test_transfer import create, complete


def snapshot(db, since=None):
    return runtime_status.snapshot(db, None, coach.now(), isolated=True, since=since)


def check(db, since=None):
    return snapshot(db, since)["coach"]["check"]


def approve(db):
    return edit(db, "confirm", view(db)["drafts"][0], "confirm", title="private title")["tasks"][0]


def assert_blank(data):
    assert all(v == work_check.bucket() for v in data["work"].values())


def test_history_watch_start_boundary_and_no_mutations(enabled, clock):
    memory(enabled)
    prior = run(enabled, "tested")
    mark = check(enabled, "")["start"]
    clock(0, 1)
    step(enabled, prior, "deliver")
    approve(enabled)
    assert_blank(check(enabled, mark))
    assert check(enabled)["work"]["project"]["approved"] == 1
    d = start(enabled)
    assert check(enabled, mark)["work"]["project"]["started"] == 1
    clock(0, 2)
    d.update(step(enabled, d, "tested"))
    before = check(enabled, mark)["work"]["project"]
    assert before == dict(started=1, stepped=1, delivered=0, approved=0, last=coach.now())
    clock(0, 3)
    step(enabled, d, "deliver")
    assert check(enabled, mark)["work"]["project"]["delivered"] == 1
    assert not check(enabled, mark)["work"]["project"]["approved"]
    task = approve(enabled)
    original = enabled.path.read_bytes()
    recorded = check(enabled, mark)
    assert recorded["work"]["project"] == dict(started=1, stepped=1, delivered=1, approved=1, last=coach.now())
    assert recorded["mode"] == "watch" and recorded["start"] == mark
    for private in (task["id"], enabled.scope, "private", d["handle"], "fix", "request"):
        assert private not in json.dumps(recorded)
    assert enabled.path.read_bytes() == original


def test_older_or_future_boundaries_never_claim_live_results(enabled, clock):
    mark = check(enabled, "")["start"]
    clock(0, 3)
    run(enabled, "deliver")
    clock(0, 86399)
    assert check(enabled, mark)["mode"] == "watch"
    clock(1)
    assert check(enabled, mark)["mode"] == "expired"
    clock(-1)
    assert check(enabled, mark)["mode"] == "expired"
    assert_blank(check(enabled))
    clock(28, 3)
    assert_blank(check(enabled))


def test_only_work_origin_and_only_known_provenance(enabled, clock):
    complete(enabled, create(enabled))
    assert_blank(check(enabled))
    run(enabled, "deliver")
    approve(enabled)
    r = check(enabled)
    assert not r["work"]["project"]["started"]
    assert r["work"]["unassigned"]["approved"] == 1
    memory(enabled)
    assert check(enabled) == r
    run(enabled, "deliver")
    approve(enabled)
    assert check(enabled)["work"]["project"]["approved"] == 1
    memory(enabled, "disable")
    assert check(enabled)["work"]["unassigned"]["approved"] == 2
    other = coach.Ledger(enabled.path, "another")
    send(other, "enable")
    assert_blank(check(other))


def test_global_sessions_are_not_work_and_paused_projects_are_hidden(enabled, clock, tmp_path):
    memory(enabled)
    action(enabled, "live", "on")
    external = tmp_path / "sensitive project"
    token = grant(enabled, external)
    ticket = ready(enabled, token)
    assert snapshot(enabled)["coach"]["sessions"] == 1
    assert_blank(check(enabled))
    d = dispatch(enabled, "work_start", dict(session=token, ticket=ticket, kind="compare"))
    dispatch(enabled, "work_step", dict(session=token, rev=1, handle=d["handle"], event="deliver"))
    assert check(enabled)["work"]["external"]["delivered"] == 1
    approve(enabled)
    assert check(enabled)["work"]["external"]["approved"] == 1
    assert all(x not in str(check(enabled)) for x in (external.name, token, ticket, d["handle"]))
    run(enabled, "tested")
    action(enabled, "paused", "on")
    data = check(enabled)
    assert not data["work"]["external"]["started"] and data["work"]["project"]["started"] == 1
    action(enabled, "paused", "off")
    assert check(enabled)["work"]["external"]["approved"] == 1
    action(enabled, "exclude", str(external))
    assert not check(enabled)["work"]["external"]["started"]
    assert not check(enabled)["work"]["unassigned"]["started"]


def test_single_trial_never_implies_persistent_follow_or_advice(user, clock, tmp_path):
    target = tmp_path / "trial"
    begin(user, known(user, target))
    token = grant(user, target)
    d = dispatch(user, "work_start", dict(session=token, ticket=ready(user, token), kind="build"))
    result = dispatch(user, "work_step", dict(session=token, handle=d["handle"], rev=1, event="deliver"))
    assert result.get("suggestion")
    info = snapshot(user)["coach"]
    assert info["first"] == "draft" and info["check"]["work"]["external"]["delivered"] == 1
    assert not info["check"]["advice"] and not info["globalLive"] and not info["companion"]
    approve(user)
    assert check(user)["work"]["unassigned"]["approved"] == 1


def test_feedback_not_inferred_and_position_checked(enabled, clock):
    history(enabled, clock, REDO)
    pin(enabled)
    control(enabled, "measure", "start-local")
    switch(enabled)
    mark = check(enabled, "")["start"]
    clock(5)
    run(enabled, "tested", "deliver")
    offer = panel(enabled)["history"][0]["id"]
    a = check(enabled, mark)["advice"]
    assert a == dict(returned=1, strategy=1, useful=0, tracked=1, tried=0, confirmed=0, last=coach.now())
    approve(enabled)
    a = check(enabled, mark)["advice"]
    assert a["confirmed"] == 1 and a["useful"] == a["tried"] == 0
    control(enabled, "exposure", "tried", offer)
    control(enabled, "feedback", "useful", offer)
    a = check(enabled, mark)["advice"]
    assert a["useful"] == a["tried"] == 1
    with enabled.tx() as db:
        db.execute("UPDATE scene_cases SET position=2 WHERE offer=?", (offer,))
    assert not check(enabled, mark)["advice"]["confirmed"]
    control(enabled, "feedback", "undo", offer)
    control(enabled, "measure", "stop-delete")
    a = check(enabled, mark)["advice"]
    assert not any(a[x] for x in ("useful", "tried", "tracked", "confirmed"))
    assert a["returned"] == 1
    control(enabled, "clear", "stop-and-delete")
    assert check(enabled, mark)["advice"] is None


def test_receipts_on_preexisting_task_do_not_attach_to_a_new_one(enabled, clock):
    history(enabled, clock, ("deliver", "verify"))
    control(enabled, "measure", "start-local")
    d = start(enabled)
    mark = check(enabled, "")["start"]
    clock(4, 3600)
    step(enabled, d, "deliver")
    approve(enabled)
    run(enabled, "deliver")
    approve(enabled)
    watched = check(enabled, mark)
    assert watched["mode"] == "watch"
    assert watched["advice"]["returned"] == 1 and watched["advice"]["confirmed"] == 0
    assert watched["work"]["project"]["approved"] == 1
    assert check(enabled)["advice"]["confirmed"] == 1


def test_manual_revision_no_false_approval_and_invalid_records(enabled, clock):
    memory(enabled)
    run(enabled, "deliver", "change")
    t = edit(enabled, "adopt", view(enabled)["drafts"][0], "adopt")["tasks"][0]
    complete(enabled, t)
    stats = check(enabled)["work"]["project"]
    assert stats["delivered"] == 1 and stats["approved"] == 0
    with enabled.tx() as db:
        db.execute("""UPDATE events SET payload=json_set(payload,'$.timeline[1].actor','user')
                      WHERE task=? AND rev=1""", (t["id"],))
    assert_blank(check(enabled))
    assert check(enabled)["invalid"] == 1


def test_no_confirmation_without_matching_final_evidence(enabled):
    memory(enabled)
    run(enabled, "deliver")
    t = approve(enabled)
    with enabled.tx() as db:
        db.execute("DELETE FROM outcomes WHERE task=?", (t["id"],))
    assert not check(enabled)["work"]["project"]["approved"]


def test_private_or_malformed_step_dates_cannot_escape_snapshot(enabled):
    run(enabled, "tested")
    with enabled.tx() as db:
        db.execute("""UPDATE companion_drafts_v1 SET log=json_set(log,'$[1].at','private value')""")
    result = snapshot(enabled)
    assert result["database"] == "unavailable"
    assert "private" not in str(result)


def test_discarded_draft_and_dependent_feedback_disappear(enabled, clock):
    history(enabled, clock, REDO)
    control(enabled, "measure", "start-local")
    boundary = check(enabled, "")["start"]
    clock(4, 40)
    run(enabled, "deliver")
    control(enabled, "feedback", "useful", panel(enabled)["history"][0]["id"])
    assert check(enabled, boundary)["advice"]["useful"] == 1
    edit(enabled, "remove", view(enabled)["drafts"][0], "discard")
    assert_blank(check(enabled, boundary))
    assert not check(enabled, boundary)["advice"]["returned"]


def test_advice_and_links_disappear_on_global_pause_or_exclusion(enabled, clock, tmp_path):
    history(enabled, clock, REDO, path=tmp_path)
    control(enabled, "measure", "start-local")
    clock(6)
    token = grant(enabled, tmp_path)
    d = dispatch(enabled, "work_start", dict(session=token, ticket=ready(enabled, token), kind="fix"))
    dispatch(enabled, "work_step", dict(session=token, handle=d["handle"], rev=1, event="deliver"))
    approve(enabled)
    assert check(enabled)["advice"]["confirmed"] == 1
    action(enabled, "paused", "on")
    assert not check(enabled)["advice"]["returned"]
    assert_blank(check(enabled))
    action(enabled, "paused", "off")
    assert check(enabled)["advice"]["confirmed"] == 1
    action(enabled, "exclude", str(tmp_path))
    assert not check(enabled)["advice"]["returned"]
    assert_blank(check(enabled))


def test_assessment_blocks_even_with_dialogue_off(user):
    assert check(user) is not None
    send(user, "assess", plan=PRE)
    assert check(user) is None
    send(user, "disable")
    assert snapshot(user, "")["coach"] is None


def test_projection_never_reads_names_messages_or_secrets(enabled, clock, tmp_path):
    history(enabled, clock, REDO, path=tmp_path)
    grant(enabled, tmp_path, "another")
    cfg = snapshot(enabled)["coach"]
    with enabled.tx(readonly=True) as db:
        def guard(op, table, column, *_):
            if op == sqlite3.SQLITE_READ and column in {
                "label", "title", "criterion", "evidence", "body", "token", "seed", "handle", "session"
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(guard)
        assert work_check.summarize(db, enabled.scope, coach.now(), None, cfg, False) == cfg["check"]


@pytest.mark.parametrize("value", ["yesterday", "C:/private", "2026-01-01", "2026-01-01T12:00:00+08:00"])
def test_malformed_window_rejected_even_without_store(ledger, value):
    with pytest.raises(ValueError):
        snapshot(ledger, value)
    assert not ledger.path.exists()


def test_signed_watch_is_read_only_and_replay_safe(enabled, tmp_path, clock):
    secret = b"e"*32
    key = tmp_path/"key"
    key.write_bytes(secret)
    app = create_app("sqlite://", coach_store=enabled)
    app.state.view_proof = ViewProof(key)
    url = "/api/v1/local/coach"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        def body(**parts):
            return coach.Command(action="runtime_watch", nonce=uuid4().hex, **parts).model_dump_json().encode()
        raw = body()
        headers = proof_headers(secret, raw)
        original = enabled.path.read_bytes()
        assert client.post(url, content=raw).status_code == 403
        r = client.post(url, headers=headers, content=raw)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        assert r.json()["coach"]["check"]["start"] == coach.now()
        assert client.post(url, headers=headers, content=raw).status_code == 403
        for bad in (body(title="x"), body(plan="x"), body(task="x"), body(value="unknown")):
            assert client.post(url, headers=proof_headers(secret, bad), content=bad).status_code == 409
        assert original == enabled.path.read_bytes()
