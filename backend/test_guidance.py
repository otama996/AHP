"""Opt-in strategy reminders through the actual draft and app command paths."""
from concurrent.futures import ThreadPoolExecutor

import pytest

import guidance
import long_term
from test_coach import ledger, command, send
from test_companion import enabled, start, step, run, edit, view
from test_contextual import control, panel, history, REDO
from test_fieldwork import user, clock, PRE
from test_focus import start as focus, change as timer
from test_global_access import action, grant, ready, dispatch
from test_long_term import change, get
from test_strategy import pin, plan, baseline
from test_transfer import complete

COMPARE = ("deliver", "verify")
VERIFY = ("compare", "deliver")


def guide(db):
    return plan(db)["guide"]


def switch(db, value="share-action", tag=None):
    return send(db, "strategy_guide", plan=tag or guide(db)["tag"], value=value)["strategy"]["guide"]


def test_manual_work_is_never_routed(user, clock):
    baseline(user, clock)
    p = pin(user)
    assert p["guide"] == {"status": "manual"}
    with pytest.raises(ValueError):
        switch(user, tag=p["tag"])


def test_separate_app_only_consent_and_replay_safety(enabled, clock):
    history(enabled, clock, COMPARE)
    p = pin(enabled)
    assert p["topic"] == "compare" and not p["guide"]["enabled"]
    clock(5)
    assert "suggestion" not in start(enabled)
    cmd = command("strategy_guide", plan=guide(enabled)["tag"], value="share-action")
    with enabled.tx() as db:
        assert not long_term.exists(db, "strategy_guide_v1")
        with pytest.raises(PermissionError):
            enabled.apply(db, cmd, "codex", ())
    with pytest.raises(ValueError):
        switch(enabled, tag=p["tag"])
    with pytest.raises(PermissionError):
        switch(enabled, "on")
    for fields in (dict(task="x"), dict(nonce=""), dict(criterion="test")):
        with pytest.raises(ValueError):
            enabled.execute(cmd.model_copy(update=fields))
    def attempt(_):
        try:
            return enabled.execute(cmd)["strategy"]["guide"]["enabled"]
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sum(pool.map(attempt, range(3))) == 1
    assert not switch(enabled, "stop")["enabled"]
    with pytest.raises(ValueError):
        enabled.execute(cmd)
    assert "suggestion" not in start(enabled)
    assert plan(enabled)["phase"] == "active"


@pytest.mark.parametrize("events,topic", [(COMPARE, "compare"), (VERIFY, "verify"), (REDO, "redo")])
def test_one_exact_preview_per_new_task_and_no_history_in_response(enabled, clock, events, topic):
    history(enabled, clock, events)
    pin(enabled)
    clock(5)
    if topic == "verify":
        earlier = start(enabled)
    clock(5, 1)
    g = switch(enabled)
    before = send(enabled, "view")["growth"]
    assert g["enabled"] and g["status"] == "ready"
    assert "suggestion" not in start(enabled, "write")
    if topic == "verify":
        assert "suggestion" not in step(enabled, earlier, "deliver")
    d = start(enabled)
    if topic == "verify":
        assert "suggestion" not in d
        d.update(step(enabled, d, "compare"))
        assert "suggestion" not in d  # ordinary comparison advice must not consume this slot
        d.update(step(enabled, d, "deliver"))
        following = "change"
    else:
        following = "deliver"
    assert set(d) == {"handle", "rev", "state", "suggestion"}
    assert d["suggestion"] == g["action"]
    assert "private" not in str(d)
    entry, = panel(enabled)["history"]
    assert entry["strategy"] == topic and entry["action"] == g["action"]
    assert len(entry["refs"]) == 5 and all(x["hit"] for x in entry["refs"])
    assert "private" not in str(entry)
    clock(6, 1)
    assert "suggestion" not in step(enabled, d, following)
    assert len(panel(enabled)["history"]) == 1
    assert send(enabled, "view")["growth"] == before


def test_timer_strategy_respects_exclusion_and_disable(enabled, clock):
    change(enabled)
    timer(enabled, "enable")
    for day in range(5):
        clock(day)
        run(enabled, "tested")
        t = edit(enabled, "adopt", view(enabled)["drafts"][0], "adopt")["tasks"][0]
        focus(enabled, t)
        clock(day, 60)
        t = send(enabled, "interrupt", t)["tasks"][0]
        clock(day, 75)
        t = send(enabled, "resume", t)["tasks"][0]
        clock(day, 100)
        complete(enabled, t)
    control(enabled)
    assert pin(enabled)["topic"] == "interrupt"
    g = switch(enabled)
    clock(5)
    assert start(enabled)["suggestion"] == g["action"]
    ref = get(enabled, "interrupt")["refs"][0]["ref"]
    change(enabled, "ignore", "interrupt", ref)
    assert not panel(enabled)["history"]
    clock(6)
    assert "suggestion" not in start(enabled)
    change(enabled, "restore", "interrupt", ref)
    assert start(enabled)["suggestion"] == g["action"]
    timer(enabled, "disable")
    assert not panel(enabled)["history"] and plan(enabled)["phase"] != "active"


def test_quiet_budget_is_shared_and_skip_follows_strategy_topic(enabled, clock):
    history(enabled, clock, COMPARE)
    pin(enabled)
    clock(5)
    assert "suggestion" in step(enabled, start(enabled), "deliver")  # regular M17 verification
    assert switch(enabled)["status"] == "waiting"
    clock(5, 5399)
    assert "suggestion" not in start(enabled)
    clock(5, 5400)
    assert guide(enabled)["status"] == "ready"
    assert "suggestion" in start(enabled)
    slot = panel(enabled)["history"][0]
    assert slot["strategy"] == "compare"
    clock(5, 20000)
    assert "suggestion" not in start(enabled)
    clock(6)
    assert guide(enabled)["status"] == "ready"
    control(enabled, "feedback", "skip", slot["id"])
    clock(12)
    assert guide(enabled)["status"] == "waiting"
    assert "suggestion" not in start(enabled)
    control(enabled, "feedback", "undo", slot["id"])
    assert guide(enabled)["status"] == "ready"
    assert "suggestion" in start(enabled)


def test_pause_mute_expiry_and_preexisting_drafts(enabled, clock):
    history(enabled, clock, VERIFY)
    pin(enabled)
    edit(enabled, "mute", value="on")
    with pytest.raises(PermissionError):
        switch(enabled)
    edit(enabled, "mute", value="off")
    switch(enabled)
    control(enabled, "pause", "on")
    clock(4, 86399)
    assert guide(enabled)["status"] == "waiting"
    assert "suggestion" not in step(enabled, start(enabled), "deliver")
    clock(5)
    edit(enabled, "mute", value="on")
    assert guide(enabled)["status"] == "muted"
    assert "suggestion" not in step(enabled, start(enabled), "deliver")
    edit(enabled, "mute", value="off")
    assert "suggestion" in step(enabled, start(enabled), "deliver")
    clock(17, 86399)
    d = start(enabled)
    clock(18)
    assert "guide" not in plan(enabled)
    assert "suggestion" not in step(enabled, d, "deliver")
    assert len(panel(enabled)["history"]) == 1


def test_guide_only_uses_approved_metadata_and_rechecks_baseline(enabled, clock, monkeypatch):
    history(enabled, clock, COMPARE)
    pin(enabled)
    change(enabled, "activity", value="on")
    switch(enabled)
    clock(5)
    with monkeypatch.context() as m:
        m.setattr(long_term, "activity_days", lambda *a: pytest.fail("must not consult sync"))
        assert "suggestion" in start(enabled)
    ref = get(enabled, "redo")["refs"][0]["ref"]
    change(enabled, "ignore", "redo", ref)
    assert plan(enabled)["phase"] == "changed" and not panel(enabled)["history"]
    clock(6)
    assert "suggestion" not in start(enabled)
    change(enabled, "restore", "redo", ref)
    assert "suggestion" in start(enabled)
    change(enabled, "forget", "compare", "forget-topic")
    assert not panel(enabled)["history"]
    with enabled.tx(readonly=True) as db:
        assert guidance.current(db, enabled.scope) is None


@pytest.mark.parametrize("cause", ["scene", "memory", "companion", "coach", "erase", "strategy"])
def test_revocation_removes_guidance_and_optional_tracking(enabled, clock, cause):
    history(enabled, clock, COMPARE)
    pin(enabled)
    control(enabled, "measure", "start-local")
    switch(enabled)
    clock(5)
    start(enabled)
    assert panel(enabled)["history"][0]["exposure"] == "unknown"
    if cause == "scene":
        control(enabled, "clear", "stop-and-delete")
        assert guide(enabled)["status"] == "settings"
        with pytest.raises(PermissionError):
            switch(enabled)
        control(enabled)
        assert not guide(enabled)["enabled"]
    if cause == "memory":
        change(enabled, "disable")
    if cause == "companion":
        edit(enabled, "disable")
    if cause == "coach":
        send(enabled, "disable")
    if cause == "erase":
        send(enabled, "erase", value="erase-growth")
    if cause == "strategy":
        send(enabled, "strategy_clear", value="remove", plan=plan(enabled)["tag"])
        assert not panel(enabled)["history"]
        assert not pin(enabled)["guide"]["enabled"]
    with enabled.tx(readonly=True) as db:
        assert not guidance.current(db, enabled.scope)
        assert not db.execute("SELECT 1 FROM scene_cases WHERE scope=?", (enabled.scope,)).fetchone()


def test_only_selected_project_may_receive_strategy(enabled, clock, tmp_path):
    home = tmp_path / "private"
    history(enabled, clock, COMPARE, path=home)
    pin(enabled)
    switch(enabled)
    clock(5)
    def begin(path):
        token = grant(enabled, path, path.name)
        return dispatch(enabled, "work_start", dict(session=token, ticket=ready(enabled, token), kind="fix"))
    assert "suggestion" not in start(enabled)
    assert "suggestion" not in begin(tmp_path / "other")
    assert "suggestion" in begin(home)
    action(enabled, "paused", "on")
    assert not panel(enabled)["history"] and "guide" not in plan(enabled)
    action(enabled, "paused", "off")
    assert guide(enabled)["enabled"]
    action(enabled, "live", "off")
    assert not guide(enabled)["enabled"] and guide(enabled)["status"] == "external"
    action(enabled, "live", "on")
    assert not guide(enabled)["enabled"]
    switch(enabled)
    action(enabled, "exclude", str(home))
    assert not panel(enabled)["history"]
    with enabled.tx(readonly=True) as db:
        assert not guidance.current(db, enabled.scope)


def test_assessment_blocks_guidance(enabled, clock):
    history(enabled, clock, COMPARE)
    pin(enabled)
    switch(enabled)
    send(enabled, "assess", plan=PRE)
    assert plan(enabled) is None
    with pytest.raises(PermissionError):
        start(enabled)


def test_older_scene_grant_cannot_reactivate_permission(enabled, clock):
    history(enabled, clock, COMPARE)
    pin(enabled)
    switch(enabled)
    with enabled.tx() as db:
        db.execute("UPDATE scene_policy SET tag='replaced' WHERE scope=?", (enabled.scope,))
    control(enabled, "pause", "off")
    assert not guide(enabled)["enabled"]
    clock(6)
    assert "suggestion" not in start(enabled)


def test_draft_failure_rolls_back_the_reminder(enabled, clock):
    import sqlite3

    history(enabled, clock, COMPARE)
    pin(enabled)
    switch(enabled)
    clock(5)
    with enabled.tx() as db:
        db.execute("""CREATE TRIGGER fail_on_draft BEFORE INSERT ON companion_drafts_v1
                   BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        start(enabled)
    assert not panel(enabled)["history"] and guide(enabled)["status"] == "ready"
