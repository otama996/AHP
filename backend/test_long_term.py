"""Isolated clocks and generated tasks only. No personal history."""
import json
import sqlite3
from uuid import uuid4

import pytest

import coach
import codex_sync
import long_term
from test_coach import ledger, send
from test_companion import enabled, run, edit, view
from test_fieldwork import user, clock, PRE
from test_transfer import complete, create
from test_global_access import action, grant, ready, dispatch
from test_focus import change as timer, start as begin
from test_growth import START


def memory(store):
    return send(store, "view")["memory"]


def change(store, op="enable", topic="", value="", tag=None):
    c = coach.Command(action="memory_"+op, nonce=uuid4().hex, task=topic, value=value,
                      plan=memory(store)["tag"] if tag is None else tag)
    return store.execute(c)["memory"]


def get(store, key="redo"):
    return next(c for c in memory(store)["cards"] if c["key"] == key)


def test_opt_in_scoped_reset_and_no_mcp_access(user):
    other = coach.Ledger(user.path, "another")
    send(other,"enable")
    with user.tx() as db:
        assert not long_term.exists(db,"memory_policy")
        with pytest.raises(PermissionError):
            user.apply(db,coach.Command(action="memory_enable",nonce="x"),"codex",())
    assert not memory(user)["enabled"]
    old = change(user)["tag"]
    complete(user, create(user))
    assert "private" not in json.dumps(memory(user))
    assert not change(other)["cards"][0]["refs"]
    change(user,"disable")
    with pytest.raises(ValueError):
        change(user,tag=old)
    assert change(user)["cards"][0]["refs"]
    send(user,"disable")
    assert not send(user,"enable")["memory"]["enabled"]
    send(user,"erase",value="erase-growth")
    with user.tx(readonly=True) as db:
        assert not long_term.policy(db,user.scope)["tag"]
        assert long_term.policy(db,other.scope)["enabled"]


def test_stale_correction_undo_forget_and_clear(user,clock):
    task = complete(user,create(user),redo=True)
    before = send(user,"view")["growth"]
    original = change(user)
    ref = get(user)["refs"][0]["ref"]
    with pytest.raises(ValueError):
        change(user,"ignore","compare",ref)
    change(user,"ignore","redo",ref)
    assert get(user)["windows"][-1]["total"] == 0
    with pytest.raises(ValueError):
        change(user,"restore","redo",ref,original["tag"])
    change(user,"restore","redo",ref)
    assert get(user)["windows"][-1]["hits"] == 1
    change(user,"forget","redo","forget-topic")
    assert not get(user)["refs"]
    assert send(user,"view")["growth"] == before
    clock(1)
    complete(user,create(user))
    assert len(get(user)["refs"]) == 1
    assert not change(user,"clear",value="erase-memory")["enabled"]
    change(user)
    assert not get(user)["refs"]
    assert send(user,"view")["tasks"][1]==task


def test_thresholds_calendar_aging_future_and_assessment_lock(user,clock):
    change(user)
    for i in range(5):
        clock(i)
        complete(user,create(user),redo=i==0)
    for i in range(5):
        clock(28+i)
        complete(user,create(user),redo=i<3)
    result = get(user)
    assert result["tip"] and result["delta"]==40
    assert result["windows"][-1]["total"]==5
    send(user,"assess",plan=PRE)
    assert get(user)["tip"] is None
    clock(0)
    assert len(get(user)["refs"])==1
    clock(167)
    assert len(get(user)["refs"])==10
    clock(168)
    assert len(get(user)["refs"])==9
    clock(200)
    assert not get(user)["refs"]


def test_one_day_burst_never_suggests(user):
    change(user)
    for _ in range(6):
        complete(user,create(user),redo=True)
    assert not get(user)["tip"]
    assert get(user)["windows"][-1]["days"]==1


def test_only_approved_attributed_timeline_counts(enabled):
    run(enabled,"compare","deliver","verify")
    edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    change(enabled)
    assert not get(enabled)["refs"]
    run(enabled,"compare","tested","deliver","change","deliver")
    assert not get(enabled,"compare")["refs"]
    edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    assert get(enabled,"compare")["windows"][-1]["hits"]==1
    assert get(enabled,"verify")["windows"][-1]["hits"]==0
    assert get(enabled)["windows"][-1]["hits"]==1
    run(enabled,"deliver","verify")
    edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    assert get(enabled,"verify")["windows"][-1]["hits"]==1
    with enabled.tx() as db:
        db.execute("DELETE FROM outcomes WHERE result='finish'")
    assert not get(enabled)["refs"]


def test_global_provenance_pause_exclusion_and_deletion(enabled,tmp_path):
    change(enabled)
    action(enabled,"live","on")
    for p in ("secretA","secretB"):
        token = grant(enabled,tmp_path/p,p)
        draft = dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind="fix"))
        dispatch(enabled,"work_step",dict(session=token,handle=draft["handle"],rev=1,event="deliver"))
        edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    assert len(get(enabled)["groups"])==2
    assert "secret" not in str(memory(enabled))
    action(enabled,"paused","on")
    assert not get(enabled)["refs"]
    action(enabled,"paused","off")
    action(enabled,"exclude",str(tmp_path/"secretB"))
    assert len(get(enabled)["groups"])==1
    change(enabled,"clear",value="erase-memory")
    with enabled.tx(readonly=True) as db:
        assert not db.execute("SELECT * FROM memory_links").fetchall()
    assert len(send(enabled,"view")["tasks"])==2


def test_focus_requires_own_grant_and_positive_time(user,clock):
    change(user)
    timer(user,"enable")
    task = create(user)
    begin(user,task)
    clock(0,50)
    send(user,"interrupt",task)
    timer(user,"stop")
    assert get(user,"interrupt")["windows"][-1]["hits"]==1
    timer(user,"disable")
    assert "interrupt" not in [c["key"] for c in memory(user)["cards"]]
    timer(user,"clear",value="erase-focus")
    timer(user,"enable")
    assert not get(user,"interrupt")["refs"]


def test_activity_metadata_only_exclusion_time_and_purge(user):
    change(user)
    action(user,"sync","off")
    now=int(START.timestamp()*1000)
    with user.tx() as db:
        for stmt in codex_sync.TABLES:
            db.execute(stmt)
        for p,offsets in (("a",[-4000,-1900,-20,2]),("b",[-100,-60,5])):
            db.execute("INSERT INTO hub_projects VALUES(?,?,?,0)",(user.scope,p,"private"))
            db.execute("INSERT INTO hub_threads VALUES(?,?,?,'v',0,0,0)",(user.scope,p,p))
            for i in offsets:
                db.execute("INSERT INTO hub_messages VALUES(?,?,?,1,?,'private','d')",(user.scope,p,i,now+i*1000))
    assert "switch" not in [c["key"] for c in memory(user)["cards"]]
    change(user,"activity",value="on")
    with user.tx(readonly=True) as db:
        def deny_body(op,table,col,*_):
            if op == sqlite3.SQLITE_READ and table=="hub_messages" and col=="body":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(deny_body)
        data = long_term.view(db,user.scope,[],None,coach.now())
    assert "private" not in str(data)
    assert get(user,"switch")["refs"][0]["detail"]=="3 对相邻发言 · 跨项目 2 次"
    action(user,"exclude",task="a")
    assert not get(user,"switch")["refs"][0]["hit"]
    action(user,"paused","on")
    assert "switch" not in [c["key"] for c in memory(user)["cards"]]
    action(user,"purge","delete-sync")
    assert not memory(user)["activity"]


def test_equal_times_and_long_gaps_do_not_imply_switches(user):
    action(user,"sync","off")
    now=int(START.timestamp()*1000)
    with user.tx() as db:
        for stmt in codex_sync.TABLES:
            db.execute(stmt)
        for p in ("x","y"):
            db.execute("INSERT INTO hub_projects VALUES(?,?,?,0)",(user.scope,p,p))
            db.execute("INSERT INTO hub_threads VALUES(?,?,?,'v',0,0,0)",(user.scope,p,p))
            db.execute("INSERT INTO hub_messages VALUES(?,?,1,1,?,'x','x')",(user.scope,p,now-1000))
        db.execute("INSERT INTO hub_messages VALUES(?,'x',2,1,?,'x','x')",(user.scope,now))
        db.execute("INSERT INTO hub_messages VALUES(?,'y',3,1,?,'x','x')",(user.scope,now-2000000))
    change(user)
    change(user,"activity",value="on")
    assert not get(user,"switch")["refs"]
def test_tip_tracks_repeated_revisions_then_retracts_after_correction(enabled,clock):
    change(enabled)
    for i in range(5):
        clock(i)
        run(enabled,"deliver","change","deliver")
        edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
    assert "5项「排查修复」中有5项返工" in get(enabled)["tip"]
    ref = get(enabled)["refs"][0]["ref"]
    change(enabled,"ignore","redo",ref)
    assert not get(enabled)["tip"]
    change(enabled,"restore","redo",ref)
    assert "每次只改一个变量" in get(enabled)["tip"]
