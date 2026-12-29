"""Weekly report boundaries, data minimization and evidence. Synthetic scopes only."""
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import json
import sqlite3

import pytest

import coach
from coach import Ledger,LESSON
from coach_bridge import invoke
from test_coach import ledger,send,command
from test_growth import clock,solve,PRE,R1
from test_routine import action as routine
from test_transfer import create,complete,practice,report
from test_impact import action as impact
from test_focus import change,start,act
from routine import local_day


def read(db,week=""):
    return send(db,"weekly",plan=week)


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    routine(ledger,"enable")
    return ledger


def test_never_creates_store_or_leaks_to_bridge(ledger,clock):
    with pytest.raises(PermissionError):
        read(ledger)
    assert not ledger.path.exists()
    send(ledger,"enable")
    p=read(ledger)
    assert p["basis"]=="calendar" and date.fromisoformat(p["start"]).weekday()==0
    assert p["focus"] is p["work"] is p["goal"] is None
    assert p["refs"]==p["actions"]==[] and not p["closed"]
    assert sum(d["future"] for d in p["chart"])==6-local_day(coach.now()).weekday()
    send(ledger,"bridge",value="answer")
    assert "weekly" not in str(invoke(ledger,"coach_status",{}))
    with pytest.raises(PermissionError),ledger.tx() as db:
        ledger.apply(db,command("weekly"),"codex",())
    send(ledger,"disable")
    with pytest.raises(PermissionError):
        read(ledger)


@pytest.mark.parametrize("bad",["2026-01-02","9999-01-01","2025-12-25","20260101","private"])
def test_refuse_unaligned_future_or_injected_dates(user,bad):
    with pytest.raises(ValueError):
        read(user,bad)
    with pytest.raises(ValueError):
        send(user,"weekly",value="unexpected")


def test_closed_week_goal_answers_and_proof_without_text(user,clock):
    solve(user,PRE,"20121")
    solve(user,LESSON,"10210")
    clock(1)
    solve(user,R1,"02101")
    src=practice(user)
    assert read(user)["days"]==2
    clock(7)
    p=read(user)
    assert p["closed"] and p["days"]==2 and p["goal"]==3 and p["previous"] is None
    assert [d["activity"] for d in p["chart"]]==[2,2,0,0,0,0,0]
    training=p["training"]
    assert [i["score"] for i in training["tests"]]==[80,100]
    assert training["fresh"]==3 and training["independent"]==2 and training["hinted"]==1
    assert training["lessons"]==training["rounds"]==1
    assert all(a["refs"] and all(0<id<=len(p["refs"]) for id in a["refs"]) for a in p["actions"])
    assert any(r["rev"]==3 and r["task"]==src["id"][:8] for r in p["refs"])
    assert src["drill"]["answers"][0]["prompt"] not in str(p)
    assert src["id"] not in str(p)
    assert read(user,p["following"])==read(user,"current")
    assert read(user,"current")["days"]==0
    assert read(user,p["start"])==p


def test_read_only_scoped_replay_without_personal_text(user,clock):
    impact(user,"enable")
    change(user,"enable")
    t=create(user)
    start(user,t)
    clock(0,60)
    t=complete(user,t,True)
    report(user,t)
    before=sha256(user.path.read_bytes()).digest()
    p=read(user)
    assert "private" not in str(p) and "local step" not in str(p)
    assert p["work"]["total"]==1 and p["focus"]["seconds"]==60
    assert read(Ledger(user.path,user.scope))==p
    assert sha256(user.path.read_bytes()).digest()==before
    other=Ledger(user.path,"B")
    send(other,"enable")
    assert not read(other)["refs"]
    impact(user,"disable")
    change(user,"disable")
    p=read(user)
    assert p["focus"] is None and p["work"] is None
    assert p["field"]["completed"]==1 and len(p["refs"])==1
    assert p["refs"][0]["detail"]=="返工 1 次"


def test_report_connection_never_initializes_or_writes(ledger,clock):
    ledger.path.parent.mkdir(parents=True,exist_ok=True)
    ledger.path.touch()
    with pytest.raises(ValueError):
        read(ledger)
    assert ledger.path.stat().st_size==0
    send(ledger,"enable")
    with ledger.tx(readonly=True) as db:
        with pytest.raises(sqlite3.OperationalError,match="readonly"):
            db.execute("CREATE TABLE unexpected (n INTEGER)")
    with ledger.tx():
        assert read(ledger)["refs"]==[]


def test_repeated_interruptions_and_rate_threshold(user,clock):
    change(user,"enable")
    t=create(user)
    start(user,t)
    for i in range(2):
        clock(0,10+40*i)
        t=act(user,t,"interrupt")
        clock(0,30+40*i)
        t=act(user,t,"resume")
    assert read(user)["focus"]["blocks"]==0
    clock(0,640)
    p=read(user)
    assert p["focus"]==dict(seconds=600,blocks=1,interruptions=2,returns=2,median=20,rate=None)
    assert p["actions"][0]["page"]=="focus"
    for i in range(5):
        start(user,t)
        clock(0,640+600*(i+1))
    p=read(user)
    assert p["focus"]["rate"]==2 and p["focus"]["seconds"]==3600
    assert len(p["actions"][0]["refs"])==6


def test_midnight_uses_completion_not_start(user,monkeypatch):
    change(user,"enable")
    t=create(user)
    boundary=datetime.fromisoformat(read(user)["start"])+timedelta(days=7)
    monkeypatch.setattr(coach,"now",lambda:(boundary-timedelta(minutes=5)).astimezone(timezone.utc).isoformat())
    start(user,t)
    monkeypatch.setattr(coach,"now",lambda:(boundary+timedelta(minutes=5)).astimezone(timezone.utc).isoformat())
    assert read(user)["focus"]["blocks"]==0
    assert read(user,"current")["chart"][0]["seconds"]==600


def test_compare_complete_matched_weeks_only_and_retract(user,clock):
    impact(user,"enable")
    for i in range(3):
        report(user,complete(user,create(user)),minutes=45+i,turns=5)
    report(user,complete(user,create(user)),minutes=999,kind="work")
    report(user,complete(user,create(user)),minutes=999,approach="assisted")
    clock(7)
    for i in range(3):
        t=complete(user,create(user),redo=i==2)
        report(user,t,minutes=30+i,turns=2)
    first=read(user,"current")["work"]["groups"][0]
    assert first["before"] is None and first["delta"]=={}
    clock(14)
    p=read(user)
    g=p["work"]["groups"][0]
    assert len(p["work"]["groups"])==1
    assert g["delta"]==dict(minutes=-15,turns=-3,once=-33.3,checked=0)
    assert g["before"]["minutes"]["n"]==3 and "ids" not in g["after"]
    assert "首次验收通过率下降" in g["status"]
    assert "首次验收通过率下降 33.3 个百分点" in p["actions"][0]["reason"]
    assert sum(r["kind"]=="prior" for r in p["refs"])==3
    assert "999 分钟" not in str(p)
    assert len(p["actions"][0]["refs"])==6
    impact(user,"remove",t["id"])
    p=read(user)
    assert p["work"]["groups"][0]["delta"]=={}
    assert p["work"]["reported"]==2 and p["work"]["total"]==3
    assert "先核对验收质量" not in str(p)


def test_late_followup_updates_original_week(user,clock):
    impact(user,"enable")
    src=practice(user)
    t=complete(user,create(user,src))
    report(user,t,applied="alone")
    clock(7)
    assert read(user)["work"]["pending"]==1
    report(user,t,applied="alone",reuse="alone")
    p=read(user)
    assert p["work"]["followed"]==p["work"]["alone"]==1 and p["work"]["pending"]==0
    assert any(r["kind"]=="transfer" and "独立复用" in r["detail"] for r in p["refs"])
    impact(user,"remove",t["id"])
    assert read(user)["work"]["used"]==0


def test_lock_and_bad_training_evidence(user,clock):
    solve(user,PRE,"20121")
    solve(user,LESSON,"10210")
    src=practice(user)
    clock(2)
    send(user,"assess",plan=R1)
    p=read(user)
    assert p["locked"] and not p["actions"]
    assert not any("使用提示" in r["detail"] for r in p["refs"])
    with sqlite3.connect(user.path) as db:
        data=json.loads(src["events"][0]["payload"])
        data["bank"]="old"
        db.execute("UPDATE events SET payload=? WHERE task=? AND rev=1",(json.dumps(data),src["id"]))
    p=read(user)
    assert p["training"]["unavailable"] and p["training"]["rounds"]==0
    assert p["locked"] and not p["actions"]
    assert all("未独立通过" not in r["detail"] for r in p["refs"])
