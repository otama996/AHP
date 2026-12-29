"""M21 works on disposable event ledgers, never the personal data store."""
import json

import pytest
import coach
from test_coach import ledger, command, send
from test_companion import enabled, run, edit, view, start, step
from test_fieldwork import user, clock, PRE
from test_first_work import begin
from test_focus import change as timer, start as focus
from test_global_access import action, grant, ready, dispatch
from test_long_term import change, get
from test_transfer import create, complete


def confirm(db, *events, kind="fix"):
    work=start(db,kind)
    for name in events:
        work.update(step(db,work,name))
    return edit(db,"confirm",view(db)["drafts"][0],"confirm","private task")


def reviews(db):
    return send(db,"view").get("workReviews",[])


def test_first_work_receipt_is_not_a_memory_grant(user):
    begin(user)
    run(user,"compare","tested","deliver","verify","change","tested","deliver","accept")
    assert not reviews(user)
    state=edit(user,"confirm",view(user)["drafts"][0],"confirm")
    item=state["receipt"]
    assert item["compare"]==[2] and item["topic"]=="verify"
    assert item["rounds"]==[dict(rev=2,change=3,tested=[3],verified=[5]),
                             dict(rev=4,change=None,tested=[7],verified=[])]
    assert item["redos"]==1 and not item["follow"]
    assert not state["memory"]["enabled"] and "workReviews" not in state
    assert "receipt" not in send(user,"view") and not reviews(user)
    change(user)
    assert not reviews(user)  # no retroactive project attribution


def test_manual_fresh_only_no_replay_or_free_text(user):
    t=send(user,"submit",create(user))["tasks"][0]
    c=command("finish",t,value="private check")
    first=user.execute(c)
    item=first["receipt"]
    assert item["kind"] is None and item["compare"] is None
    assert item["rounds"]==[dict(rev=2,change=None,tested=None,verified=None)]
    assert "private" not in str(item)
    assert "receipt" not in user.execute(c)
    assert first["tasks"]==send(user,"view")["tasks"]
    change(user)
    assert reviews(user)==[item]


@pytest.mark.parametrize("events,topic",[
    (["tested","deliver"],"compare"),
    (["deliver","change","compare","deliver","verify"],"redo"),
    (["compare","deliver","accept"],"verify"),
    (["compare","tested","deliver","verify"],"verify"),
])
def test_reasoning_order_and_actors(enabled,events,topic):
    change(enabled)
    state=confirm(enabled,*events)
    r=state["receipt"]
    assert r["topic"]==topic
    assert bool(r["compare"])==(events[0]=="compare")
    assert bool(r["rounds"][-1]["verified"])==("verify" in events)
    assert "private" not in json.dumps(r)
    assert reviews(enabled)==[r]


def test_adopted_revisions_never_transfer_verification(enabled):
    change(enabled)
    run(enabled,"deliver","verify")
    t=edit(enabled,"adopt",view(enabled)["drafts"][0],"adopt")["tasks"][0]
    assert not reviews(enabled)
    t=send(enabled,"revise",t,value="change")["tasks"][0]
    complete(enabled,t)
    item=reviews(enabled)[0]
    assert item["rounds"][0]["verified"]==[3]
    assert item["rounds"][1]["verified"] is None and item["redos"]==1


def test_adopted_before_delivery_has_partial_observation(enabled):
    change(enabled)
    run(enabled,"tested")
    t=edit(enabled,"adopt",view(enabled)["drafts"][0],"adopt")["tasks"][0]
    t=send(enabled,"submit",t)["tasks"][0]
    state=send(enabled,"finish",t,value="checked")
    item=state["receipt"]
    assert item["compare"] is None and item["topic"]=="redo"
    assert item["rounds"][0]["verified"] is None and item["rounds"][0]["tested"] is None
    assert reviews(enabled)==[item]


@pytest.mark.parametrize("op",["ignore","forget"])
def test_previous_timer_correction_survives_closing_memory(user,clock,op):
    change(user)
    timer(user,"enable")
    t=create(user)
    focus(user,t)
    clock(0,90)
    timer(user,"stop")
    ref=get(user,"interrupt")["refs"][0]["ref"]
    change(user,op,"interrupt",ref if op=="ignore" else "forget-topic")
    change(user,"disable")
    clock(0,120)
    t=send(user,"submit",t)["tasks"][0]
    result=send(user,"finish",t,value="checked")
    assert result["receipt"]["timers"]==[] and not reviews(user)


def test_history_is_strictly_later_same_kind_and_max_three(enabled,clock):
    change(enabled)
    first=confirm(enabled,"deliver")["receipt"]
    confirm(enabled,"compare","deliver")
    clock(1)
    confirm(enabled,"compare","deliver",kind="build")
    for n in range(2,6):
        clock(n)
        confirm(enabled,*(["compare","deliver"] if n%2 else ["deliver"]))
    r=next(r for r in reviews(enabled) if r["task"]==first["task"])
    assert [x["hit"] for x in r["follow"]]==[False,True,False]
    assert r["title"]==first["title"]
    assert not reviews(enabled)[0]["follow"]
    clock(28)
    assert first["task"] not in {r["task"] for r in reviews(enabled)}


def test_ignore_restore_forget_and_clear(enabled,clock):
    change(enabled)
    confirm(enabled,"deliver")
    clock(1)
    confirm(enabled,"compare","deliver","verify")
    ref=get(enabled,"compare")["refs"][0]["ref"]
    change(enabled,"ignore","compare",ref)
    assert reviews(enabled)[0]["compare"] is None and reviews(enabled)[1]["follow"]==[]
    change(enabled,"restore","compare",ref)
    assert reviews(enabled)[1]["follow"][0]["hit"]
    change(enabled,"forget","verify","forget-topic")
    assert all(r["rounds"][0]["verified"] is None for r in reviews(enabled))
    ref=get(enabled)["refs"][0]["ref"]
    change(enabled,"ignore","redo",ref)
    assert len(reviews(enabled))==1
    change(enabled,"clear",value="erase-memory")
    assert not reviews(enabled)
    assert len(send(enabled,"view")["tasks"])==2


def test_focus_requires_eligible_timer_and_return(user,clock):
    change(user)
    timer(user,"enable")
    t=create(user)
    focus(user,t)
    clock(0,90)
    t=send(user,"interrupt",t)["tasks"][0]
    clock(0,150)
    t=send(user,"resume",t)["tasks"][0]
    clock(0,195)
    complete(user,t)
    r=reviews(user)[0]
    assert r["topic"]=="interrupt"
    block=r["timers"][0]
    assert block["seconds"]==135 and block["interruptions"]==block["returns"]==1
    assert "step" not in str(r)
    ref=get(user,"interrupt")["refs"][0]["ref"]
    change(user,"ignore","interrupt",ref)
    assert not reviews(user)[0]["timers"]
    change(user,"restore","interrupt",ref)
    assert reviews(user)[0]["timers"]==[block]
    timer(user,"disable")
    assert not reviews(user)[0]["timers"]


def test_global_project_isolation_pause_exclusion(enabled,tmp_path,clock):
    change(enabled)
    action(enabled,"live","on")
    for i,folder in enumerate(["privateA","privateB","privateA"]):
        clock(i)
        token=grant(enabled,tmp_path/folder,str(i))
        d=dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind="build"))
        dispatch(enabled,"work_step",dict(session=token,handle=d["handle"],rev=1,event="deliver"))
        edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    records=reviews(enabled)
    assert len(records)==3 and "private" not in str(records)
    assert records[2]["follow"]==[dict(task=records[0]["task"],ended=records[0]["ended"],hit=False)]
    assert not records[1]["follow"]
    action(enabled,"paused","on")
    assert not reviews(enabled)
    action(enabled,"paused","off")
    action(enabled,"exclude",str(tmp_path/"privateA"))
    assert reviews(enabled)==[records[1]]


def test_no_receipt_for_paused_project_without_memory(enabled,tmp_path):
    action(enabled,"live","on")
    token=grant(enabled,tmp_path)
    d=dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind="fix"))
    dispatch(enabled,"work_step",dict(session=token,handle=d["handle"],rev=1,event="deliver"))
    action(enabled,"paused","on")
    state=edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    assert "receipt" not in state and state["tasks"][0]["state"]=="done"


def test_independent_assessment_and_scope(enabled):
    change(enabled)
    confirm(enabled,"deliver")
    other=coach.Ledger(enabled.path,"another")
    send(other,"enable")
    change(other)
    assert not reviews(other)
    send(enabled,"assess",plan=PRE)
    assert not reviews(enabled)
    result=send(enabled,"finish",send(enabled,"submit",create(enabled))["tasks"][0],value="checked")
    assert "receipt" not in result


@pytest.mark.parametrize("damage",["finish","revise","actor","order"])
def test_incomplete_evidence_does_not_generate_advice(enabled,damage):
    change(enabled)
    confirm(enabled,"tested","deliver","change","deliver")
    with enabled.tx() as db:
        if damage in ("finish","revise"):
            db.execute("DELETE FROM outcomes WHERE result=?",(damage,))
        else:
            payload=json.loads(db.execute("SELECT payload FROM events WHERE rev=1").fetchone()[0])
            e=payload["timeline"][1]
            if damage=="actor":
                e["actor"]="user"
            else:
                e["event"]="verify"
                e["actor"]="user"
            db.execute("UPDATE events SET payload=? WHERE rev=1",(json.dumps(payload),))
    assert not reviews(enabled)
