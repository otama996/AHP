"""M15 contract tests on isolated ledgers. No personal tasks, model or browser."""
from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

import pytest
from coach import Ledger,Command
from coach_bridge import invoke,session_start,rpc
from test_coach import ledger,send
from test_fieldwork import user,clock,change,record,summary
from test_growth import PRE

DENIED=(PermissionError,ValueError)


def view(db):
    return send(db,"view")["companion"]


def edit(db,action,draft=None,value="",title=""):
    return send(db,"companion_"+action,draft,plan=view(db)["tag"],value=value,title=title)


@pytest.fixture
def enabled(user):
    change(user)
    edit(user,"enable")
    return user


def ready(db):
    return invoke(db,"work_ready",{})["ticket"]


def start(db,kind="fix",ticket=None):
    return invoke(db,"work_start",dict(ticket=ticket or ready(db),kind=kind))


def step(db,d,event):
    return invoke(db,"work_step",dict(handle=d["handle"],rev=d["rev"],event=event))


def run(db,*events):
    d=start(db)
    for event in events:
        d.update(step(db,d,event))
    return d


def selection(db,items):
    return Command(action="companion_confirm_many",nonce=uuid4().hex,plan=view(db)["tag"],
                   value=",".join(d["id"]+":"+str(d["rev"]) for d in items))


def test_multi_confirm_only_selected_once_with_evidence(enabled):
    for events in [("deliver",),("deliver","change","tested","deliver"),("deliver","verify","accept")]:
        run(enabled,*events)
    drafts=view(enabled)["drafts"]
    cmd=selection(enabled,drafts[:2])
    with enabled.tx() as db,pytest.raises(PermissionError):
        enabled.apply(db,cmd,"codex",())
    state=enabled.execute(cmd)
    assert state["companion"]["drafts"]==drafts[2:]
    tasks=state["tasks"]
    assert len(tasks)==2 and all(t["state"]=="done" for t in tasks)
    for t in tasks:
        assert t["events"][-1]["origin"]=="app" and t["outcomes"][-1]["kind"]=="self_report"
        timeline=json.loads(t["events"][0]["payload"])["timeline"]
        assert timeline in [d["events"] for d in drafts[:2]]
    with pytest.raises(ValueError):
        enabled.execute(cmd)
    assert send(enabled,"view")["tasks"]==tasks


@pytest.mark.parametrize("invalid",["duplicate","short","large","changed","detached","wrong-plan","unsubmitted","rename"])
def test_multi_confirm_rejects_entire_stale_or_ambiguous_set(enabled,invalid):
    for _ in range(6 if invalid=="large" else 2):
        run(enabled,"tested","deliver")
    drafts=view(enabled)["drafts"]
    if invalid=="duplicate":
        drafts=[drafts[0]]*2
    if invalid=="short":
        drafts=drafts[:1]
    if invalid=="unsubmitted":
        run(enabled,"deliver","change","tested")
        drafts=view(enabled)["drafts"]
    cmd=selection(enabled,drafts)
    if invalid=="changed":
        edit(enabled,"kind",drafts[-1],"review")
    if invalid=="detached":
        edit(enabled,"undo",drafts[-1])
        cmd=selection(enabled,view(enabled)["drafts"])
    if invalid=="wrong-plan":
        cmd=cmd.model_copy(update={"plan":"wrong"})
    if invalid=="rename":
        cmd=cmd.model_copy(update={"title":"overwrite"})
    before=view(enabled)["drafts"]
    with pytest.raises(DENIED):
        enabled.execute(cmd)
    assert view(enabled)["drafts"]==before and not send(enabled,"view")["tasks"]


def test_multi_confirm_parallel_clicks(enabled):
    for _ in range(5):
        run(enabled,"deliver")
    cmd=selection(enabled,view(enabled)["drafts"])
    def confirm(_):
        try:
            enabled.execute(cmd)
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(confirm,range(2)))==1
    assert len(send(enabled,"view")["tasks"])==5


def test_new_access_is_separate_and_revocation_invalidates_tickets(user,tmp_path):
    assert not view(user)["enabled"]
    with pytest.raises(PermissionError):
        edit(user,"enable")
    change(user,value="guide")
    with pytest.raises(PermissionError):
        edit(user,"enable")
    change(user)
    with pytest.raises(PermissionError):
        ready(user)
    event=dict(cwd=str(tmp_path),hook_event_name="SessionStart")
    change(user,"auto","on")
    assert "work_start" not in str(session_start(user,event,tmp_path))
    edit(user,"enable")
    assert "work_start" in str(session_start(user,event,tmp_path))
    d=start(user)
    ticket=ready(user)
    change(user,value="off")
    assert not session_start(user,event,tmp_path)
    change(user)
    edit(user,"enable")
    with pytest.raises(DENIED):
        start(user,ticket=ticket)
    with pytest.raises(DENIED):
        step(user,d,"deliver")
    assert not view(user)["drafts"][0]["linked"]


@pytest.mark.parametrize("action",["disable","bridge","context_clear","erase"])
def test_global_off_clear_and_scope_isolation(enabled,action):
    db=enabled
    d=start(db)
    other=Ledger(db.path,"isolated")
    send(other,"enable")
    change(other)
    edit(other,"enable")
    start(other)
    with pytest.raises(PermissionError):
        step(other,d,"deliver")
    with pytest.raises(DENIED):
        start(other,ticket=ready(db))
    if action=="context_clear":
        change(db,"clear","erase-context")
    else:
        send(db,action,value={"disable":"","bridge":"off","erase":"erase-growth"}[action])
    with pytest.raises(PermissionError):
        ready(db)
    send(db,"enable")
    assert not view(db)["enabled"]
    assert len(view(db)["drafts"])==int(action in ("bridge","disable"))
    assert len(view(other)["drafts"])==1


def test_event_actor_fixed_no_free_text_or_approval(enabled):
    db=enabled
    draft=start(db)
    for event in ["approve","finish","accept","verify","change","resume","request","PRIVATE",[],None]:
        with pytest.raises(DENIED):
            step(db,draft,event)
    for args in (dict(actor="user"),dict(title="PRIVATE"),dict(rev=True),dict(handle=None)):
        msg=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name="work_step",
                 arguments=dict(dict(handle=draft["handle"],rev=1,event="tested"),**args)))
        response=rpc(msg,db)
        assert response["result"]["isError"] and "PRIVATE" not in str(response)
    assert "PRIVATE" not in str(view(db))
    d=view(db)["drafts"][0]
    with pytest.raises(ValueError):
        edit(db,"confirm",d,"confirm")
    assert not send(db,"view")["tasks"]


def test_only_confirmation_promotes_with_provenance(enabled,clock):
    db=enabled
    d=start(db)
    events=["pause","resume","compare","tested","deliver","change","tested","deliver","verify","accept"]
    tips=[]
    for i,event in enumerate(events):
        clock(0,i+1)
        result=step(db,d,event)
        tips.append("suggestion" in result)
        d.update(result)
    assert sum(tips)==1 and tips[1]
    assert not send(db,"view")["tasks"]
    assert not send(db,"weekly")["days"]
    assert not summary(db)["observations"]
    pending=view(db)["drafts"][0]
    assert d["handle"] not in str(pending) and pending["state"]=="accepted"
    assert [e["actor"] for e in pending["events"]].count("assistant")==4
    state=edit(db,"confirm",pending,"confirm","private title")
    t=state["tasks"][0]
    assert t["title"]=="private title" and t["state"]=="done"
    assert [e["action"] for e in t["events"]]==["create","interrupt","resume","submit","revise","submit","finish"]
    assert t["events"][-1]["origin"]=="app" and all(e["origin"]=="codex" for e in t["events"][:-1])
    assert t["outcomes"][-1]["kind"]=="self_report"
    assert not state["companion"]["drafts"] and not state["growth"]["points"]
    week=send(db,"weekly")
    assert week["field"]==dict(completed=1,first=0,returned=1,conversations=0)
    assert "private title" not in str(week)
    with pytest.raises(DENIED):
        edit(db,"confirm",pending,"confirm")
    with pytest.raises(DENIED):
        step(db,d,"deliver")
    edit(db,"clear",value="erase-drafts")
    assert send(db,"view")["tasks"]==[t]


def test_expiration_stale_revision_and_mute(enabled,clock):
    db=enabled
    key=ready(db)
    clock(1)
    with pytest.raises(DENIED):
        start(db,ticket=key)
    d=start(db)
    old=view(db)["drafts"][0]
    edit(db,"mute",value="on")
    assert "suggestion" not in step(db,d,"compare")
    with pytest.raises(PermissionError):
        invoke(db,"work_guide",dict(scene="reason"))
    with pytest.raises(DENIED):
        step(db,d,"deliver")
    with pytest.raises(DENIED):
        edit(db,"remove",old,"discard")
    edit(db,"mute",value="off")
    d.update(rev=2)
    assert step(db,d,"deliver")["state"]=="review"
    d.update(rev=3)
    assert "suggestion" in step(db,d,"change")
    edit(db,"undo",view(db)["drafts"][0])
    assert not view(db)["drafts"][0]["linked"]
    with pytest.raises(PermissionError):
        step(db,d,"change")


@pytest.mark.parametrize("events,state",[([],"active"),(["pause"],"interrupted"),
        (["deliver"],"review"),(["deliver","accept"],"review")])
def test_manual_takeover_keeps_state_and_allows_finishing(enabled,events,state):
    db=enabled
    d=run(db,*events)
    edit(db,"disable")
    t=edit(db,"adopt",view(db)["drafts"][0],"adopt")["tasks"][0]
    assert t["state"]==state
    if state=="interrupted":
        t=send(db,"resume",t)["tasks"][0]
    if t["state"]=="active":
        t=send(db,"submit",t)["tasks"][0]
    assert send(db,"finish",t,value="pass")["tasks"][0]["state"]=="done"
    with pytest.raises(DENIED):
        step(db,d,"deliver")


def test_corrections_removal_and_assessment_block(enabled):
    db=enabled
    record(db)
    d=run(db,"deliver","change")
    x=view(db)["drafts"][0]
    edit(db,"kind",x,"build")
    edit(db,"undo",view(db)["drafts"][0])
    current=view(db)["drafts"][0]
    assert current["kind"]=="build" and current["state"]=="review"
    assert len(current["events"])==2
    send(db,"assess",plan=PRE)
    with pytest.raises(PermissionError):
        ready(db)
    d.update(rev=current["rev"])
    with pytest.raises(PermissionError):
        step(db,d,"change")
    edit(db,"remove",current,"discard")
    assert not view(db)["drafts"]
    assert len(summary(db)["observations"])==1


def test_simultaneous_start_and_update_do_not_duplicate(enabled):
    db=enabled
    ticket=ready(db)
    def race(fn):
        def attempt(_):
            try:
                return fn()
            except DENIED:
                return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            values=list(filter(None,pool.map(attempt,range(4))))
        assert len(values)==1
        return values[0]
    d=race(lambda:start(db,ticket=ticket))
    race(lambda:step(db,d,"deliver"))
    assert len(view(db)["drafts"])==1 and view(db)["drafts"][0]["rev"]==2


def test_local_category_edit_does_not_break_next_model_step(enabled):
    d=start(enabled)
    old=view(enabled)["drafts"][0]
    edit(enabled,"kind",old,"write")
    assert step(enabled,d,"deliver")["rev"]==2
    with pytest.raises(ValueError):
        edit(enabled,"confirm",old,"confirm")
    now=view(enabled)["drafts"][0]
    assert now["rev"]==3 and now["kind"]=="write"


def test_cleared_drafts_cannot_be_restored_with_old_enable_command(user):
    change(user)
    command=Command(action="companion_enable",nonce=uuid4().hex)
    user.execute(command)
    d=start(user)
    edit(user,"clear",value="erase-drafts")
    with pytest.raises(ValueError):
        user.execute(command)
    assert not view(user)["drafts"] and not view(user)["enabled"]
    edit(user,"enable")
    with pytest.raises(PermissionError):
        step(user,d,"deliver")


def test_two_live_drafts_isolate_suggestions_and_outcomes(enabled):
    db=enabled
    a,b=start(db),start(db)
    for item in (a,b):
        assert "suggestion" in step(db,item,"compare")
        item.update(rev=2)
        item.update(step(db,item,"deliver"))
        assert "suggestion" not in step(db,item,"change")
    first,second=view(db)["drafts"]
    assert first["id"]!=second["id"]
    edit(db,"remove",first,"discard")
    assert view(db)["drafts"]==[second]


def test_failed_confirmation_rolls_back_every_table(enabled):
    import sqlite3
    db=enabled
    run(db,"deliver")
    d=view(db)["drafts"][0]
    with db.tx() as sql:
        sql.execute("""CREATE TRIGGER fail_receipt BEFORE INSERT ON outcomes
                       BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        edit(db,"confirm",d,"confirm")
    assert not send(db,"view")["tasks"] and view(db)["drafts"]==[d]
    with db.tx() as sql:
        assert all(not sql.execute("SELECT 1 FROM "+t).fetchone() for t in ("goals","tasks","events","outcomes"))


def test_idle_poll_is_read_only_without_profile_or_task_details(enabled):
    db=enabled
    send(db,"create",title="PRIVATE",criterion="SECRET")
    run(db,"tested")
    before=db.path.read_bytes()
    poll=db.execute(Command(action="companion_poll"))
    assert db.path.read_bytes()==before and len(poll["drafts"])==1
    assert "PRIVATE" not in str(poll) and "SECRET" not in str(poll)
    assert "tasks" not in poll and "growth" not in poll
    send(db,"disable")
    with pytest.raises(PermissionError):
        db.execute(Command(action="companion_poll"))
