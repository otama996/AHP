"""M10 verification. All tasks and observations use disposable, scoped ledgers."""
import json
import sqlite3

import pytest

from coach import Ledger, LESSON
from coach_bridge import invoke
from test_coach import command, ledger, send
from test_drills import begin, pick
from test_growth import clock, solve, PRE, R1
from test_impact import action, note, view


def find(state,key):
    return next(t for t in state["tasks"] if t["id"]==key)


def practice(db,track="ai"):
    t=begin(db,track)
    t=send(db,"hint",t)["tasks"][0]
    for i in range(3):
        t=pick(db,t,correct=i!=0)
    return t


def ref(source,index=0):
    return dict(plan=source["id"],value=str(source["drill"]["answers"][index]["rev"]))


def create(db,source=None,index=0):
    cmd="skill_new" if source else "create"
    return send(db,cmd,title="private goal",criterion="private standard",
                **(ref(source,index) if source else {}))["tasks"][0]


def complete(db,t,redo=False):
    for op in (["submit","revise"] if redo else [])+["submit","finish"]:
        t=find(send(db,op,t,value="private evidence" if op in ("revise","finish") else ""),t["id"])
    return t


def report(db,t,minutes=15,**fields):
    defaults=dict(approach="first",checked="yes",turns=2,minutes=minutes)
    return note(db,t["id"],**{**defaults,**fields})


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    action(ledger,"enable")
    return ledger


def test_local_provenance_without_optional_sharing(ledger):
    send(ledger,"enable")
    src=practice(ledger)
    cmd=command("skill_new",title="real work",criterion="pass",**ref(src))
    task=ledger.execute(cmd)["tasks"][0]
    assert task==ledger.execute(cmd)["tasks"][0]
    link=task["transfer"]
    assert link["practice"]==src["id"] and link["answerRev"]==3
    assert link["fromStart"] and link["hinted"] and not link["correct"]
    assert link["action"]==src["drill"]["answers"][0]["action"]
    assert view(ledger)=={"enabled":False,"rev":0}
    send(ledger,"bridge",value="answer")
    status=invoke(ledger,"coach_status",{})
    assert "task" not in status and "real work" not in str(status) and link["skill"] not in str(status)
    send(ledger,"disable")
    assert not send(ledger,"view")["tasks"]
    reopened=Ledger(ledger.path,ledger.scope)
    assert send(reopened,"enable")["tasks"][0]==task
    assert not send(reopened,"erase",value="erase-growth")["enabled"]
    assert not send(reopened,"enable")["tasks"]


def test_invalid_or_incomplete_round_cross_scope_and_spoofing(user):
    t=begin(user)
    t=pick(user,t)
    with pytest.raises(ValueError):
        create(user,t)
    send(user,"cancel",t)
    with pytest.raises(ValueError):
        create(user,t)
    src=practice(user)
    other=Ledger(user.path,"other-scope")
    send(other,"enable")
    with pytest.raises(ValueError):
        create(other,src)
    for invalid in ("1","2","99",src["drill"]["answers"][0]["skill"]):
        with pytest.raises(ValueError):
            send(user,"skill_new",plan=src["id"],value=invalid,title="test",criterion="test")
    with pytest.raises(PermissionError),user.tx() as db:
        user.apply(db,command("skill_new",title="test",criterion="test",**ref(src)),"codex",())
    with pytest.raises(ValueError):
        send(user,"skill_bind",src,**ref(src))


def test_associate_unlink_and_relink_until_submission(user):
    t=create(user)
    src=practice(user)
    bound=find(send(user,"skill_bind",t,**ref(src)),t["id"])
    assert not bound["transfer"]["fromStart"] and bound["title"]==t["title"]
    for original in (t,bound):
        with pytest.raises(ValueError):
            send(user,"skill_bind",original,**ref(src,1))
    released=find(send(user,"skill_unbind",bound),t["id"])
    assert "transfer" not in released
    linked=find(send(user,"skill_bind",released,**ref(src,1)),t["id"])
    assert linked["transfer"]["answerRev"]!=bound["transfer"]["answerRev"]
    submitted=find(send(user,"submit",linked),t["id"])
    revised=find(send(user,"revise",submitted,value="try again"),t["id"])
    for item in (submitted,revised):
        with pytest.raises(ValueError):
            send(user,"skill_unbind",item)
    done=complete(user,revised)
    data=report(user,done,applied="guided")
    assert data["transfers"][0]["used"]==1 and not data["transfers"][0]["comparisons"]
    assert data["items"][0]["revisions"]==1
    assert "private" not in str(data)


def test_active_assessment_hides_guidance_and_rejects_links(user,clock):
    solve(user,PRE,"20120")
    solve(user,LESSON,"10210")
    src=practice(user)
    task=create(user,src)
    clock(1)
    state=send(user,"assess",plan=R1)
    assert find(state,task["id"])["transfer"]=={"available":False}
    with pytest.raises(ValueError):
        create(user,src)
    send(user,"pause",state["tasks"][0])
    with pytest.raises(ValueError):
        send(user,"skill_unbind",task)


def test_review_consent_due_edge_and_retraction(user,clock):
    plain=complete(user,create(user))
    with pytest.raises(ValueError):
        report(user,plain,applied="alone")
    src=practice(user)
    linked=complete(user,create(user,src))
    with pytest.raises(ValueError):
        report(user,linked,applied="invalid")
    row=report(user,linked,applied="guided")["transfers"][0]
    assert row["used"]==1 and row["alone"]==row["due"]==0
    clock(7,-1)
    with pytest.raises(ValueError):
        report(user,linked,applied="alone",reuse="alone")
    clock(7)
    with pytest.raises(ValueError):
        report(user,linked,applied="no",reuse="alone")
    row=report(user,linked,applied="alone",reuse="alone")["transfers"][0]
    assert row["reused"]==row["due"]==row["reported"]==1 and row["again"]==[]
    action(user,"disable")
    assert "transfers" not in view(user)
    with pytest.raises(PermissionError):
        report(user,linked,applied="alone")
    action(user,"enable")
    row=action(user,"remove",linked["id"])["transfers"][0]
    assert row["used"]==row["known"]==0 and not row["comparisons"]
    assert row["ids"]==[linked["id"]]
    action(user,"clear",value="erase-impact")
    assert "transfers" not in view(user)
    assert send(user,"view")["tasks"][0]==linked


def test_later_task_requires_creation_after_week_and_same_skill(user,clock):
    src=practice(user)
    first=complete(user,create(user,src))
    report(user,first,applied="guided")
    clock(7,-1)
    early=create(user,src)
    clock(7)
    t=complete(user,early)
    report(user,t,applied="alone")
    report(user,complete(user,create(user,src,1)),applied="alone")
    assert not any(r["again"] for r in view(user)["transfers"])
    later=complete(user,create(user,src))
    row=report(user,later,applied="alone")["transfers"][0]
    assert row["again"]==[later["id"]] and row["reported"]==0
    assert not report(user,later,applied="no")["transfers"][0]["again"]


def test_matched_comparison_limits_scope_coverage_and_quality(user,clock):
    clock(0)
    report(user,complete(user,create(user)),minutes=900)
    clock(2)
    controls=[]
    for minute in [50,55,60]:
        t=complete(user,create(user))
        report(user,t,minutes=minute,turns=5)
        controls.append(t["id"])
    report(user,complete(user,create(user)),minutes=999,kind="work")
    report(user,complete(user,create(user)),minutes=999,approach="assisted")
    clock(92)
    src=practice(user)
    report(user,complete(user,create(user)),minutes=999)
    report(user,complete(user,create(user,src)),minutes=999,applied="no")
    report(user,complete(user,create(user,src)),minutes=999)
    after=[]
    for m in (20,30,40):
        t=complete(user,create(user,src),redo=m==40)
        after.append(t["id"])
        row=report(user,t,minutes=m,applied="alone")["transfers"][0]
        comp=row["comparisons"][0]
        if len(after)<3:
            assert not comp["delta"]
    assert row["known"]==4 and row["used"]==3 and len(row["ids"])==5
    assert set(comp["before"]["ids"])==set(controls) and set(comp["after"]["ids"])==set(after)
    assert comp["delta"]==dict(minutes=-25,turns=-3,checked=0,once=-33.3)
    assert "首次验收通过率下降" in comp["status"]
    assert comp["after"]["once"]==dict(n=3,yes=2,value=66.7)
    action(user,"remove",controls[0])
    assert not view(user)["transfers"][0]["comparisons"][0]["delta"]
    clock(182)
    assert not view(user)["transfers"][0]["comparisons"]


def test_unverifiable_round_never_counts_as_transfer(user):
    src=practice(user)
    t=complete(user,create(user,src))
    report(user,t,applied="alone")
    with sqlite3.connect(user.path) as db:
        data=json.loads(src["events"][0]["payload"])
        data["bank"]="changed"
        db.execute("UPDATE events SET payload=? WHERE task=? AND rev=1",(json.dumps(data),src["id"]))
    state=send(user,"view")
    assert state["tasks"][0]["transfer"]=={"available":False}
    assert not state["impact"]["transfers"]
    assert state["tasks"][0]["state"]=="done"


def test_keep_legacy_report_format_and_never_clear_use_implicitly(user):
    plain=complete(user,create(user))
    report(user,plain)
    with user.tx() as db:
        content=db.execute("SELECT report FROM impact_notes_v1").fetchone()["report"]
        assert "applied" not in json.loads(content)
    task=complete(user,create(user,practice(user)))
    report(user,task,applied="guided")
    assert report(user,task,minutes=5)["transfers"][0]["used"]==1
    assert report(user,task,applied="unknown")["transfers"][0]["known"]==0


def test_association_preserves_active_focus(user,clock):
    from test_focus import change,start,state
    src=practice(user)
    task=create(user)
    change(user,"enable")
    timer=start(user,task)
    linked=find(send(user,"skill_bind",task,**ref(src)),task["id"])
    assert timer==state(user)
    clock(0,30)
    complete(user,linked)
    assert state(user)["active"] is None and state(user)["totals"]["seconds"]==30


def test_quality_gate_and_independent_work_without_ai(user,clock):
    for _ in range(3):
        old=complete(user,create(user))
        note(user,old["id"],approach="solo",checked="yes",minutes=42)
    clock(1)
    src=practice(user,"check")
    for _ in range(3):
        new=complete(user,create(user,src))
        data=note(user,new["id"],approach="solo",applied="alone",minutes=28)
    comparison=data["transfers"][0]["comparisons"][0]
    assert "暂不解读" in comparison["status"] and comparison["delta"]=={"minutes":-14,"once":0}
    assert comparison["after"]["turns"]=={"n":0,"value":None}
