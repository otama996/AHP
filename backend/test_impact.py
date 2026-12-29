"""M7 acceptance checks against disposable SQLite ledgers."""
import json
from uuid import uuid4

import pytest

from coach import Command, Ledger, LESSON
from coach_bridge import invoke
from test_coach import ledger, send
from test_growth import clock, solve, PRE, R1
from test_partner import change, panel, adopt


def view(db):
    return send(db, "view")["impact"]


def action(db, op, task="", value=""):
    return db.execute(Command(action="impact_"+op,task=task,value=value,rev=view(db)["rev"],
                              nonce=uuid4().hex))["impact"]


def note(db, task, **kwargs):
    return action(db,"note",task,json.dumps({"kind":"build",**kwargs}))


def complete(db, t=None, redo=False):
    if not t:
        t=send(db,"create",title="PRIVATE",criterion="SECRET")["tasks"][0]
    t=send(db,"submit",t)["tasks"][0]
    if redo:
        t=send(db,"revise",t,value="sensitive reason")["tasks"][0]
        t=send(db,"submit",t)["tasks"][0]
    return send(db,"finish",t,value="sensitive evidence")["tasks"][0]["id"]


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    action(ledger,"enable")
    return ledger


def test_default_opt_out(ledger):
    with pytest.raises(PermissionError):
        send(ledger,"impact_enable")
    send(ledger,"enable")
    assert view(ledger)=={"enabled":False,"rev":0}
    with ledger.tx() as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'impact%'" ).fetchone()
    with pytest.raises(PermissionError):
        action(ledger,"note")
    with pytest.raises(PermissionError),ledger.tx() as db:
        ledger.apply(db,Command(action="impact_enable"),"codex",())


def test_timing_edit_delete_and_no_leak(user,clock):
    task=complete(user,redo=True)
    clock(7,-1)
    with pytest.raises(ValueError):
        note(user,task,reuse="alone")
    clock(7)
    snapshot=send(user,"view")
    p=note(user,task,approach="first",minutes=50,turns=2,checked="yes",reuse="alone")
    assert p["items"][0]["due"] and p["items"][0]["revisions"]==1
    assert all(word not in str(p) for word in ["PRIVATE","SECRET","sensitive"])
    cur=p["windows"]["28"]["build"]["current"]
    assert cur["once"]["value"]==0 and cur["reuse"]["value"]==100
    assert cur["solo"]["value"]==0 and cur["first"]["value"]==100
    note(user,task,approach="solo",reuse="guided")
    newer=view(Ledger(user.path,user.scope))
    cur=newer["windows"]["28"]["build"]["current"]
    assert cur["ai"]==0 and cur["solo"]["value"]==100 and cur["reuse"]["value"]==0
    assert cur["minutes"]["value"] is None
    assert action(user,"remove",task)["items"][0]["note"] is None
    assert snapshot["tasks"]==send(user,"view")["tasks"]
    assert snapshot["growth"]==send(user,"view")["growth"]


@pytest.mark.parametrize("fields",[{"turns":1},{"minutes":False},{"minutes":-2},{"kind":"invalid"},
                                   {"turns":0,"approach":"assisted"},{"message":"raw text"},{"turns":3,"approach":"solo"}])
def test_bad_evidence_rejected(user,fields):
    task=complete(user)
    with pytest.raises(ValueError):
        note(user,task,**fields)
    assert view(user)["rev"]==1 and not view(user)["items"][0]["note"]


def test_boundaries_unknowns_and_category_mix(user,clock):
    complete(user) # exactly 56 days earlier, excluded
    for day,durations in [(28,[10,100,20]),(29,[5,12,10])]:
        clock(day)
        for m in durations:
            task=complete(user)
            note(user,task,approach="assisted",minutes=m,turns=3,checked="yes")
    task=complete(user)
    note(user,task,kind="study",approach="first",minutes=500,turns=1)
    complete(user)
    clock(56)
    report=view(user)
    groups=report["windows"]["28"]
    build=groups["build"]
    assert build["previous"]["tasks"]==3 and build["current"]["tasks"]==3
    assert build["changes"]["minutes"]==-10 and build["changes"]["turns"]==0
    assert "minutes" not in groups["all"]["changes"] and not groups["study"]["changes"]
    assert groups["all"]["current"]["tasks"]==5 and groups["all"]["current"]["reported"]==4
    assert groups["all"]["current"]["checked"]["n"]==3
    assert not report["windows"]["7"]["all"]["current"]["tasks"]
    assert report["windows"]["90"]["all"]["current"]["tasks"]==9


def test_scope_nonce_and_erasure(user):
    task=complete(user)
    c=Command(action="impact_note",nonce="once",rev=1,task=task,value='{"kind":"work"}')
    assert user.execute(c)==user.execute(c)
    with pytest.raises(ValueError):
        user.execute(c.model_copy(update={"value":'{"kind":"build"}'}))
    with pytest.raises(ValueError):
        user.execute(c.model_copy(update={"nonce":"different"}))
    other=Ledger(user.path,"other")
    send(other,"enable")
    action(other,"enable")
    assert not view(other)["items"]
    with pytest.raises(ValueError):
        note(other,task)
    action(other,"clear",value="erase-impact")
    assert view(user)["items"][0]["note"]
    send(user,"disable")
    assert not send(user,"enable")["impact"]["enabled"]
    assert action(user,"enable")["items"][0]["note"]
    assert not action(user,"clear",value="erase-impact")["enabled"]
    assert send(user,"view")["tasks"][0]["id"]==task
    action(user,"enable")
    note(user,task)
    send(user,"erase",value="erase-growth")
    assert send(user,"enable")["impact"]["rev"]==0


def test_m4_evidence_separate_from_self_reports(user,clock):
    solve(user,PRE,"20121")
    solve(user,LESSON,"10210")
    clock(1)
    solve(user,R1,"02101")
    p=view(user)
    assert not p["items"]
    assert p["reasoning"]["transfer"]==dict(n=1,yes=1,value=100)
    assert p["reasoning"]["span"]==1 and p["reasoning"]["delta"]==20
    for t in send(user,"view")["tasks"]:
        with pytest.raises(ValueError):
            note(user,t["id"])
    send(user,"bridge",value="read")
    assert "impact" not in invoke(user,"coach_status",{})


def test_partner_comparison_and_user_priority(user,clock):
    with pytest.raises(PermissionError):
        action(user,"adapt",value="on")
    change(user,"enable")
    records=[]
    for style in ("brief","example"):
        change(user,"style",style)
        for _ in range(3):
            offer=panel(user)["offer"]
            if offer["method"]=="verify":
                change(user,"exclude",plan=offer["token"])
            t=adopt(user)
            records.append(complete(user,t))
            change(user,"feedback","skip",t["id"])
    change(user,"style","auto")
    clock(8)
    for i,task in enumerate(records):
        note(user,task,reuse="alone" if i>=3 else "no")
        if i==4:
            assert not view(user)["guidance"][0]["preferred"]
    report=view(user)
    assert report["guidance"][0]["preferred"]=="example"
    assert panel(user)["offer"]["form"]=="brief"
    action(user,"adapt",value="on")
    assert panel(user)["offer"]["form"]=="example"
    assert change(user,"style","ask")["offer"]["form"]=="ask"
    assert not change(user,"disable")["enabled"]
    assert not view(user)["adapt"] and not view(user)["guidance"]
    change(user,"enable")
    assert not view(user)["adapt"]
    change(user,"clear","erase-partner")
    assert not view(user)["guidance"] and len(view(user)["items"])==6


def test_faster_but_worse_verification_does_not_get_praised(user,clock):
    for day,minutes in [(0,60),(30,25)]:
        clock(day)
        for _ in range(3):
            note(user,complete(user),approach="assisted",minutes=minutes,checked="no" if day else "yes")
    result=view(user)["windows"]["28"]["build"]
    assert result["changes"]["checked"]==-100 and "下降了" in result["interpretation"]


def test_focus_periods_do_not_leak_step_or_ignore_opt_out(user,clock):
    from test_focus import start,change as timer
    assert view(user)["focus"] is None
    timer(user,"enable")
    t=send(user,"create",title="hidden",criterion="SECRET")["tasks"][0]
    start(user,t,"45")
    clock(0,30)
    t=send(user,"interrupt",t)["tasks"][0]
    clock(0,90)
    t=send(user,"resume",t)["tasks"][0]
    clock(0,2760)
    assert view(user)["focus"]["7"]["current"]["rate"] is None
    start(user,t,"25")
    clock(8)
    before=view(user)["focus"]["7"]["previous"]
    assert before["blocks"]==2 and before["seconds"]==4200
    assert before["rate"]==0.9 and before["recovery"]["value"]==60
    assert "local step" not in str(before)
    timer(user,"disable")
    assert not view(user)["focus"]
