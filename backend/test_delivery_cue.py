"""M33: isolated application consent, explicit delivery steps, no approval inference."""
from concurrent.futures import ThreadPoolExecutor
import pytest

import coach
import delivery_cue
from test_coach import ledger, send, command
from test_companion import enabled, edit, run, start, step, view
from test_contextual import control
from test_fieldwork import user, clock, PRE, change
from test_global_access import action, grant, dispatch, ready
from test_long_term import change as memory


def toggle(db, on=True):
    return edit(db, "delivery", value="on" if on else "off")


def test_followup_records_are_bound_to_the_prompted_round(enabled, clock):
    toggle(enabled)
    d = run(enabled, "tested", "deliver")
    assert "afterCue" not in view(enabled)["drafts"][0]
    d.update(step(enabled, d, "verify"))
    assert view(enabled)["drafts"][0]["afterCue"] == dict(round=1, delivered=3, verify=4, change=None)
    for event in ("change", "tested", "deliver", "change", "deliver"):
        d.update(step(enabled, d, event))
        item, = view(enabled)["drafts"]
        assert item["afterCue"] == dict(round=1, delivered=3, verify=4, change=5)
        assert "deliveryCue" not in item and "verify" not in item["progress"]["marks"]
    assert item["progress"]["round"] == 3
    assert item["progress"]["marks"] == {"deliver": 9}
    item, = toggle(enabled, False)["companion"]["drafts"]
    assert "afterCue" not in item and len(item["events"]) == 9
    assert "afterCue" not in toggle(enabled)["companion"]["drafts"][0]


def test_newer_verification_is_not_evidence_for_an_earlier_delivery(enabled):
    toggle(enabled)
    d = run(enabled, "deliver")
    # The ordinary revision suggestion would otherwise consume the draft's one prompt.
    edit(enabled, "mute", value="on")
    d.update(step(enabled, d, "change"))
    edit(enabled, "mute", value="off")
    for event in ("tested", "deliver", "change", "deliver", "verify"):
        d.update(step(enabled, d, event))
    item, = view(enabled)["drafts"]
    assert item["afterCue"] == dict(round=2, delivered=5, verify=None, change=6)
    assert item["progress"]["marks"]["verify"] == 8


def test_accept_intent_does_not_prove_verification_or_approval(enabled):
    toggle(enabled)
    run(enabled, "tested", "deliver", "accept")
    state = send(enabled, "view")
    assert state["companion"]["drafts"][0]["afterCue"] == dict(round=1, delivered=3, verify=None, change=None)
    assert not state["tasks"]


@pytest.mark.parametrize("tested,delivered", [(0,1), (2,4), ("bad",3), (3,4), (8,9)])
def test_invalid_receipt_positions_are_ignored(enabled, tested, delivered):
    toggle(enabled)
    run(enabled, "tested", "deliver", "verify")
    with enabled.tx() as db:
        db.execute("UPDATE delivery_cues_v1 SET tested=?,delivered=?", (tested, delivered))
    item, = view(enabled)["drafts"]
    assert "afterCue" not in item and "deliveryCue" not in item


def test_inconsistent_actor_is_ignored(enabled):
    toggle(enabled)
    run(enabled, "tested", "deliver", "verify")
    item, = view(enabled)["drafts"]
    item.pop("deliveryCue")
    item.pop("afterCue")
    item["events"][-1]["actor"] = "assistant"
    with enabled.tx(readonly=True) as db:
        delivery_cue.annotate(db, enabled.scope, [item], coach.now())
    assert "afterCue" not in item and "deliveryCue" not in item


def test_default_off_no_retroactive_advice_or_remote_control(enabled):
    assert not view(enabled)["deliveryTips"]
    old=start(enabled)
    cmd=command("companion_delivery",plan=view(enabled)["tag"],value="on")
    with enabled.tx() as db,pytest.raises(PermissionError):
        enabled.apply(db,cmd,"codex",())
    assert toggle(enabled)["companion"]["deliveryTips"]
    with pytest.raises(ValueError):
        enabled.execute(cmd)
    old.update(step(enabled,old,"tested"))
    assert "suggestion" not in step(enabled,old,"deliver")
    assert "suggestion" not in run(enabled,"deliver")
    d=run(enabled,"tested","deliver")
    assert d["suggestion"]==delivery_cue.ACTIONS["fix"]
    for event in ("change","tested","deliver"):
        result=step(enabled,d,event)
        assert "suggestion" not in result
        d.update(result)
    assert "deliveryCue" not in view(enabled)["drafts"][0]


@pytest.mark.parametrize("kind",list(delivery_cue.ACTIONS))
def test_current_draft_receipt_mcp_scope_and_no_extra_data(enabled,tmp_path,kind):
    action(enabled,"live","on")
    toggle(enabled)
    token=grant(enabled,tmp_path)
    d=dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind=kind))
    result=dispatch(enabled,"work_step",dict(session=token,handle=d["handle"],rev=1,event="tested_and_deliver"))
    assert result==dict(state="review",rev=3,suggestion=delivery_cue.ACTIONS[kind])
    state=send(enabled,"view")
    assert not state["memory"]["enabled"] and not state["tasks"]
    draft,=state["companion"]["drafts"]
    assert draft["deliveryCue"]==dict(tested=2,delivered=3,action=result["suggestion"])
    assert "deliveryCue" in enabled.execute(coach.Command(action="companion_poll"))["drafts"][0]
    assert not state["companion"]["coaching"]["history"]
    action(enabled,"paused","on")
    assert "deliveryCue" not in view(enabled)["drafts"][0]
    with enabled.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM delivery_cues_v1").fetchone()[0]==0


def test_rolling_budget_and_concurrent_delivery(enabled,clock):
    toggle(enabled)
    a,b=[run(enabled,"tested") for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda d:step(enabled,d,"deliver"),(a,b)))
    assert sum("suggestion" in d for d in results)==1
    toggle(enabled,False)
    toggle(enabled)
    for day,second,ok in [(0,5399,False),(0,5400,True),(0,86399,False),(1,0,True)]:
        clock(day,second)
        assert ("suggestion" in run(enabled,"tested","deliver"))==ok


def test_mute_and_scene_do_not_fall_back(enabled,clock):
    toggle(enabled)
    edit(enabled,"mute",value="on")
    assert "suggestion" not in run(enabled,"tested","deliver")
    edit(enabled,"mute",value="off")
    memory(enabled)
    control(enabled)
    assert "suggestion" not in run(enabled,"tested","deliver")
    control(enabled,"pause","on")
    assert "suggestion" not in run(enabled,"tested","deliver")
    assert not view(enabled)["coaching"]["history"]
    toggle(enabled,False)
    with pytest.raises(PermissionError):
        toggle(enabled)


def test_local_category_and_undo_revoke_cue(enabled):
    toggle(enabled)
    d=run(enabled,"tested")
    edit(enabled,"kind",view(enabled)["drafts"][0],"review")
    assert "suggestion" not in step(enabled,d,"deliver")
    result=run(enabled,"tested","deliver")
    assert result["suggestion"]==delivery_cue.ACTIONS["fix"]
    edit(enabled,"undo",view(enabled)["drafts"][0])
    assert "deliveryCue" not in view(enabled)["drafts"][0]
    edit(enabled,"disable")
    assert not view(enabled)["deliveryTips"]


def test_corrected_delivery_uses_this_round_only(enabled):
    toggle(enabled)
    d=run(enabled,"deliver")
    edit(enabled,"mute",value="on")
    d.update(step(enabled,d,"change"))
    edit(enabled,"mute",value="off")
    d.update(step(enabled,d,"tested"))
    assert step(enabled,d,"deliver")["suggestion"]==delivery_cue.RECHECK
    assert view(enabled)["drafts"][0]["deliveryCue"]["tested"]==4
    send(enabled,"assess",plan=PRE)
    assert "deliveryCue" not in view(enabled)["drafts"][0]


def test_revoke_preserves_draft_and_erase_drops_metadata(enabled):
    toggle(enabled)
    run(enabled,"tested","deliver")
    original=view(enabled)["drafts"][0]
    assert original.get("deliveryCue")
    toggle(enabled,False)
    draft,=view(enabled)["drafts"]
    assert draft["events"]==original["events"] and "deliveryCue" not in draft
    send(enabled,"erase",value="erase-growth")
    with enabled.tx(readonly=True) as db:
        assert not delivery_cue.policy(db,enabled.scope)
