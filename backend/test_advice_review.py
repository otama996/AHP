"""M18 uses isolated ledgers, known event order and local fixture dates."""
import json
import pytest

import coach
from test_coach import ledger, send
from test_fieldwork import user, clock, PRE
from test_companion import enabled, start, step, view, edit, run
from test_contextual import panel, history, control, REDO
from test_global_access import grant, ready, dispatch, action
from test_long_term import change as memory, get


def prepare(db,clock,events=REDO,path=None):
    history(db,clock,events,path=path)
    control(db,"measure","start-local")
    clock(14)


def report(db,receipt=None,tag=None):
    c=panel(db)
    return db.execute(coach.Command(action="scene_report",task=receipt or c["history"][0]["id"],
                                    plan=tag or c["tag"]))


def approve(db):
    return edit(db,"confirm",view(db)["drafts"][0],"confirm")["tasks"][0]


def test_only_tracks_new_offers_explicitly_and_exposure_is_optional(enabled,clock):
    db=enabled
    history(db,clock,REDO)
    start(db)
    old=panel(db)["history"][0]
    assert "exposure" not in old
    control(db,"measure","start-local")
    with pytest.raises(PermissionError):
        report(db,old["id"])
    clock(14)
    start(db)
    c=panel(db)
    r=c["history"][0]
    assert r["exposure"]=="unknown"
    assert report(db)["target"]=={"status":"draft"}
    for value in ("seen","tried","missed","unknown"):
        assert control(db,"exposure",value,r["id"])["history"][0]["exposure"]==value
    with pytest.raises(PermissionError):
        report(db,r["id"],c["tag"])
    control(db,"untrack","delete-case",r["id"])
    with pytest.raises(PermissionError):
        report(db,r["id"])
    assert "exposure" not in panel(db)["history"][0]
    assert len(view(db)["drafts"])==2


def test_exact_event_position_excludes_trigger_even_at_equal_timestamps(enabled,clock):
    db=enabled
    prepare(db,clock,lambda i: REDO if i<2 else ("deliver",))
    run(db,"deliver","verify","change","tested","deliver")
    task=approve(db)
    target=report(db)["target"]
    assert target["task"]==task["id"] and target["status"]=="done"
    assert target["redo"] is False and target["verify"] is False
    assert get(db)["windows"][-1]["hits"]==3


def test_manual_takeover_and_no_actor_confusion(enabled,clock):
    prepare(enabled,clock)
    run(enabled,"tested","deliver")
    t=edit(enabled,"adopt",view(enabled)["drafts"][0],"adopt")["tasks"][0]
    assert report(enabled)["target"]["status"]=="review"
    for op in ("revise","submit","finish"):
        t=send(enabled,op,t,value="private evidence" if op!="submit" else "")["tasks"][0]
    result=report(enabled)
    assert result["target"]["redo"] and not result["target"]["verify"]
    assert "private" not in json.dumps(result)
    assert result["after"]["refs"]==[]


def test_equal_duration_windows_and_separate_rates(enabled,clock):
    db=enabled
    prepare(db,clock)
    run(db,"deliver","verify")
    target=approve(db)
    r=panel(db)["history"][0]["id"]
    edit(db,"mute",value="on")
    for i in range(5):
        clock(15+i)
        run(db,"deliver","verify")
        approve(db)
    clock(20)
    run(db)
    t=edit(db,"adopt",view(db)["drafts"][0],"adopt")["tasks"][0]
    send(db,"cancel",t)
    clock(21)
    run(db,"deliver")
    approve(db)
    clock(21,1)
    run(db,*REDO)
    approve(db)
    early=report(db,r)
    assert not early["closed"] and early["after"]["waiting"]==7
    assert not early["after"]["completed"]["total"] and set(early["delta"].values())=={None}
    clock(27)
    assert report(db,r)["after"]["waiting"]==1
    clock(28)
    result=report(db,r)
    assert result["closed"] and not result["invalid"]
    assert result["target"]["task"]==target["id"] and result["target"]["verify"]
    assert not result["after"]["drafts"] and not result["before"]["drafts"]
    assert result["before"]["redo"]==dict(total=5,hits=5,days=5)
    assert result["after"]["completed"]==dict(total=7,hits=6,days=7)
    assert result["after"]["verify"]==dict(total=6,hits=5,days=6)
    assert result["delta"]==dict(redo=-100,verify=83.3,completed=-14.3)
    assert target["id"] not in [s["task"] for s in result["after"]["refs"]]
    assert not result["others"]


def test_late_completion_sparse_samples_and_retention(enabled,clock):
    db=enabled
    prepare(db,clock)
    start(db)
    edit(db,"mute",value="on")
    clock(15)
    run(db,"deliver")
    clock(22,1)
    approve(db)
    clock(28)
    item=report(db)
    assert item["after"]["refs"][0]["status"]=="late"
    assert item["after"]["completed"]["hits"]==0 and item["after"]["verify"]["total"]==0
    assert set(item["delta"].values())=={None}
    key=panel(db)["history"][0]["id"]
    clock(42)
    with pytest.raises(PermissionError):
        report(db,key)


def test_other_advice_excluded_kinds_and_recalculation(enabled,clock):
    db=enabled
    prepare(db,clock)
    run(db,"deliver","verify")
    t=approve(db)
    r=panel(db)["history"][0]["id"]
    clock(15)
    d=start(db,"write")
    step(db,d,"deliver")
    approve(db)
    run(db,"deliver","verify")
    t2=approve(db)
    clock(28)
    result=report(db,r)
    assert result["others"]==1
    assert result["after"]["completed"]["total"]==1
    assert result["after"]["verify"]["hits"]==1
    for task in (t,t2):
        ref=next(ref for ref in get(db,"verify")["refs"] if ref["task"]==task["id"])
        memory(db,"ignore","verify",ref["ref"])
    result=report(db,r)
    assert result["after"]["verify"]["total"]==0 and "verify" not in result["target"]
    assert result["after"]["redo"]["total"]==1
    memory(db,"forget","redo","forget-topic")
    with pytest.raises(PermissionError):
        report(db,r)


def test_global_project_isolation_and_exclusion(enabled,clock,tmp_path):
    db=enabled
    root=tmp_path/"p1"
    prepare(db,clock,path=root)
    t=grant(db,root)
    dispatch(db,"work_start",dict(session=t,ticket=ready(db,t),kind="fix"))
    receipt=panel(db)["history"][0]["id"]
    for i in range(2):
        clock(15+i)
        key=grant(db,tmp_path/"other")
        d=dispatch(db,"work_start",dict(session=key,ticket=ready(db,key),kind="fix"))
        dispatch(db,"work_step",dict(session=key,handle=d["handle"],rev=1,event="deliver"))
        approve(db)
        run(db,*REDO)
        approve(db)
    assert report(db,receipt)["after"]["refs"]==[]
    action(db,"paused","on")
    with pytest.raises(PermissionError):
        report(db,receipt)
    action(db,"paused","off")
    assert len(report(db,receipt)["before"]["refs"])==5
    action(db,"exclude",str(root))
    with db.tx(readonly=True) as sql:
        assert not sql.execute("SELECT 1 FROM scene_cases").fetchone()


@pytest.mark.parametrize("clear",["tracking","scene","memory","companion","coach","erase"])
def test_clearance_and_no_mcp_authority(enabled,clock,clear):
    db=enabled
    prepare(db,clock)
    start(db)
    r=panel(db)["history"][0]["id"]
    with pytest.raises(PermissionError):
        dispatch(db,"scene_report",dict(task=r))
    if clear=="tracking":
        assert control(db,"measure","stop-delete")["enabled"]
        assert len(panel(db)["history"])==1
    elif clear=="scene":
        control(db,"clear","stop-and-delete")
    elif clear=="memory":
        memory(db,"clear",value="erase-memory")
    elif clear=="companion":
        edit(db,"disable")
    elif clear=="erase":
        send(db,"erase",value="erase-growth")
    else:
        send(db,"disable")
    with db.tx(readonly=True) as sql:
        for table in ("scene_cases","scene_follow"):
            assert not sql.execute(f"SELECT * FROM {table}").fetchall()


def test_readonly_lock_scope_and_incomplete_receipts(enabled,clock):
    db=enabled
    prepare(db,clock)
    run(db,"deliver")
    task=approve(db)
    c=panel(db)
    cmd=coach.Command(action="scene_report",plan=c["tag"],task=c["history"][0]["id"])
    before=db.path.read_bytes()
    assert db.execute(cmd)["target"]["status"]=="done"
    assert db.path.read_bytes()==before
    other=coach.Ledger(db.path,"other")
    send(other,"enable")
    with pytest.raises(PermissionError):
        other.execute(cmd)
    with db.tx() as sql:
        sql.execute("DELETE FROM outcomes WHERE task=? AND result='finish'",(task["id"],))
    assert db.execute(cmd)["target"]["status"]=="unavailable"
    assert db.execute(cmd)["invalid"]==1
    send(db,"assess",plan=PRE)
    with pytest.raises(PermissionError):
        db.execute(cmd)


def test_unapproved_and_other_kinds_are_not_denominators(enabled,clock):
    db=enabled
    prepare(db,clock)
    start(db)
    key=panel(db)["history"][0]["id"]
    clock(15)
    start(db)
    start(db,"write")
    clock(28)
    result=report(db,key)
    assert result["after"]["drafts"]==1 and not result["after"]["refs"]
    assert result["target"]["status"]=="draft"
    assert result["after"]["completed"]["total"]==0


def test_rejected_draft_unlinks_and_does_not_resurrect(enabled,clock):
    db=enabled
    prepare(db,clock)
    start(db)
    key=panel(db)["history"][0]["id"]
    control(db,"exposure","tried",key)
    edit(db,"remove",view(db)["drafts"][0],"discard")
    with pytest.raises(PermissionError):
        report(db,key)
    with db.tx(readonly=True) as sql:
        assert not sql.execute("SELECT 1 FROM scene_cases").fetchone()

def test_report_http_requires_fresh_signature_and_omits_private_text(enabled,clock,tmp_path):
    from fastapi.testclient import TestClient
    from main import create_app
    from report_view import ViewProof
    from test_coach import proof_headers
    db=enabled
    prepare(db,clock)
    run(db,"deliver")
    edit(db,"confirm",view(db)["drafts"][0],"confirm",title="private user task")
    cfg=panel(db)
    raw=coach.Command(action="scene_report",task=cfg["history"][0]["id"],plan=cfg["tag"]).model_dump_json().encode()
    secret=b"f"*32
    path=tmp_path/"proof"
    path.write_bytes(secret)
    app=create_app("sqlite://",coach_store=db)
    app.state.view_proof=ViewProof(path)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        url="/api/v1/local/coach"
        assert client.post(url,content=raw).status_code==403
        headers=proof_headers(secret,raw)
        result=client.post(url,headers=headers,content=raw)
        assert result.status_code==200 and "private" not in result.text
        assert "portraitSummary" not in result.json() and "tasks" not in result.json()
        assert client.post(url,headers=headers,content=raw).status_code==403
        control(db,"measure","stop-delete")
        assert client.post(url,headers=proof_headers(secret,raw),content=raw).status_code==403


def test_accepted_at_exact_cutoff_and_corrected_evidence(enabled,clock):
    db=enabled
    prepare(db,clock)
    start(db)
    edit(db,"mute",value="on")
    clock(15)
    run(db,"deliver","verify")
    clock(22)
    task=approve(db)
    clock(28)
    result=report(db)
    assert result["after"]["completed"]["hits"]==1
    ref=next(ref for ref in get(db,"verify")["refs"] if ref["task"]==task["id"])
    memory(db,"ignore","verify",ref["ref"])
    assert report(db)["after"]["verify"]["total"]==0
    memory(db,"restore","verify",ref["ref"])
    assert report(db)["after"]["verify"]["hits"]==1
