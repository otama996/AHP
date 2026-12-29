"""Review priorities are local and do not alter the evidence, drafts or approvals."""
import pytest

import coach
import companion
import review_queue
import work_signals
from test_coach import ledger, send, command
from test_companion import enabled, edit, run, step, view
from test_fieldwork import change, clock, user, PRE


def poll(store):
    return store.execute(coach.Command(action="companion_poll"))


def decision(data, action="defer", index=0):
    entry = data["reviewQueue"][index]
    draft = next(d for d in data["drafts"] if d["id"] == entry["draft"])
    return command("companion_" + action, draft, value=entry["reason"],
                   plan=data["reviewControls"][draft["id"]]["version"])


def test_expiry_uses_server_clock_and_preserves_drafts(enabled, clock):
    run(enabled, "deliver")
    run(enabled, "deliver", "change", "deliver")
    original = poll(enabled)
    with enabled.tx(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_holds_v1'").fetchone()
    cmd = decision(original)
    held = enabled.execute(cmd)["companion"]
    assert held["drafts"] == original["drafts"] and held["reviewQueue"] == original["reviewQueue"]
    assert sum(bool(x["until"]) for x in held["reviewControls"].values()) == 1
    clock(1, -1)
    assert poll(coach.Ledger(enabled.path, enabled.scope))["reviewControls"] == held["reviewControls"]
    clock(1)
    assert not poll(enabled)["reviewControls"][cmd.task]["until"]
    with pytest.raises(ValueError):
        enabled.execute(decision(held, "restore"))
    assert not send(enabled, "view")["tasks"]


def test_hold_rejects_stale_versions_and_non_app_access(enabled):
    run(enabled, "deliver")
    cmd = decision(poll(enabled))
    with enabled.tx() as db, pytest.raises(PermissionError):
        enabled.apply(db, cmd, "codex", ())
    for bad in (dict(plan=""), dict(rev=4), dict(task="x"), dict(value="revision"), dict(nonce=""),
                dict(title="extra"), dict(criterion="extra"), dict(action="companion_restore")):
        with pytest.raises(ValueError):
            enabled.execute(cmd.model_copy(update=bad))
    old = enabled.execute(cmd)["companion"]
    with pytest.raises(ValueError):
        enabled.execute(cmd)
    restore = decision(old, "restore")
    restored = enabled.execute(restore)["companion"]
    assert not restored["reviewControls"][cmd.task]["until"]
    with pytest.raises(ValueError):
        enabled.execute(cmd)
    enabled.execute(decision(restored))
    with pytest.raises(ValueError):
        enabled.execute(restore)
    assert poll(enabled)["reviewControls"][cmd.task]["until"]


@pytest.mark.parametrize("change_kind", ["revise","kind","undo","remove","disable","erase","confirm"])
def test_hold_clears_on_revision_detachment_or_removal(enabled, change_kind):
    d = run(enabled, "deliver")
    state = enabled.execute(decision(poll(enabled)))["companion"]
    draft = state["drafts"][0]
    if change_kind == "revise":
        d.update(step(enabled, d, "change"))
        step(enabled, d, "deliver")
        assert not poll(enabled)["reviewControls"][draft["id"]]["until"]
    elif change_kind == "erase":
        send(enabled, "erase", value="erase-growth")
    elif change_kind == "disable":
        edit(enabled, "disable")
    else:
        edit(enabled, change_kind, draft, {"kind":"build","remove":"discard","confirm":"confirm"}.get(change_kind,""))
    with enabled.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM review_holds_v1").fetchone()[0] == 0


def test_hold_cannot_be_changed_while_muted(enabled):
    run(enabled, "deliver")
    state = enabled.execute(decision(poll(enabled)))["companion"]
    edit(enabled, "mute", value="on")
    assert "reviewControls" not in poll(enabled)
    with pytest.raises(ValueError):
        enabled.execute(decision(state,"restore"))
    edit(enabled, "mute", value="off")
    assert poll(enabled)["reviewControls"][state["drafts"][0]["id"]]["until"]


def test_wait_for_a_whole_day_then_remove_on_new_steps(enabled, clock):
    d = run(enabled, "tested")
    clock(1, -1)
    assert "reviewQueue" not in poll(enabled)
    clock(1)
    state = poll(enabled)
    assert state["reviewQueue"] == [dict(draft=state["drafts"][0]["id"], reason="waiting", step=2)]
    assert state == view(enabled)
    assert "reviewQueue" not in edit(enabled, "mute", value="on")["companion"]
    edit(enabled, "mute", value="off")
    assert state["reviewQueue"] == poll(enabled)["reviewQueue"]
    step(enabled, d, "deliver")
    assert "reviewQueue" not in poll(enabled)
    assert not send(enabled, "view")["tasks"]


def test_sort_and_resolve_without_approval(enabled, clock):
    run(enabled, "tested")
    run(enabled, "deliver")
    revised = run(enabled, "deliver", "verify", "change", "tested", "deliver")
    clock(1)
    newer = run(enabled, "deliver")
    state = view(enabled)
    ids = [d["id"] for d in state["drafts"]]
    assert state["reviewQueue"] == [
        dict(draft=ids[1], reason="revision", step=6),
        dict(draft=ids[0], reason="untested", step=2),
        dict(draft=ids[2], reason="untested", step=2),
        dict(draft=ids[3], reason="waiting", step=2),
    ]
    step(enabled, revised, "verify")
    step(enabled, newer, "accept")
    assert poll(enabled)["reviewQueue"] == state["reviewQueue"][2:]
    assert not send(enabled, "view")["tasks"]


@pytest.mark.parametrize("events", [
    (), ("tested", "pause"), ("tested", "pause", "resume"),
    ("tested", "deliver"), ("deliver", "verify"), ("deliver", "accept"),
    ("deliver", "change"), ("deliver", "change", "deliver", "verify"),
])
def test_leave_ordinary_and_in_progress_work_alone(enabled, clock, events):
    run(enabled, *events)
    clock(2)
    assert "reviewQueue" not in view(enabled)


def test_assessment_hides_queue(enabled):
    run(enabled, "deliver")
    assert view(enabled)["reviewQueue"]
    send(enabled, "assess", plan=PRE)
    assert "reviewQueue" not in poll(enabled)


def test_undo_disconnect_and_disable(enabled):
    run(enabled, "deliver", "verify")
    edit(enabled, "undo", view(enabled)["drafts"][0])
    assert "reviewQueue" not in poll(enabled)
    run(enabled, "deliver")
    assert view(enabled)["reviewQueue"]
    assert "reviewQueue" not in edit(enabled, "disable")["companion"]


@pytest.mark.parametrize("field,value", [("actor","user"), ("at","bad"), ("at","2099-01-01T00:00:00+00:00")])
def test_invalid_evidence_is_not_prioritized(enabled, field, value):
    run(enabled, "deliver")
    data = view(enabled)
    data.pop("reviewQueue")
    data["drafts"][0]["events"][-1][field] = value
    review_queue.annotate(data, {}, coach.now())
    assert "reviewQueue" not in data


def test_priority_invariants_across_legal_sequences():
    """Enumerate through step nine, including two revisions at identical timestamps."""
    at = "2026-01-01T00:00:00+00:00"
    now = "2026-01-03T00:00:00+00:00"

    def walk(events, state, revised=False, tested=False):
        draft = dict(id="one", linked=True, state=state, events=events, progress=work_signals.current(events))
        last = events[-1]["event"]
        for stopped in ([False, True] if state == "active" else [False]):
            draft["unmatchedStop"] = stopped
            data = dict(enabled=True, muted=False, first=None, drafts=[draft])
            review_queue.annotate(data, {"one": "session"} if stopped else {}, now)
            expected = None
            if stopped:
                expected = "gap"
            elif last == "tested":
                expected = "waiting"
            elif last == "deliver" and (revised or not tested):
                expected = "revision" if revised else "untested"
            assert data.get("reviewQueue", []) == (
                [dict(draft="one", reason=expected, step=len(events))] if expected else [])
        if len(events) < 9:
            for event, (before, after, *_) in companion.STEPS.items():
                if before == state and event != last:
                    walk(events + [companion.describe(dict(event=event, at=at))], after,
                         revised or event == "change", event == "tested" or (tested and event != "change"))

    walk([companion.describe(dict(event="request", at=at))], "active")
