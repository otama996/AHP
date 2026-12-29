"""M27 only consumes the order of already-authorized work steps."""
import json

import pytest

import coach
import contextual
import work_signals as signals
from test_coach import ledger, send
from test_companion import enabled, edit, view, start, step, run
from test_contextual import history, panel, control
from test_fieldwork import clock, user, PRE
from test_first_work import begin, stop
from test_global_access import action, grant, dispatch, ready


def progress(db):
    return view(db)["drafts"][0].get("progress")


def test_each_change_starts_a_clean_round_even_at_same_timestamp(enabled):
    growth = send(enabled, "view")["growth"]
    draft = run(enabled, "compare", "tested", "deliver", "verify", "change")
    assert progress(enabled) == dict(round=2, start=6, last=6, marks={})
    for event in ("pause", "resume", "deliver", "accept"):
        draft.update(step(enabled, draft, event))
    expected = dict(round=2, start=6, last=10, marks=dict(pause=7, resume=8, deliver=9, accept=10))
    assert progress(enabled) == expected
    poll = enabled.execute(coach.Command(action="companion_poll"))
    assert poll["drafts"][0]["progress"] == expected
    assert draft["handle"] not in json.dumps(poll)
    state = send(enabled, "view")
    assert not state["tasks"] and state["growth"] == growth
    edit(enabled, "undo", view(enabled)["drafts"][0])
    assert progress(enabled) is None
    assert len(view(enabled)["drafts"][0]["events"]) == 9


@pytest.mark.parametrize("prefix,trigger,code,origin", [
    (("tested",), "deliver", "checked", 2),
    (("tested", "compare"), "deliver", "contrast", 3),
    (("compare", "tested"), "deliver", "checked", 3),
    (("deliver", "change", "tested"), "deliver", "retested", 4),
    (("tested", "deliver", "change"), "deliver", "revised", 4),
    (("tested", "pause"), "resume", "restart", 2),
    (("tested", "compare", "pause"), "resume", "reason", 3),
    (("compare", "pause", "resume", "pause"), "resume", None, None),
    (("tested", "deliver", "change", "pause"), "resume", None, None),
    (("deliver", "verify"), "change", "feedback", 3),
    (("deliver", "verify", "change", "deliver"), "change", "repeat", 4),
    (("tested",), "pause", None, None),
])
def test_latest_relevant_behavior_in_this_round(prefix, trigger, code, origin):
    log = [dict(event=e) for e in ("request", *prefix)]
    cue = signals.choose(log, trigger)
    assert cue == ([code, origin, len(log)+1] if code else None)
    if cue:
        facts = signals.explain(cue, trigger, lambda k:k)
        assert log[origin-1]["event"] == facts["source"]
        assert signals.action(cue, "review")


@pytest.mark.parametrize("kind", list(signals.CHECKED))
def test_prompt_is_specific_to_kind_without_evidence_in_tool_response(enabled, clock, kind):
    from test_long_term import change as memory
    memory(enabled)
    for i in range(5):
        clock(i)
        item = start(enabled, kind)
        for e in ["deliver", "verify"]:
            item.update(step(enabled, item, e))
        edit(enabled, "confirm", view(enabled)["drafts"][0], "confirm", title="local-only")
    control(enabled)
    clock(5)
    d = start(enabled, kind)
    d.update(step(enabled, d, "tested"))
    result = step(enabled, d, "deliver")
    assert result == dict(state="review", rev=3, suggestion=signals.CHECKED[kind])
    item, = panel(enabled)["history"]
    assert item["action"] == result["suggestion"]
    assert item["context"]["origin"] == 2 and item["context"]["trigger"] == 3
    assert len(item["refs"]) == 5 and "contextV1" not in str(item)
    d.update(result)
    assert "suggestion" not in step(enabled, d, "change")
    assert panel(enabled)["history"] == [item]
    edit(enabled, "kind", view(enabled)["drafts"][0], "write" if kind!="write" else "fix")
    assert not panel(enabled)["history"]


def test_resume_only_after_new_checkpoint_within_existing_budget(enabled):
    d = run(enabled, "tested", "pause")
    result = step(enabled, d, "resume")
    assert result["suggestion"] == signals.VARIANTS["restart"][2]
    for event in ("pause", "resume", "deliver", "change"):
        d.update(result)
        result = step(enabled, d, event)
        assert "suggestion" not in result


def test_trial_uses_only_this_comparison_once(user, clock):
    begin(user)
    d = run(user, "compare", "deliver")
    assert d["suggestion"] == signals.VARIANTS["contrast"][2]
    assert not panel(user)["history"] and not send(user, "view")["memory"]["enabled"]
    assert progress(user)["marks"] == {"compare":2, "deliver":3}
    for event in ("change", "deliver"):
        r = step(user, d, event)
        assert "suggestion" not in r
        d.update(r)
    clock(1)
    assert not progress(user)
    stop(user)
    assert not progress(user)


def test_muted_still_has_facts_but_assessment_hides_them(enabled):
    edit(enabled, "mute", value="on")
    d = run(enabled, "tested", "pause", "resume", "deliver")
    assert "suggestion" not in d and progress(enabled)["marks"]["tested"] == 2
    send(enabled, "assess", plan=PRE)
    assert progress(enabled) is None


def test_insufficient_history_cannot_bypass_personalization_consent(enabled, clock):
    history(enabled, clock, ("deliver", "verify"), count=4)
    assert "suggestion" not in run(enabled, "tested", "deliver")
    assert not panel(enabled)["history"]


def test_legacy_delivery_history_keeps_original_action(enabled, clock):
    history(enabled, clock, ("deliver", "verify"))
    d = run(enabled, "deliver")
    item, = panel(enabled)["history"]
    assert "context" not in item and item["action"] == contextual.advice("deliver", "fix") == d["suggestion"]
    clock(6)
    d = run(enabled, "tested", "deliver")
    current, old = panel(enabled)["history"]
    assert "context" in current and current["action"] == d["suggestion"] != old["action"]
    assert old == item
    assert "suggestion" not in run(enabled, "tested", "deliver")


def test_scoped_cross_project_advice_and_removal(enabled, clock, tmp_path):
    home = tmp_path/"secret"
    history(enabled, clock, ("deliver", "verify"), path=home)
    for path in (tmp_path/"other", home):
        token = grant(enabled, path)
        d = dispatch(enabled, "work_start", dict(session=token, ticket=ready(enabled, token), kind="fix"))
        for event in ("tested", "deliver"):
            d.update(dispatch(enabled, "work_step", dict(session=token, handle=d["handle"], rev=d["rev"], event=event)))
        assert ("suggestion" in d) == (path == home)
    item, = panel(enabled)["history"]
    assert "secret" not in str(item) and "context" in item
    pid = next(p["project"] for p in send(enabled, "view")["hub"]["projects"] if p["label"] == "secret")
    action(enabled, "remove", "remove-and-block", pid)
    assert not panel(enabled)["history"]
    a,b = view(enabled)["drafts"]
    assert not a.get("progress") and b["progress"]["marks"]["deliver"] == 3
