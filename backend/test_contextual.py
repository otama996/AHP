"""M17 contract on short-lived ledgers and simulated local approval, never private sessions."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from uuid import uuid4

import pytest

import coach
import contextual
from test_coach import ledger, send
from test_companion import enabled, view, edit, start, step, run
from test_fieldwork import user, clock, PRE, change as dialogue
from test_global_access import action, grant, ready, dispatch
from test_long_term import change as memory, get


def panel(db):
    return view(db)["coaching"]


def control(db, op="enable", value="share-action", task="", tag=None):
    return db.execute(coach.Command(action="scene_"+op, value=value, task=task, nonce=uuid4().hex,
                                   plan=panel(db)["tag"] if tag is None else tag))["companion"]["coaching"]


def history(db, clock, events, count=5, path=None, same_day=False):
    memory(db)
    if path:
        action(db,"live","on")
    for i in range(count):
        clock(0 if same_day else i)
        sequence=events if not callable(events) else events(i)
        if path:
            t=grant(db,path)
            d=dispatch(db,"work_start",dict(session=t,ticket=ready(db,t),kind="fix"))
            for event in sequence:
                d.update(dispatch(db,"work_step",dict(session=t,handle=d["handle"],rev=d["rev"],event=event)))
        else:
            run(db,*sequence)
        edit(db,"confirm",view(db)["drafts"][0],"confirm",title="private name")
    control(db)


REDO=("deliver","change","deliver")


def test_requires_separate_consent_and_version(enabled):
    with enabled.tx() as db:
        assert not contextual.state(db,enabled.scope)["tag"]
        with pytest.raises(PermissionError):
            enabled.apply(db,coach.Command(action="scene_enable"),"codex",())
    stale=panel(enabled)["tag"]
    with pytest.raises(PermissionError):
        control(enabled)
    memory(enabled)
    with pytest.raises(ValueError):
        control(enabled,tag=stale)
    with pytest.raises(PermissionError):
        control(enabled,value="")
    edit(enabled,"mute",value="on")
    with pytest.raises(PermissionError):
        control(enabled)
    edit(enabled,"mute",value="off")
    control(enabled)
    # Explicit opt-in replaces the legacy default with silence for sparse history.
    assert "suggestion" not in step(enabled,start(enabled),"compare")
    control(enabled,"clear","stop-and-delete")
    assert "suggestion" in step(enabled,start(enabled),"compare")


@pytest.mark.parametrize("events,trigger,lead",[
    (REDO,"request",()),
    (("compare","deliver"),"compare",()),
    (("deliver","verify"),"deliver",()),
    (lambda i:REDO if i<2 else ("deliver",),"change",("deliver",)),
    (lambda i:("pause","resume",*REDO) if i<2 else ("deliver",),"resume",("pause",)),
])
def test_advice_only_for_matching_work_once_and_local_evidence(enabled,clock,events,trigger,lead):
    history(enabled,clock,events)
    before=send(enabled,"view")["growth"]
    other=start(enabled,"write")
    assert "suggestion" not in other
    d=start(enabled)
    if trigger!="request":
        assert "suggestion" not in d
        for e in lead:
            result=step(enabled,d,e)
            assert "suggestion" not in result
            d.update(result)
        result=step(enabled,d,trigger)
        d.update(result)
        assert set(result)=={"state","rev","suggestion"}
    assert d["suggestion"]==contextual.advice(trigger,"fix")
    assert len(panel(enabled)["history"])==1
    entry=panel(enabled)["history"][0]
    assert entry["action"]==d["suggestion"] and len(entry["refs"])==5
    assert "private" not in str(entry)
    clock(6)
    assert "suggestion" not in step(enabled,d,"change" if trigger=="deliver" else "deliver")
    assert send(enabled,"view")["growth"]==before


@pytest.mark.parametrize("count,one_day",[(4,False),(8,True)])
def test_insufficient_evidence_and_stale_data(enabled,clock,count,one_day):
    history(enabled,clock,REDO,count,same_day=one_day)
    assert "suggestion" not in start(enabled)
    assert not panel(enabled)["history"]


def test_assistant_checks_are_not_personal_verification(enabled,clock):
    history(enabled,clock,("tested","deliver"))
    assert "suggestion" not in step(enabled,start(enabled),"deliver")


def test_only_recent_approved_evidence(enabled,clock):
    history(enabled,clock,REDO)
    clock(2)
    assert "suggestion" not in start(enabled)
    clock(28)
    assert "suggestion" not in start(enabled)
    clock(5)
    with enabled.tx() as db:
        db.execute("DELETE FROM outcomes WHERE result='finish'")
    assert "suggestion" not in start(enabled)


def test_rate_limits_pause_feedback_undo_and_stale_version(enabled,clock):
    history(enabled,clock,REDO)
    assert start(enabled)["suggestion"]
    first=panel(enabled)
    item=first["history"][0]["id"]
    clock(4,5399)
    assert "suggestion" not in start(enabled)
    clock(4,5400)
    assert start(enabled)["suggestion"]
    clock(4,10800)
    assert "suggestion" not in start(enabled)
    control(enabled,"feedback","skip",item)
    with pytest.raises(ValueError):
        control(enabled,"feedback","undo",item,tag=first["tag"])
    clock(5,10800)
    assert "suggestion" not in start(enabled)
    control(enabled,"feedback","undo",item)
    control(enabled,"feedback","useful",item)
    control(enabled,"pause","on")
    assert panel(enabled)["until"] and "suggestion" not in start(enabled)
    clock(6,10800)
    assert panel(enabled)["until"] is None and start(enabled)["suggestion"]
    clock(35)
    assert not panel(enabled)["history"] and "suggestion" not in start(enabled)


def test_skip_expires_after_seven_days(enabled,clock):
    history(enabled,clock,REDO)
    start(enabled)
    item=panel(enabled)["history"][0]["id"]
    control(enabled,"feedback","skip",item)
    clock(10)
    assert "suggestion" not in start(enabled)
    clock(11)
    assert start(enabled)["suggestion"]


def test_correction_and_forgetting_withdraw_receipts(enabled,clock):
    history(enabled,clock,REDO)
    start(enabled)
    ref=get(enabled)["refs"][0]["ref"]
    memory(enabled,"ignore","redo",ref)
    assert not panel(enabled)["history"]
    clock(5)
    assert "suggestion" not in start(enabled)
    memory(enabled,"restore","redo",ref)
    assert start(enabled)["suggestion"]
    memory(enabled,"forget","redo","forget-topic")
    assert not panel(enabled)["history"]
    clock(6)
    assert "suggestion" not in start(enabled)


@pytest.mark.parametrize("op",["memory","companion","coach","dialogue","erase"])
def test_consent_revocation_purges_derivatives(enabled,clock,op):
    history(enabled,clock,REDO)
    start(enabled)
    if op=="memory":
        memory(enabled,"disable")
        memory(enabled)
    elif op=="companion":
        edit(enabled,"disable")
        edit(enabled,"enable")
    elif op=="dialogue":
        dialogue(enabled,value="off")
    elif op=="coach":
        send(enabled,"disable")
        send(enabled,"enable")
    else:
        send(enabled,"erase",value="erase-growth")
        send(enabled,"enable")
    assert not panel(enabled)["enabled"] and not panel(enabled)["history"]
    with enabled.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM scene_offers").fetchone()[0]==0


def test_assessment_and_mute(enabled,clock):
    history(enabled,clock,REDO)
    edit(enabled,"mute",value="on")
    assert "suggestion" not in start(enabled)
    edit(enabled,"mute",value="off")
    send(enabled,"assess",plan=PRE)
    with pytest.raises(PermissionError):
        start(enabled)
    assert not panel(enabled)["history"]


def test_excluded_and_unrelated_project_and_local_never_receive_hint(enabled,clock,tmp_path):
    path=tmp_path/"private project"
    history(enabled,clock,REDO,path=path)
    def new(p):
        t=grant(enabled,p)
        return dispatch(enabled,"work_start",dict(session=t,ticket=ready(enabled,t),kind="fix"))
    assert "suggestion" not in new(tmp_path/"other")
    assert "suggestion" not in start(enabled)
    result=new(path)
    assert set(result)=={"handle","state","rev","suggestion"}
    assert result["suggestion"]==contextual.advice("request","fix")
    receipt=panel(enabled)["history"][0]
    action(enabled,"paused","on")
    assert not panel(enabled)["history"]
    with pytest.raises(ValueError):
        control(enabled,"feedback","skip",receipt["id"])
    action(enabled,"paused","off")
    assert panel(enabled)["history"]
    action(enabled,"exclude",str(path))
    assert not panel(enabled)["history"]


def test_draft_correction_invalidates_receipt_preserving_cooldown(enabled,clock):
    history(enabled,clock,REDO)
    start(enabled)
    edit(enabled,"kind",view(enabled)["drafts"][0],"write")
    assert not panel(enabled)["history"]
    assert "suggestion" not in start(enabled)


def test_write_error_rolls_back_draft_and_receipt(enabled,clock):
    history(enabled,clock,REDO)
    with enabled.tx() as db:
        db.execute("""CREATE TRIGGER fail_draft BEFORE INSERT ON companion_drafts_v1
                      BEGIN SELECT RAISE(ABORT,'test'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        start(enabled)
    assert not panel(enabled)["history"] and not view(enabled)["drafts"]


def test_parallel_drafts_share_budget(enabled,clock):
    history(enabled,clock,("compare","deliver"))
    drafts=[start(enabled) for _ in range(3)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda d:step(enabled,d,"compare"),drafts))
    assert sum("suggestion" in r for r in results)==1 and len(panel(enabled)["history"])==1

def test_mcp_has_no_authority_to_read_text_or_local_receipts(enabled,clock):
    history(enabled,clock,REDO)
    import companion
    def deny_private(op,table,col,*_):
        if op==sqlite3.SQLITE_READ and (table in ("goals","hub_messages") and col in ("title","criterion","body")
                                       or table=="outcomes" and col=="evidence"):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    with enabled.tx() as db:
        db.set_authorizer(deny_private)
        result=companion.invoke(db,enabled.scope,"work_ready",{},coach.now())
        response=companion.invoke(db,enabled.scope,"work_start",dict(**result,kind="fix"),coach.now())
    assert response["suggestion"]==contextual.advice("request","fix")
    assert set(response)=={"handle","state","rev","suggestion"}
    with pytest.raises(PermissionError):
        dispatch(enabled,"scene_feedback",{})


def test_assessment_hides_history_and_does_not_destroy_it(enabled,clock):
    history(enabled,clock,REDO)
    start(enabled)
    assert panel(enabled)["history"]
    send(enabled,"assess",plan=PRE)
    assert panel(enabled)["restricted"] and not panel(enabled)["history"]
    with enabled.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM scene_offers").fetchone()[0]==1


def test_different_owner_cannot_inherit_or_change_history(enabled,clock):
    history(enabled,clock,REDO)
    start(enabled)
    first=panel(enabled)
    other=coach.Ledger(enabled.path, "other")
    send(other,"enable")
    dialogue(other)
    edit(other,"enable")
    memory(other)
    control(other)
    assert "suggestion" not in start(other)
    assert not panel(other)["history"]
    with pytest.raises(ValueError):
        control(other,"feedback","skip",first["history"][0]["id"])
    assert panel(enabled)==first
