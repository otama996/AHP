"""Turn-level reliability with disposable stores and registrations only."""
import json

import pytest

import coach
import global_access as hub
import register_global as reg
import runtime_status
from global_bridge import check_input,dispatch,handle,tool_context
from test_coach import ledger
from test_companion import enabled,view
from test_fieldwork import change,clock,user
from test_global_access import action,grant,ready,launch
from turn_check import checkpoint


def status(store):
    return runtime_status.snapshot(store,None,coach.now(),isolated=True)["coach"]["turns"]


@pytest.fixture
def active(enabled,tmp_path):
    action(enabled,"live","on")
    token=grant(enabled,tmp_path)
    def event(name="UserPromptSubmit",turn="private-turn",**extra):
        raw=dict(hook_event_name=name,cwd=str(tmp_path),session_id="one",turn_id=turn,
                 last_assistant_message="DELIVERED",prompt="private body",transcript_path="ignored")
        raw.update(extra)
        return checkpoint(enabled,check_input(json.dumps(raw),name),tmp_path/"ahp",coach.now())
    return enabled,token,event


@pytest.mark.parametrize("event_name,turn,stage",[
    ("Stop","unknown","stopOnly"),("UserPromptSubmit",None,"unidentified"),("Stop","","unidentified")])
def test_diagnosis_never_substitutes_for_a_request(active,tmp_path,event_name,turn,stage):
    store,_,event=active
    def info():
        return runtime_status.snapshot(store,None,coach.now(),isolated=True)["coach"]
    start=dict(hook_event_name="SessionStart",source="resume",cwd=str(tmp_path),session_id="one")
    assert not hub.launch(store,start,tmp_path,coach.now(),checks=True)
    assert info()["pendingHooks"] is None
    assert hub.launch(store,start,tmp_path/"ahp",coach.now(),checks=True)
    assert info()["pendingHooks"]["waiting"]==1
    with store.tx() as db:
        session=db.execute("SELECT session FROM hub_sessions").fetchone()[0]
        hub.turn_check.mark(db,store.scope,session,"work_step",dict(event="tested_and_deliver"))
    assert not event(event_name,turn)
    assert info()["pendingHooks"][stage]==1 and sum(status(store).values())==0
    assert event()
    assert not event("Stop","late") and not event("Stop",None)
    assert sum(info()["pendingHooks"].values())==0 and status(store)["open"]==1
    assert not event("Stop") and status(store)["none"]==1
    assert not view(store)["drafts"]
    action(store,"exclude",str(tmp_path))
    assert info()["pendingHooks"] is None


def test_no_activity_does_not_imply_a_missing_delivery(active,tmp_path):
    store,token,event=active
    assert not status(store)
    assert not event("Stop")
    note=event()
    assert "work_ready" in str(note)
    assert all(s not in str(note) for s in [token,"private body",str(tmp_path),"DELIVERED","private-turn"])
    assert not event()
    assert status(store)["open"]==1
    assert not event("Stop",turn="late")
    assert status(store)["open"]==1
    assert not event("Stop") and not event("Stop")
    assert not event() and status(store)["none"]==1
    assert not view(store)["drafts"]
    with store.tx(readonly=True) as db:
        record=dict(db.execute("SELECT * FROM hub_turn_checks").fetchone())
        assert set(record)=={"scope","session","stage","closed","turn_hash"}
        assert "private" not in str(record) and token not in str(record)


@pytest.mark.parametrize("stage",["ready","started","tested","delivered","other"])
def test_only_successful_calls_advance_the_last_turn(active,stage):
    store,token,event=active
    event()
    ticket=ready(store,token)
    with pytest.raises(ValueError):
        dispatch(store,"work_start",dict(session=token,ticket="bad",kind="review"))
    if stage!="ready":
        d=dispatch(store,"work_start",dict(session=token,ticket=ticket,kind="review"))
        if stage!="started":
            op={"tested":"tested","delivered":"tested_and_deliver","other":"pause"}[stage]
            dispatch(store,"work_step",dict(session=token,handle=d["handle"],rev=1,event=op))
        ready(store,token)
    assert not event("Stop")
    counts=status(store)
    assert counts[stage]==1 and sum(counts.values())==1
    before=view(store)["drafts"]
    note=event(turn="next")
    assert ("上一轮未记录交付" in str(note))==(stage in ("started","tested"))
    assert not event("Stop") and status(store)["open"]==1
    assert not event("Stop",turn="next")
    assert view(store)["drafts"]==before and status(store)["none"]==1


@pytest.mark.parametrize("extra",[{"session_id":"other"},{"agent_id":"child"},{"turn_id":""},
                                  {"stop_hook_active":True},{"permission_mode":"plan"}])
def test_deny_unknown_or_ineligible_turn(active,extra):
    store,_,event=active
    assert not event(**extra) and not status(store)


def test_revocation_expiry_and_other_projects(active,tmp_path,clock):
    store,token,event=active
    assert not event(cwd=str(tmp_path/"ahp")) and not event(cwd=str(tmp_path/"other"))
    event()
    assert status(store)["open"]==1
    launch(store,tmp_path,source="resume")
    assert sum(status(store).values())==0
    with pytest.raises(PermissionError):
        ready(store,token)
    event()
    action(store,"exclude",str(tmp_path))
    assert not event(turn="after") and not status(store)
    with store.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM hub_turn_checks").fetchone()[0]==0
    grant(store,tmp_path/"fresh")
    clock(2)
    assert not event(cwd=str(tmp_path/"fresh")) and not status(store)


def test_checkpoint_input_ignores_bodies_and_wrong_events():
    assert not check_input(b'{"hook_event_name":"Stop"}',"UserPromptSubmit")
    assert not check_input(b" "*2_000_001,"Stop")
    assert check_input(b'{"hook_event_name":"Stop","last_assistant_message":"x","prompt":"y"}',"Stop")=={
        "hook_event_name":"Stop"}


@pytest.fixture
def checked(active,tmp_path):
    import re
    store,_,event=active
    start=dict(hook_event_name="SessionStart",source="resume",cwd=str(tmp_path),session_id="one")
    result=hub.launch(store,start,tmp_path/"ahp",coach.now(),checks=True)
    token=re.search("session=([a-f0-9]{32})",str(result))[1]
    def call(name,turn="private-turn",thread="one",fail=False,**fields):
        msg=dict(jsonrpc="2.0",method="tools/call",id=1,params=dict(name=name,
                 arguments=dict(session=token,**fields),
                 _meta={"threadId":thread,"x-codex-turn-metadata":{"turn_id":turn,"other":"private metadata"}}))
        result=handle(msg,store)["result"]
        assert result["isError"]==fail
        if not fail:
            return json.loads(result["content"][0]["text"])
    def info():
        return runtime_status.snapshot(store,None,coach.now(),isolated=True)["coach"]
    return store,call,event,info


def test_tool_recovery_without_prompt_and_followup(checked):
    store,call,event,info=checked
    def counts():
        return info()["toolActivity"]["recovered"]
    call("work_ready",thread="wrong",fail=True)
    call("work_start",ticket="wrong",kind="fix",fail=True)
    assert not any(counts().values())
    d=call("work_start",ticket=call("work_ready")["ticket"],kind="review")
    call("work_step",handle=d["handle"],rev=1,event="tested_and_deliver")
    assert counts()["open"]==1 and not any(status(store).values())
    assert not event("Stop",turn="late") and counts()["open"]==1
    assert not event("Stop") and not event("Stop") and counts()["delivered"]==1
    assert info()["approved"]==0 and info()["coverage"]["delivered"]==1
    call("work_ready",turn="second")
    assert not event("Stop") and counts()["open"]==1
    assert not event("Stop",turn="second") and counts()["ready"]==1
    with store.tx(readonly=True) as db:
        assert "private" not in str(tuple(db.execute("SELECT * FROM hub_turn_checks").fetchone()))
    action(store,"paused","on")
    assert info()["toolActivity"] is None


def test_late_submit_does_not_restart_or_erase(checked):
    store,call,event,info=checked
    call("work_ready")
    assert not event() and not event("Stop") and status(store)["ready"]==1
    assert not any(info()["toolActivity"]["recovered"].values())
    assert event(turn="second")
    call("work_ready",turn="second")
    assert not event("Stop",turn="second") and status(store)["ready"]==1
    call("work_ready",turn="third")
    assert not event("Stop",turn="third") and not event(turn="third") and status(store)["ready"]==1


def test_stop_first_reconciles_only_same_metadata_and_flags_no_other_session(checked,tmp_path):
    store,call,event,info=checked
    draft=call("work_start",turn=None,ticket=call("work_ready",turn=None)["ticket"],kind="review")
    other=grant(store,tmp_path,"another")
    dispatch(store,"work_start",dict(session=other,ticket=ready(store,other),kind="review"))
    assert not event("Stop") and not event("Stop")
    assert info()["pendingHooks"]["stopOnly"]==1
    assert [d.get("unmatchedStop",False) for d in view(store)["drafts"]]==[False,True]
    current=view(store)
    assert current["reviewQueue"]==[dict(draft=current["drafts"][1]["id"],reason="gap",step=1)]
    call("work_step",handle=draft["handle"],rev=1,event="tested_and_deliver")
    assert info()["toolActivity"]["recovered"]["delivered"]==1
    assert not any(d.get("unmatchedStop") for d in view(store)["drafts"])
    assert "reviewQueue" not in view(store)
    assert info()["approved"]==0


def test_new_end_does_not_inherit_an_old_deferral(checked):
    from test_review_queue import decision
    store,call,event,info=checked
    call("work_start",turn=None,ticket=call("work_ready",turn=None)["ticket"],kind="review")
    event("Stop")
    old=decision(view(store))
    state=store.execute(old)["companion"]
    assert state["reviewControls"][old.task]["until"]
    event("Stop")
    assert view(store)["reviewControls"]==state["reviewControls"]
    event("Stop",turn="second")
    assert not view(store)["reviewControls"][old.task]["until"]
    with pytest.raises(ValueError):
        store.execute(old)
    store.execute(decision(view(store)))
    action(store,"paused","on")
    assert "reviewControls" not in view(store)
    with store.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM review_holds_v1").fetchone()[0]==0


def test_shared_end_is_not_attributed_to_one_of_two_open_drafts(checked):
    store,call,event,info=checked
    for _ in range(2):
        call("work_start",turn=None,ticket=call("work_ready",turn=None)["ticket"],kind="review")
    event("Stop")
    current=view(store)
    assert sum(d.get("unmatchedStop",False) for d in current["drafts"])==2
    assert "reviewQueue" not in current and info()["approved"]==0


def test_stop_first_then_late_submit_does_not_prompt_or_approve(checked):
    store,call,event,info=checked
    assert not event("Stop") and not event()
    assert status(store)["none"]==1 and info()["approved"]==0
    assert not view(store)["drafts"]


def test_no_host_turn_no_inferred_pair(checked):
    store,call,event,info=checked
    assert not tool_context({"params":{"arguments":{"turn_id":"forged"}}})
    assert not tool_context({"params":{"_meta":{"threadId":"one","x-codex-turn-metadata":"bad"}}})
    call("work_ready",turn=None)
    assert not event("Stop")
    assert info()["pendingHooks"]["stopOnly"]==1 and info()["toolActivity"]["unpaired"]["ready"]==1
    assert not any(info()["toolActivity"]["recovered"].values()) and not any(status(store).values())
    assert event(turn="new-turn") and not any(info()["toolActivity"]["unpaired"].values())


def test_coverage_when_submit_absent_and_after_revision(active,tmp_path):
    store,token,_=active
    grant(store,tmp_path,"other")
    def snapshot():
        data=runtime_status.snapshot(store,None,coach.now(),isolated=True)["coach"]
        assert data["turns"] is None and data["sessions"]==2
        return data["coverage"]
    assert snapshot()["withDraft"]==0
    d=dispatch(store,"work_start",dict(session=token,ticket=ready(store,token),kind="review"))
    assert snapshot()["started"]==1
    for event in ("tested_and_deliver","change","tested"):
        d.update(dispatch(store,"work_step",dict(session=token,handle=d["handle"],rev=d["rev"],event=event)))
        if event=="tested_and_deliver":
            assert snapshot()["delivered"]==1
    assert snapshot()==dict(withDraft=1,started=0,tested=1,delivered=0,other=0,invalid=0)
    assert not status(store)
    action(store,"paused","on")
    assert runtime_status.snapshot(store,None,coach.now(),isolated=True)["coach"]["coverage"] is None


def test_activity_independent_of_model_no_transcript_or_approval(checked,tmp_path):
    store,call,event,info=checked
    def observe(name="PostToolUse",turn="private-turn",tool="Bash",**extra):
        raw=dict(hook_event_name=name,cwd=str(tmp_path),session_id="one",turn_id=turn,
                 tool_name=tool,tool_input={"command":"private command"},tool_response="private output")
        raw.update(extra)
        kept=check_input(json.dumps(raw),name)
        assert not {"tool_input","tool_response"} & kept.keys()
        return checkpoint(store,kept,tmp_path/"ahp",coach.now(),activity=True)
    assert not observe() and not observe() and not observe(tool="apply_patch")
    assert not observe("Stop",turn="other")
    assert info()["localActivity"]==dict(command=0,edit=0,both=1,open=1,withStep=0,withoutStep=0)
    assert not observe("Stop") and not observe("Stop") and not observe()
    assert info()["localActivity"]==dict(command=0,edit=0,both=1,open=0,withStep=0,withoutStep=1)
    assert not info()["approved"] and not info()["drafts"] and not view(store)["drafts"]
    with store.tx(readonly=True) as db:
        rows=db.execute("SELECT * FROM hub_tool_activity").fetchall()
        assert len(rows)==1 and "private" not in str(tuple(rows[0]))
        assert set(rows[0].keys())=={"scope","session","turn_hash","kinds","closed"}
    assert not observe(turn="next",tool="apply_patch")
    ticket=call("work_ready",turn="next")["ticket"]
    call("work_start",turn="next",ticket=ticket,kind="review")
    assert not observe("Stop",turn="next")
    assert info()["localActivity"]==dict(command=0,edit=1,both=0,open=0,withStep=1,withoutStep=0)
    action(store,"exclude",str(tmp_path))
    assert info()["localActivity"] is None
    with store.tx(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM hub_tool_activity").fetchone()


def test_activity_requires_opt_in_and_grant(checked,tmp_path,clock):
    store,_,_,info=checked
    event=dict(hook_event_name="PostToolUse",session_id="one",cwd=str(tmp_path),turn_id="one",tool_name="Bash")
    root=tmp_path/"ahp"
    assert not checkpoint(store,event,root,coach.now())
    for patch in [dict(tool_name="mcp__ahp_global__work_ready"),dict(agent_id="child"),dict(permission_mode="plan"),
                  dict(session_id="unknown"),dict(turn_id=None),dict(cwd=str(root)),dict(cwd=str(tmp_path/"other"))]:
        assert not checkpoint(store,dict(event,**patch),root,coach.now(),activity=True)
    assert info()["localActivity"] is None
    assert not checkpoint(store,event,root,coach.now(),activity=True)
    assert info()["localActivity"]["command"]==1
    clock(2)
    assert not checkpoint(store,event,root,coach.now(),activity=True)
    assert info()["localActivity"] is None


def test_activity_install_is_reversible_and_checks_conflicts(tmp_path):
    home=tmp_path/"home"
    home.mkdir()
    config,hooks,skill,manifest=reg.targets(home,tmp_path)
    prior={"hooks":{"PostToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo other"}]}]}}
    hooks.write_bytes(json.dumps(prior).encode())
    reg.apply(home,tmp_path)
    with pytest.raises(ValueError):
        reg.apply(home,tmp_path,activity=True)
    reg.apply(home,tmp_path,checks=True)
    before={p:p.read_bytes() for p in (config,hooks,skill,manifest)}
    for _ in range(2):
        reg.apply(home,tmp_path,activity=True)
    assert runtime_status.installation(reg.ROOT,home,True)["activity"]=="ok"
    entries=json.loads(hooks.read_bytes())["hooks"]["PostToolUse"]
    assert len(entries)==2 and entries[1]["matcher"]=="^(Bash|apply_patch)$"
    contents=hooks.read_bytes()
    hooks.write_bytes(contents.replace(b" PostToolUse",b" modified"))
    assert runtime_status.installation(reg.ROOT,home,True)["activity"]=="changed"
    with pytest.raises(ValueError):
        reg.apply(home,tmp_path,activity=False)
    hooks.write_bytes(contents)
    reg.apply(home,tmp_path,activity=False)
    assert all(p.read_bytes()==old for p,old in before.items())
    reg.apply(home,tmp_path,activity=True)
    reg.apply(home,tmp_path,checks=False)
    assert json.loads(hooks.read_bytes())["hooks"]["PostToolUse"]==prior["hooks"]["PostToolUse"]
    reg.apply(home,tmp_path,checks=True)
    reg.apply(home,tmp_path,activity=True)
    reg.apply(home,tmp_path,remove=True)
    assert json.loads(hooks.read_bytes())==prior


def test_optional_checks_preserve_other_hooks_and_uninstall(tmp_path):
    home=tmp_path/"home"
    home.mkdir()
    config,hooks,skill,manifest=reg.targets(home,tmp_path)
    prior={"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo other"}]}]}}
    hooks.write_bytes(json.dumps(prior).encode())
    reg.apply(home,tmp_path)
    snapshot={p:p.read_bytes() for p in (config,hooks,skill,manifest)}
    for _ in range(2):
        reg.apply(home,tmp_path,checks=True)
    assert all(p.read_bytes()==snapshot[p] for p in (config,skill))
    assert runtime_status.installation(reg.ROOT,home,True)["checks"]=="ok"
    contents=hooks.read_bytes()
    hooks.write_bytes(contents.replace(b" hook",b" altered"))
    with pytest.raises(ValueError):
        reg.apply(home,tmp_path,checks=False)
    hooks.write_bytes(contents)
    corrupted=contents.replace(b" Stop",b" modified")
    hooks.write_bytes(corrupted)
    assert runtime_status.installation(reg.ROOT,home,True)["checks"]=="changed"
    with pytest.raises(ValueError):
        reg.apply(home,tmp_path,remove=True)
    assert hooks.read_bytes()==corrupted
    hooks.write_bytes(contents)
    reg.apply(home,tmp_path,checks=False)
    assert all(p.read_bytes()==snapshot[p] for p in snapshot)
    reg.apply(home,tmp_path,checks=True)
    reg.apply(home,tmp_path,remove=True)
    assert json.loads(hooks.read_bytes())==prior
