"""Only verified events in the tracked task after the exact offer can be attributed."""
import json

import pytest

from test_coach import ledger, send
from test_companion import enabled, edit, view, run
from test_fieldwork import user, clock
from test_advice_review import prepare, report, approve
from test_contextual import panel, control, REDO
from test_long_term import get, change as memory


def test_later_steps_start_after_trigger_not_at_or_before_it(enabled, clock):
    prepare(enabled, clock, ("deliver","verify"))
    run(enabled, "compare","tested","deliver","verify","change","compare","tested","deliver","accept")
    assert report(enabled)["target"] == {"status":"draft"}
    task = approve(enabled)
    before = enabled.path.read_bytes()
    target = report(enabled)["target"]
    assert enabled.path.read_bytes() == before
    assert target["task"] == task["id"] and target["verify"]
    assert target["steps"] == dict(trigger=4, verify=[5], change=[6], compare=[7], tested=[8],
                                  deliver=[9], manual=False, finalVerified=False)
    assert panel(enabled)["history"][0]["exposure"] == "unknown"
    assert panel(enabled)["history"][0]["response"] is None


@pytest.mark.parametrize("exposure", ["seen","missed","tried","unknown"])
def test_actual_feedback_remains_independent_of_observations(enabled, clock, exposure):
    prepare(enabled, clock)
    run(enabled, "compare","tested","deliver","verify","change","deliver","verify")
    approve(enabled)
    record = panel(enabled)["history"][0]["id"]
    steps = report(enabled)["target"]["steps"]
    assert steps == dict(trigger=1, verify=[5,8], change=[6], compare=[2], tested=[3],
                         deliver=[4,7], manual=False, finalVerified=True)
    before = send(enabled,"view")["growth"]
    control(enabled,"exposure",exposure,record)
    control(enabled,"feedback","useful",record)
    assert report(enabled)["target"]["steps"] == steps
    item = panel(enabled)["history"][0]
    assert item["exposure"] == exposure and item["response"] == "useful"
    assert send(enabled,"view")["growth"] == before


def test_repair_advice_does_not_count_its_own_change(enabled, clock):
    prepare(enabled, clock, lambda i:REDO if i<2 else ("deliver",))
    run(enabled, "deliver","verify","change","tested","deliver")
    approve(enabled)
    assert report(enabled)["target"]["steps"] == dict(
        trigger=4, change=[], compare=[], tested=[5], deliver=[6], verify=[], manual=False, finalVerified=False)


def test_manual_replacement_has_no_inferred_final_verification(enabled, clock):
    prepare(enabled, clock)
    run(enabled, "deliver","verify")
    task = edit(enabled, "adopt", view(enabled)["drafts"][0], "adopt")["tasks"][0]
    assert "steps" not in report(enabled)["target"]
    for op in ("revise","submit","finish"):
        task = send(enabled, op, task, value="private detail" if op!="submit" else "")["tasks"][0]
    result = report(enabled)
    assert "private" not in str(result)
    assert result["target"]["redo"]
    assert result["target"]["steps"] == dict(trigger=1, change=[], compare=[], tested=[],
                                                deliver=[2], verify=[3], manual=True)


@pytest.mark.parametrize("topic", ["verify","compare","redo"])
def test_excluded_memory_never_rebuilt_from_step_links(enabled, clock, topic):
    prepare(enabled, clock, ("deliver","verify"))
    run(enabled, "deliver","verify","change","compare","deliver","verify")
    task = approve(enabled)
    original = report(enabled)["target"]["steps"]
    ref = next(x["ref"] for x in get(enabled,topic)["refs"] if x["task"] == task["id"])
    memory(enabled, "ignore", topic, ref)
    target = report(enabled)["target"]
    if topic == "redo":
        assert "steps" not in target
    else:
        assert topic not in target["steps"]
        if topic == "verify":
            assert "finalVerified" not in target["steps"]
    memory(enabled, "restore", topic, ref)
    assert report(enabled)["target"]["steps"] == original


@pytest.mark.parametrize("bad", ["actor","transition","event","position","revision","invalid-json","missing-outcome"])
def test_corrupt_direct_timeline_is_not_presented_as_observed(enabled, clock, bad):
    prepare(enabled,clock)
    run(enabled,"compare","tested","deliver","change","deliver","verify")
    task = approve(enabled)["id"]
    with enabled.tx() as db:
        if bad=="position":
            db.execute("UPDATE scene_cases SET position=2 WHERE scope=? AND task=?", (enabled.scope, task))
        elif bad=="revision":
            db.execute("UPDATE events SET at='2001-01-01' WHERE task=? AND rev=2", (task,))
        elif bad=="missing-outcome":
            db.execute("DELETE FROM outcomes WHERE task=? AND result='revise'", (task,))
        else:
            data = json.loads(db.execute("SELECT payload FROM events WHERE task=? AND rev=1", (task,)).fetchone()[0])
            if bad=="actor":
                data["timeline"][2]["actor"]="user"
            elif bad=="transition":
                data["timeline"][1]["event"]="verify"
            elif bad=="event":
                data["timeline"][1]["event"]="unsupported"
            db.execute("UPDATE events SET payload=? WHERE task=? AND rev=1",
                       ("{" if bad=="invalid-json" else json.dumps(data), task))
    snapshot = report(enabled)
    assert snapshot["invalid"] == 1
    assert snapshot["target"] == dict(status="unavailable")
    assert all(v is None for v in snapshot["delta"].values())


def test_multiple_tracked_tasks_cannot_share_evidence(enabled, clock):
    prepare(enabled,clock)
    run(enabled,"deliver","verify")
    first = approve(enabled)["id"]
    token = panel(enabled)["history"][0]["id"]
    clock(15)
    run(enabled,"tested","deliver")
    second = approve(enabled)["id"]
    assert report(enabled)["target"]["task"] == second
    assert report(enabled)["target"]["steps"]["tested"] == [2]
    assert report(enabled,token)["target"]["task"] == first
    assert report(enabled,token)["target"]["steps"]["tested"] == []
    control(enabled,"untrack","delete-case",token)
    with pytest.raises(PermissionError):
        report(enabled,token)
    assert report(enabled)["target"]["task"] == second


def test_damaged_reference_does_not_supply_a_personalized_tip(enabled, clock):
    prepare(enabled, clock)
    with enabled.tx() as db:
        row = db.execute("SELECT min(rowid) FROM events WHERE scope=? AND origin='codex' AND rev=1",
                         (enabled.scope,)).fetchone()[0]
        db.execute("UPDATE events SET payload='{' WHERE rowid=?", (row,))
    assert len(send(enabled, "view")["tasks"]) == 5
    assert "suggestion" not in run(enabled, "deliver")
    assert not panel(enabled)["history"]
