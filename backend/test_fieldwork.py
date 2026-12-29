"""Real tasks and category-only conversation coaching on disposable projects."""
from hashlib import sha256
import json
from uuid import uuid4

import pytest

from coach import Ledger,Command
from coach_bridge import invoke,session_start
from fieldwork import SCENES
from test_coach import ledger,send
from test_growth import PRE,clock
from test_transfer import create,complete
from test_experiments import enroll,latest,mark
from test_routine import action


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    return ledger


def summary(db):
    return send(db,"view")["fieldwork"]


def change(db,op="mode",value="track",task=""):
    tag=summary(db)["settings"]["tag"]
    return db.execute(Command(action="context_"+op,nonce=uuid4().hex,plan=tag,value=value,task=task))["fieldwork"]


def guide(db,scene="reason"):
    return invoke(db,"work_guide",dict(scene=scene))


def record(db,scene="reason",ticket=None):
    return invoke(db,"work_observe",dict(scene=scene,ticket=ticket or guide(db,scene)["ticket"]))["recorded"]


def test_conversation_permission_separate_and_not_implied_by_exercise_tools(user):
    send(user,"bridge",value="answer")
    with pytest.raises(PermissionError):
        guide(user)
    with user.tx() as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'work_%'").fetchall()
    change(user,value="guide")
    create(user)
    before=sha256(user.path.read_bytes()).digest()
    answer=guide(user)
    assert set(answer)=={"title","action","rule"} and "private" not in str(answer)
    with pytest.raises(PermissionError):
        record(user,ticket="abc")
    assert sha256(user.path.read_bytes()).digest()==before
    assert not summary(user)["observations"]
    with user.tx() as db,pytest.raises(PermissionError):
        user.apply(db,Command(action="context_mode",value="track"),"codex",())


@pytest.mark.parametrize("scene",SCENES)
def test_one_observation_per_day_and_category(user,clock,scene):
    change(user)
    assert record(user,scene) and not record(user,scene)
    assert len(summary(user)["observations"])==1
    clock(1)
    assert record(user,scene)
    assert len(summary(user)["observations"])==2
    assert send(user,"view")["growth"]["points"]==[]
    assert send(user,"view")["tasks"]==[]
    assert scene not in invoke(user,"work_guide",{"scene":scene}).keys()


def test_ticket_scope_date_and_revocation(user,clock):
    change(user)
    other=Ledger(user.path,"separate")
    send(other,"enable")
    change(other)
    ticket=guide(user)["ticket"]
    for db,scene in ((other,"reason"),(user,"verify")):
        with pytest.raises(PermissionError):
            record(db,scene,ticket)
    clock(1)
    with pytest.raises(PermissionError):
        record(user,ticket=ticket)
    ticket=guide(user)["ticket"]
    assert record(user,ticket=ticket)
    change(user,value="off")
    with pytest.raises(PermissionError):
        record(user,ticket=ticket)
    assert len(summary(user)["observations"])==1
    change(user)
    with pytest.raises(PermissionError):
        record(user,ticket=ticket)
    send(user,"bridge",value="off")
    with pytest.raises(PermissionError):
        guide(user)
    assert not summary(other)["observations"]


def test_only_closed_categories_and_no_transcript_fields(user):
    cfg=change(user)
    for args in ({"scene":"PRIVATE"},{"scene":"scope","text":"SECRET"},{"scene":[]},{}):
        with pytest.raises(ValueError):
            invoke(user,"work_guide",args)
    with pytest.raises(ValueError):
        invoke(user,"work_observe",dict(scene="reason",ticket=guide(user)["ticket"],title="PRIVATE"))
    stale=cfg["settings"]["tag"]
    change(user,"auto","on")
    with pytest.raises(ValueError):
        send(user,"context_mode",value="off",plan=stale)
    assert not summary(user)["observations"]


def test_project_hook_opt_in_retest_pause_and_revoke(user,tmp_path):
    event=dict(cwd=str(tmp_path),hook_event_name="SessionStart",transcript_path="PRIVATE")
    change(user)
    assert not session_start(user,event,tmp_path)
    change(user,"auto","on")
    result=session_start(user,event,tmp_path)
    assert "work_guide" in str(result) and "PRIVATE" not in str(result)
    assert not session_start(user,event,tmp_path.parent)
    t=send(user,"assess",plan=PRE)["tasks"][0]
    for state in ("active","paused"):
        if state=="paused":
            send(user,"pause",t)
        assert not session_start(user,event,tmp_path)
        with pytest.raises(PermissionError):
            guide(user)
    send(user,"disable")
    send(user,"enable")
    assert summary(user)["settings"]["mode"]=="off"


def test_real_work_cues_and_calendar_without_quiz_or_impact(user,clock):
    action(user,"enable")
    assert action(user,"focus","auto")["next"]["page"]=="tasks"
    t=create(user)
    assert t["cue"]["label"]=="明确验收条件"
    t=send(user,"interrupt",t)["tasks"][0]
    assert t["cue"]["label"]=="恢复专注"
    t=send(user,"resume",t)["tasks"][0]
    t=send(user,"submit",t)["tasks"][0]
    assert t["cue"]["label"]=="独立核验"
    t=send(user,"revise",t,value="private")["tasks"][0]
    assert t["cue"]["label"]=="减少返工"
    complete(user,t)
    complete(user,create(user))
    change(user)
    record(user)
    clock(1)
    record(user,"verify")
    p=send(user,"weekly")
    assert p["field"]==dict(completed=2,first=1,returned=1,conversations=2)
    assert p["days"]==2 and p["work"] is None and p["actions"][0]["page"]=="tasks"
    assert sum(r["tasks"] for r in p["chart"])==2
    assert "private" not in str(p) and "private" not in str(summary(user))
    assert p["training"]["rounds"]==0 and p["training"]["tests"]==[]
    assert send(user,"view")["routine"]["totalEvents"]==4
    assert len(summary(user)["weeks"])==12
    week=summary(user)["weeks"][-1]
    assert week["once"]==1 and week["redone"]==1 and week["returns"]==1
    assert week["days"]==2 and len(week["refs"])==4
    clock(85)
    assert not any(w["days"] for w in summary(user)["weeks"])
    assert send(user,"weekly",plan=p["start"])["field"]==p["field"]


def test_delete_note_updates_all_views_and_never_removes_task(user,clock):
    action(user,"enable")
    change(user)
    complete(user,create(user))
    clock(1)
    record(user)
    obs=summary(user)["observations"][0]
    assert send(user,"weekly")["days"]==2
    change(user,"remove","",obs["id"])
    assert send(user,"weekly")["days"]==1
    assert send(user,"view")["routine"]["totalDays"]==1
    record(user)
    change(user,"clear","erase-context")
    assert len(send(user,"view")["tasks"])==1 and not summary(user)["observations"]
    change(user)
    record(user)
    send(user,"erase",value="erase-growth")
    send(user,"enable")
    assert summary(user)["settings"]["mode"]=="off" and not summary(user)["observations"]


def test_task_only_experiment_does_not_require_a_quiz(user,clock):
    for i in range(3):
        complete(user,create(user),redo=i==0)
    clock(7)
    experiment=enroll(user,"field")
    assert experiment["result"]["before"]["value"]==66.7
    for i in range(3):
        clock(7+i)
        mark(user,i)
        complete(user,create(user))
    clock(14)
    assert latest(user)["result"]["delta"]==33.3
    assert not send(user,"view")["impact"]["enabled"]
    assert "private" not in str(latest(user))


def test_context_hint_requires_distinct_days_and_is_removed_with_consent_or_evidence(user,clock):
    change(user)
    record(user)
    record(user)
    assert not create(user)["cue"]["refs"]
    clock(1)
    record(user)
    def cue():
        return send(user,"view")["tasks"][0]["cue"]
    hint=cue()
    assert "核对因果" in hint["why"] and hint["label"]=="独立核验"
    assert len(hint["refs"])==2
    assert "private" not in str(hint) and "refs" not in guide(user)
    change(user,value="guide")
    assert not cue()["refs"]
    change(user)
    assert cue()==hint
    change(user,"remove","",summary(user)["observations"][0]["id"])
    assert not cue()["refs"]


def test_return_and_review_take_priority_over_history_and_old_records_expire(user,clock):
    complete(user,create(user),redo=True)
    clock(1)
    complete(user,create(user),redo=True)
    clock(27)
    t=create(user)
    assert len(t["cue"]["refs"])==2 and "小样" in t["cue"]["tip"]
    paused=send(user,"interrupt",t)["tasks"][0]
    assert paused["cue"]["label"]=="恢复专注" and not paused["cue"]["refs"]
    submitted=send(user,"submit",send(user,"resume",paused)["tasks"][0])["tasks"][0]
    assert submitted["cue"]["label"]=="独立核验" and not submitted["cue"]["refs"]
    clock(28)
    assert not create(user)["cue"]["refs"]


def test_new_session_preserves_opted_in_training_preferences_without_task_details(user,tmp_path):
    event=dict(cwd=str(tmp_path),hook_event_name="SessionStart")
    send(user,"bridge",value="read")
    send(user,"hook",value="on")
    change(user,value="guide")
    change(user,"auto","on")
    assert "coach_status" not in str(session_start(user,event,tmp_path))
    send(user,"preference",value="counter")
    create(user)
    body=str(session_start(user,event,tmp_path))
    assert "coach_status" in body and "work_guide" in body and "private" not in body
    change(user,value="off")
    assert "work_guide" not in str(session_start(user,event,tmp_path))
