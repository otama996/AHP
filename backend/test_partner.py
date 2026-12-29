import json
from uuid import uuid4

import pytest

import partner
from assessment_bank import PRE
from coach import Command, Ledger, LESSON
from coach_bridge import invoke
from test_coach import ledger, send
from test_growth import solve, R1, clock


def panel(db, plans=None):
    return db.execute(Command(action="view"),plans=plans)["partner"]


def change(db, op, value="", plan="", plans=None):
    return db.execute(Command(action="partner_"+op,value=value,plan=plan,nonce=uuid4().hex,
                             rev=panel(db,plans)["rev"]),plans=plans)["partner"]


def adopt(db):
    result=change(db,"adopt",plan=panel(db)["offer"]["token"])
    task=send(db,"view")["tasks"][0]
    assert task["id"]==result["active"]["task"]
    return task


@pytest.fixture
def user(ledger):
    send(ledger,"enable")
    change(ledger,"enable")
    return ledger


def test_default_no_memory_or_external_read(ledger):
    with pytest.raises(PermissionError):
        send(ledger,"partner_enable")
    send(ledger,"enable")
    assert panel(ledger)==dict(enabled=False,rev=0)
    with ledger.tx() as db:
        assert not partner.exists(db)
    send(ledger,"bridge",value="answer")
    with pytest.raises(PermissionError):
        invoke(ledger,"partner_guide",{})
    assert "partner" not in invoke(ledger,"coach_status",{})


def test_profile_uses_only_counts_and_stale_evidence_fails(user):
    report=[dict(id="verify-v1",refs=[dict(chat="PRIVATE",item="SECRET")],reason="NEVER")]
    p=panel(user,report)
    assert p["offer"]["method"]=="verify" and "1 个" in p["offer"]["why"]
    assert all(x not in str(p) for x in ("PRIVATE","SECRET","NEVER"))
    with pytest.raises(ValueError):
        change(user,"adopt",plan=p["offer"]["token"])
    assert not send(user,"view")["tasks"]


def test_adoption_replay_style_and_feedback(user):
    before=send(user,"view")
    offer=before["partner"]["offer"]
    cmd=Command(action="partner_adopt",nonce="once",rev=1,plan=offer["token"])
    view=user.execute(cmd)
    assert view==user.execute(cmd) and len(view["tasks"])==1
    with pytest.raises(ValueError):
        user.execute(cmd.model_copy(update={"nonce":"stale"}))
    t=view["tasks"][0]
    assert t["title"]==offer["title"] and t["criterion"]==offer["criterion"]
    with pytest.raises(ValueError):
        change(user,"feedback","helpful",t["id"])
    t=send(user,"submit",t)["tasks"][0]
    send(user,"finish",t,value="PRIVATE")
    after=change(user,"feedback","unhelpful",t["id"])
    assert after["offer"]["style"]!=offer["style"]
    assert after["offer"]["method"]!=offer["method"]
    assert after["history"][0]["response"]=="unhelpful"
    assert "PRIVATE" not in str(after)
    assert send(user,"view")["growth"]==before["growth"]
    assert panel(Ledger(user.path,user.scope))==after
    corrected=change(user,"correct","helpful",t["id"])
    assert corrected["history"][0]["response"]=="helpful"
    assert corrected["offer"]["style"]==offer["style"]
    assert len(panel(Ledger(user.path,user.scope))["history"])==1
    with pytest.raises(ValueError):
        change(user,"correct","skip","wrong")
    assert change(user,"style","ask")["offer"]["style"]=="先问一个问题"


def test_cancelled_task_never_counts_as_helpful(user):
    t=adopt(user)
    send(user,"cancel",t)
    with pytest.raises(ValueError):
        change(user,"feedback","helpful",t["id"])
    result=change(user,"feedback","skip",t["id"])
    assert not result["history"][0]["editable"]
    with pytest.raises(ValueError):
        change(user,"correct","helpful",t["id"])


def test_skipped_verify_plan_is_not_suggested_as_fallback(user):
    plans=[dict(id="verify-v1",refs=[{"item":1}],title="personal",criterion="verified")]
    user.execute(Command(action="skip",plan="verify-v1",nonce="skipped"),plans=plans)
    p=panel(user,plans)
    assert p["offer"]["method"]=="goal"
    assert change(user,"exclude",plan=p["offer"]["token"],plans=plans)["offer"] is None


def test_exclude_restore_and_manual_preference(user):
    p=change(user,"style","example")
    assert p["offer"]["form"]=="example"
    for _ in range(2):
        p=change(user,"exclude",plan=p["offer"]["token"])
    assert p["offer"] is None and len(p["excluded"])==2
    assert change(user,"restore")["offer"]["method"]=="goal"
    with pytest.raises(ValueError):
        change(user,"style","prompt injection")


def test_growth_recurring_misses_and_trend(user,clock):
    solve(user,PRE,"20121")
    assert panel(user)["offer"]["method"]=="transfer"
    solve(user,LESSON,"10210")
    clock(1)
    solve(user,R1,"00000")
    offer=panel(user)["offer"]
    assert offer["method"]=="transfer" and "训练前测、复测 1" in offer["why"]
    assert offer["form"]=="example" and "-40" in offer["why"]


def test_rework_recognized_without_text(user):
    t=send(user,"create",title="PRIVATE",criterion="SECRET")["tasks"][0]
    for i in range(2):
        t=send(user,"submit",t)["tasks"][0]
        t=send(user,"revise",t,value="RAW")["tasks"][0]
    result=panel(user)["offer"]
    assert result["method"]=="split" and t["id"][:8] in result["why"]
    assert all(v not in str(result) for v in ("PRIVATE","SECRET","RAW"))


@pytest.mark.parametrize("response,expected",[("helpful","return"),("dismiss","goal"),("mute","goal")])
def test_intervention_response(user,clock,response,expected):
    from test_focus import start,change as timer
    timer(user,"enable")
    timer(user,"prompt_on")
    t=send(user,"create",title="PRIVATE",criterion="secret")["tasks"][0]
    start(user,t)
    for _ in range(2):
        t=send(user,"interrupt",t)["tasks"][0]
        t=send(user,"resume",t)["tasks"][0]
    timer(user,response)
    timer(user,"stop")
    p=panel(user)
    assert p["offer"]["method"]==expected
    assert "local step" not in str(p)
    timer(user,"clear",value="erase-focus")
    assert panel(user)["offer"]["method"]=="goal"


def test_minimal_codex_guide_and_expiry(user,clock):
    t=adopt(user)
    with pytest.raises(ValueError):
        change(user,"share",plan=t["id"])
    send(user,"bridge",value="read")
    with pytest.raises(ValueError):
        change(user,"share",plan="wrong")
    with pytest.raises(PermissionError):
        invoke(user,"partner_guide",{})
    change(user,"share",plan=t["id"])
    result=invoke(user,"partner_guide",{})
    assert set(result)=={"title","style","opening","action","criterion"}
    assert t["id"] not in str(result)
    assert "partner" not in invoke(user,"coach_status",{})
    clock(1,-1)
    assert invoke(user,"partner_guide",{})==result
    clock(1)
    assert not panel(user)["sharedUntil"]
    with pytest.raises(PermissionError):
        invoke(user,"partner_guide",{})


@pytest.mark.parametrize("action",["pause","assess","disable","bridge","partner_disable","partner_revoke"])
def test_permission_loss_does_not_auto_restore(user,action):
    t=adopt(user)
    send(user,"bridge",value="read")
    change(user,"share",plan=t["id"])
    if action=="pause":
        paused=send(user,"pause",t)["tasks"][0]
        send(user,"resume",paused)
    elif action=="assess":
        test=send(user,"assess",plan=PRE)["tasks"][0]
        assert panel(user)["locked"] and "active" not in panel(user)
        test=send(user,"pause",test)["tasks"][0]
        assert panel(user)["locked"]
        send(user,"cancel",test)
    elif action=="disable":
        send(user,"disable")
        send(user,"enable")
        change(user,"enable")
        send(user,"bridge",value="read")
    elif action=="bridge":
        send(user,"bridge",value="off")
        send(user,"bridge",value="read")
    elif action=="partner_disable":
        change(user,"disable")
        change(user,"enable")
    else:
        change(user,"revoke")
    assert panel(user)["sharedUntil"] is None
    with pytest.raises(PermissionError):
        invoke(user,"partner_guide",{})


def test_memory_deletion_and_scope(user):
    t=adopt(user)
    other=Ledger(user.path,"other")
    send(other,"enable")
    assert not panel(other)["enabled"]
    change(other,"enable")
    assert change(user,"clear","erase-partner")==dict(enabled=False,rev=0)
    assert send(user,"view")["tasks"][0]["id"]==t["id"]
    change(user,"enable")
    send(user,"erase",value="erase-growth")
    send(user,"enable")
    assert not panel(user)["enabled"] and panel(other)["enabled"]
    with user.tx() as db:
        assert not db.execute("SELECT * FROM partner_v1 WHERE scope=?",(user.scope,)).fetchone()
        with pytest.raises(PermissionError):
            user.apply(db,Command(action="partner_enable"),"codex",())
