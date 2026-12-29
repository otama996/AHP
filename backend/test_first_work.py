"""Disposable grants only. No account, real conversation or model required."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

import coach
import first_work
from coach_bridge import invoke, session_start
from global_bridge import dispatch
from test_coach import ledger, send
from test_companion import enabled, run, start, step, ready, edit, view, DENIED
from test_fieldwork import user, clock, change, guide, PRE
from test_global_access import action, grant, launch

VALUE = "one-task-24h"


def grant_cmd(db, project=""):
    return coach.Command(action="first_start", task=project, value=VALUE,
                         plan=view(db)["first"]["version"], nonce="start")


def begin(db, project=""):
    return db.execute(grant_cmd(db, project))


def stop(db):
    return send(db,"first_stop",value="stop",plan=view(db)["first"]["version"])


def known(db,path):
    cfg = action(db,"exclude",str(path))
    pid = cfg["projects"][0]["project"]
    action(db,"include",task=pid)
    return pid


def test_external_trial_combined_review_retains_trial_rules(user,tmp_path):
    begin(user,known(user,tmp_path))
    token=grant(user,tmp_path)
    ticket=dispatch(user,"work_ready",dict(session=token))["ticket"]
    d=dispatch(user,"work_start",dict(session=token,kind="review",ticket=ticket))
    args=dict(session=token,handle=d["handle"],rev=d["rev"],event="tested_and_deliver")
    result=dispatch(user,"work_step",args)
    assert result["state"]=="review" and result["rev"]==3 and result["suggestion"]
    with pytest.raises(PermissionError):
        dispatch(user,"work_ready",dict(session=token))
    assert view(user)["drafts"][0]["progress"]["marks"]=={"tested":2,"deliver":3}


def test_single_trial_explicit_scoped_and_nonpersistent(user,tmp_path):
    assert view(user)["first"]["phase"]=="off"
    with user.tx(readonly=True) as db:
        assert not first_work.hub.exists(db,"first_work_v1")
    for bad in (dict(title="body"),dict(value=""),dict(task="unknown"),dict(rev=2),dict(nonce="")):
        with pytest.raises(DENIED):
            user.execute(grant_cmd(user).model_copy(update=bad))
    c=grant_cmd(user)
    state=user.execute(c)
    assert state["companion"]["first"]["phase"]=="ready"
    assert not state["companion"]["enabled"] and not state["share"] and not state["hooks"]
    assert state["fieldwork"]["settings"]["mode"]=="off" and not state["hub"]["live"] and not state["hub"]["sync"]
    with pytest.raises(PermissionError):
        guide(user)
    data=dict(cwd=str(tmp_path),hook_event_name="SessionStart",source="startup")
    assert "work_start" in str(session_start(user,data,tmp_path))
    assert not session_start(user,dict(data,agent_id="child"),tmp_path)
    assert not launch(user,tmp_path/"other")
    with pytest.raises(DENIED):
        user.execute(c)
    other=coach.Ledger(user.path,"different")
    send(other,"enable")
    with pytest.raises(PermissionError):
        ready(other)
    ticket=ready(user)
    stop(user)
    with pytest.raises(DENIED):
        user.execute(c)
    begin(user)
    with pytest.raises(DENIED):
        start(user,ticket=ticket)


def test_original_companion_unaffected(enabled):
    assert view(enabled)["first"] is None
    with pytest.raises(DENIED):
        send(enabled,"first_start",value=VALUE)
    run(enabled)
    run(enabled)
    assert len(view(enabled)["drafts"])==2


def test_legacy_revocation_and_read_only_status(user):
    import runtime_status
    begin(user)
    d=run(user)
    before=user.path.read_bytes()
    state=runtime_status.snapshot(user,None,coach.now(),isolated=True)["coach"]
    assert state["first"]=="draft" and not state["firstExternal"] and not state["companion"]
    assert d["handle"] not in str(state) and view(user)["first"]["draft"] not in str(state)
    assert before==user.path.read_bytes()
    # A pre-M20 disable rotates the tag without touching the new table.
    with user.tx() as db:
        db.execute("UPDATE companion_config_v1 SET tag='legacy' WHERE scope=?",(user.scope,))
    with pytest.raises(PermissionError):
        step(user,d,"deliver")
    assert view(user)["first"]["phase"]=="expired"


def test_one_draft_race_and_replay(user):
    begin(user)
    key=ready(user)
    def attempt(_):
        try:
            return start(user,ticket=key)
        except DENIED:
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(filter(None,pool.map(attempt,range(4))))
    assert len(results)==len(view(user)["drafts"])==1
    with pytest.raises(PermissionError):
        ready(user)
    with pytest.raises(PermissionError):
        step(user,dict(handle="x",rev=1),"tested")
    assert step(user,results[0],"tested")["rev"]==2
    with pytest.raises(DENIED):
        step(user,results[0],"deliver")


def test_one_tip_and_no_implicit_acceptance(user):
    begin(user)
    d=run(user,"tested","deliver")
    assert d["suggestion"]==first_work.TIPS["fix"]
    for event in ("change","deliver","verify","accept"):
        r=step(user,d,event)
        assert "suggestion" not in r
        d.update(r)
    state=send(user,"view")
    assert not state["tasks"]
    poll=user.execute(coach.Command(action="companion_poll"))
    assert poll["first"]["phase"]=="draft"
    assert "handle" not in json.dumps(poll) and "seed" not in json.dumps(poll)
    row=poll["drafts"][0]
    assert row["id"]==poll["first"]["draft"] and row["state"]=="accepted"
    saved=edit(user,"confirm",row,"confirm")
    assert saved["tasks"][0]["state"]=="done"
    assert saved["tasks"][0]["events"][-1]["origin"]=="app"
    assert saved["companion"]["first"]["phase"]=="off"
    with pytest.raises(PermissionError):
        ready(user)


@pytest.mark.parametrize("cause",["stop","expire","disable","erase","undo","remove","adopt","bridge","clear"])
def test_close_blocks_old_handle_without_promoting(user,clock,cause):
    begin(user)
    d=run(user,"tested")
    row=view(user)["drafts"][0]
    if cause=="stop":
        stop(user)
    elif cause=="expire":
        clock(1)
        assert view(user)["first"]["phase"]=="expired"
        assert not view(user)["drafts"][0]["linked"]
    elif cause=="disable":
        send(user,"disable")
        send(user,"enable")
    elif cause=="erase":
        send(user,"erase",value="erase-growth")
        send(user,"enable")
    elif cause=="bridge":
        send(user,"bridge",value="off")
    elif cause=="clear":
        edit(user,"clear",value="erase-drafts")
    else:
        edit(user,cause,row,{"undo":"","remove":"discard","adopt":"adopt"}[cause])
    with pytest.raises(PermissionError):
        step(user,d,"deliver")
    state=send(user,"view")
    assert bool(state["tasks"])==(cause=="adopt")
    assert not any(t["state"]=="done" for t in state["tasks"])
    drafts=state["companion"]["drafts"]
    assert bool(drafts)==(cause not in ("adopt","erase","remove","clear"))
    assert not any(r["linked"] for r in drafts)
    if cause=="expire":
        stop(user)
    begin(user)
    run(user)
    with pytest.raises(PermissionError):
        step(user,d,"deliver")


def test_never_bypasses_independent_assessment(user):
    begin(user)
    d=run(user)
    send(user,"assess",plan=PRE)
    assert view(user)["first"]["phase"]=="paused"
    with pytest.raises(PermissionError):
        step(user,d,"tested")
    stop(user)
    with pytest.raises(PermissionError):
        begin(user)


def test_preserves_existing_tracking_and_mute(user):
    change(user)
    edit(user,"enable")
    edit(user,"mute",value="on")
    edit(user,"disable")
    before=send(user,"view")["fieldwork"]["settings"]
    begin(user)
    assert "suggestion" not in run(user,"deliver")
    with pytest.raises(PermissionError):
        edit(user,"enable")
    assert stop(user)["fieldwork"]["settings"]==before
    assert edit(user,"enable")["companion"]["muted"]


@pytest.mark.parametrize("revoke",["paused","exclude","purge","expire"])
def test_external_only_known_project_same_session_and_never_global(user,tmp_path,revoke,clock):
    path=tmp_path/"project"
    pid=known(user,path)
    r=begin(user,pid)
    assert r["companion"]["first"]["phase"]=="waiting" and not r["hub"]["live"]
    assert not launch(user,tmp_path/"wrong")
    token=grant(user,path)
    assert not launch(user,path,"different-session")
    assert view(user)["first"]["phase"]=="ready"
    with pytest.raises(PermissionError):
        ready(user)
    ticket=dispatch(user,"work_ready",dict(session=token))["ticket"]
    d=dispatch(user,"work_start",dict(ticket=ticket,session=token,kind="fix"))
    with pytest.raises(PermissionError):
        step(user,d,"tested")
    assert view(user)["drafts"][0]["project"].startswith("project")
    args=dict(handle=d["handle"],rev=1,event="deliver",session=token)
    refreshed=grant(user,path)
    with pytest.raises(PermissionError):
        dispatch(user,"work_step",args)
    args.update(session=refreshed)
    assert "suggestion" in dispatch(user,"work_step",args)
    if revoke=="paused":
        action(user,"paused","on")
        action(user,"paused","off")
    elif revoke=="exclude":
        action(user,"exclude",task=pid)
        action(user,"include",task=pid)
    elif revoke=="purge":
        action(user,"purge","delete-sync")
    else:
        clock(1)
    with pytest.raises(PermissionError):
        dispatch(user,"work_step",dict(args,rev=2,event="verify"))
    assert not view(user)["drafts"][0]["linked"]
    assert not send(user,"view")["hub"]["live"]


def test_closed_or_excluded_project_cannot_opt_in(user,tmp_path):
    pid=action(user,"exclude",str(tmp_path))["projects"][0]["project"]
    with pytest.raises(PermissionError):
        begin(user,pid)
    action(user,"include",task=pid)
    action(user,"paused","on")
    with pytest.raises(PermissionError):
        begin(user,pid)
    begin(user)
    action(user,"exclude",str(first_work.ROOT))
    with pytest.raises(PermissionError):
        ready(user)
    with pytest.raises(PermissionError):
        begin(user)
