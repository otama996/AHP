"""Exercise M13 with temporary ledgers and a controlled UTC clock."""
from uuid import uuid4

import pytest

import experiments
from coach import Command,Ledger
from coach_bridge import invoke
from test_coach import ledger,send
from test_drills import begin,pick
from test_focus import change,start,act
from test_growth import clock,PRE
from test_impact import action
from test_routine import action as schedule
from test_transfer import create,complete,practice,report


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    return ledger


def command(user,op,**kw):
    data=send(user,"view").get("trials",{})
    return Command(nonce=uuid4().hex,action="trial_"+op,rev=data.get("rev",0),task=data.get("tag",""),**kw)


def offer(user,key,source=False):
    p=send(user,"weekly")
    spec=next(s for s in p["proposals"] if s["method"]==key and bool(s["section"])==source)
    return command(user,"start",plan=p["start"],value=spec["token"])


def enroll(user,key,source=False):
    return user.execute(offer(user,key,source))["trials"]["entries"][0]


def latest(user):
    return send(user,"view")["trials"]["entries"][0]


def mark(user,day,value="yes"):
    return user.execute(command(user,"mark",plan=str(day),value=value))["trials"]["entries"][0]


def test_opt_in_only_and_isolation(user,clock):
    assert "trials" not in send(user,"view")
    c=offer(user,"logic")
    with user.tx() as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='experiments_v1'").fetchone()
        with pytest.raises(PermissionError):
            user.apply(db,c,"codex",())
    first=user.execute(c)["trials"]
    assert user.execute(c)["trials"]==first
    assert first["rev"]==1 and first["entries"][0]["active"]
    other=Ledger(user.path,"different-scope")
    assert "trials" not in send(other,"enable")
    with pytest.raises(PermissionError):
        invoke(user,"coach_status",{})
    send(user,"bridge",value="read")
    assert "trials" not in str(invoke(user,"coach_status",{}))
    with pytest.raises(ValueError):
        user.execute(c.model_copy(update={"plan":"2035-01-01"}))
    with pytest.raises(ValueError):
        enroll(user,"ai")
    send(user,"disable")
    with pytest.raises(PermissionError):
        user.execute(c)
    send(user,"enable")
    assert latest(user)["cancelled"]
    enroll(other,"check")
    send(user,"erase",value="erase-growth")
    assert "trials" not in send(user,"enable") and latest(other)["active"]


def test_stale_weekly_advice_and_tampered_input(user,clock):
    action(user,"enable")
    t=complete(user,create(user),True)
    report(user,t)
    c=offer(user,"work:build:first")
    action(user,"remove",t["id"])
    with pytest.raises(ValueError):
        user.execute(c)
    for bad in (dict(value="focus"),dict(title="private"),dict(plan="current"),dict(nonce="")):
        with pytest.raises(ValueError):
            user.execute(offer(user,"ai").model_copy(update=bad))
    assert "trials" not in send(user,"view")


def test_day_corrections_stale_clients_clock_and_clear(user,clock):
    enroll(user,"logic")
    old=command(user,"mark",plan="0",value="no")
    assert mark(user,0)["used"]==1
    with pytest.raises(ValueError):
        user.execute(old)
    assert mark(user,0,"no")["used"]==0
    assert mark(user,0,"skip")["slots"][0]=="skip"
    clock(1)
    with pytest.raises(ValueError):
        mark(user,0)
    for bad in ("private","YES",""):
        with pytest.raises(ValueError):
            mark(user,1,bad)
    mark(user,1)
    clock(0)
    assert "notice" in latest(user)
    with pytest.raises(ValueError):
        mark(user,0)
    clock(6,86399)
    assert mark(user,6)["used"]==2
    clock(7)
    assert not latest(user)["active"]
    with pytest.raises(ValueError):
        mark(user,6)
    enroll(user,"check")
    assert len(send(user,"view")["trials"]["entries"])==2
    user.execute(command(user,"stop"))
    assert latest(user)["cancelled"] and "result" not in latest(user)
    with pytest.raises(ValueError):
        user.execute(command(user,"clear"))
    user.execute(command(user,"clear",value="erase-trials"))
    assert "trials" not in send(user,"view")


@pytest.mark.parametrize("track",["logic","ai","check"])
def test_new_items_only_and_no_independent_score_change(user,clock,track):
    practice(user,track)
    original=send(user,"view")["growth"]
    clock(7)
    item=enroll(user,track,True)
    assert item["spec"]["week"] and item["result"]["before"]["count"]=="2 / 3"
    for i in range(3):
        clock(7+i)
        mark(user,i)
    t=begin(user,track)
    for _ in range(3):
        t=pick(user,t)
    sample=latest(user)["result"]
    assert sample["after"]["value"]==100 and sample["delta"] is None
    assert len(sample["after"]["refs"])==sum(a["fresh"] for a in t["drill"]["answers"])
    clock(14)
    final=latest(user)["result"]
    assert final["delta"]==33.3
    assert send(user,"view")["growth"]==original
    assert t["id"] not in str(final) and t["drill"]["answers"][0]["prompt"] not in str(final)


def test_locked_assessment_hides_guidance_and_rejects_start(user,clock):
    enroll(user,"ai")
    send(user,"assess",plan=PRE)
    entry=latest(user)
    assert "spec" not in entry and "result" not in entry
    assert not send(user,"weekly")["proposals"]
    with pytest.raises(PermissionError):
        mark(user,0)
    user.execute(command(user,"stop"))


def test_ended_focus_only_rates_and_revocation(user,clock):
    change(user,"enable")
    t=create(user)
    for i in range(3):
        clock(i)
        start(user,t,"25")
        clock(i,30)
        t=act(user,t,"interrupt")
        clock(i,50)
        t=act(user,t,"resume")
    clock(7)
    entry=enroll(user,"focus",True)
    assert entry["result"]["before"]["value"]==2.4
    for i in range(3):
        clock(7+i)
        mark(user,i)
        start(user,t,"25")
    assert latest(user)["result"]["after"]["value"] is None
    clock(14)
    r=latest(user)["result"]
    assert r["delta"]==-2.4 and "预期方向" in r["status"]
    assert "private" not in str(r) and "local step" not in str(r)
    enroll(user,"focus")
    change(user,"disable")
    assert latest(user)["cancelled"] and "result" not in latest(user)
    change(user,"clear",value="erase-focus")
    assert "trials" not in send(user,"view")
    assert send(user,"view")["tasks"][0]["id"]==t["id"]


def test_matched_work_guard_and_recalculation(user,clock):
    action(user,"enable")
    for i in range(3):
        report(user,complete(user,create(user)),minutes=50+i)
    report(user,complete(user,create(user)),minutes=999,approach="assisted")
    cross=create(user)
    clock(7)
    enroll(user,"work:build:first")
    report(user,complete(user,cross),minutes=999)
    for i in range(3):
        clock(7+i)
        mark(user,i)
        t=complete(user,create(user),i==2)
        report(user,t,minutes=30+i)
    clock(14)
    r=latest(user)["result"]
    assert r["before"]["value"]==51 and r["after"]["value"]==31 and r["delta"]==-20
    assert "先复查质量" in r["status"] and "999 分钟" not in str(r)
    assert r["after"]["quality"]["once"]==66.7
    report(user,t,minutes=20)
    assert latest(user)["result"]["delta"]==-21
    action(user,"remove",t["id"])
    assert latest(user)["result"]["delta"] is None
    assert "样本不足" in latest(user)["result"]["status"]
    with user.tx() as db:
        assert "private" not in str([dict(r) for r in experiments.rows(db,user.scope)])
    enroll(user,"ai")
    action(user,"clear",value="erase-impact")
    assert len(send(user,"view")["trials"]["entries"])==1 and latest(user)["active"]


def test_adherence_gate_prevents_overclaim(user,clock):
    action(user,"enable")
    for i in range(3):
        complete(user,create(user),True)
    clock(7)
    enroll(user,"work",True)
    for i in range(3):
        complete(user,create(user))
    clock(14)
    r=latest(user)["result"]
    assert r["after"]["value"]==100 and r["delta"] is None and "不足三天" in r["status"]


def test_plan_and_follow_up_use_their_own_units(user,clock):
    schedule(user,"enable")
    action(user,"enable")
    src=practice(user)
    t=complete(user,create(user,src))
    report(user,t,applied="guided")
    clock(7)
    entry=enroll(user,"plan",True)
    assert entry["result"]["before"]["value"]==1
    user.execute(command(user,"stop"))
    clock(14)
    first=send(user,"weekly",plan=entry["spec"]["week"])
    spec=next(s for s in first["proposals"] if s["method"]=="transfer")
    user.execute(command(user,"start",plan=first["start"],value=spec["token"]))
    entry=latest(user)
    assert entry["result"]["before"]["count"]=="0 / 1"
    report(user,t,applied="guided",reuse="alone")
    assert latest(user)["result"]["before"]["count"]=="1 / 1"


@pytest.mark.parametrize("primary",["once","checked"])
def test_weekly_quality_recommendation_tracks_the_actual_drop(user,clock,primary):
    schedule(user,"enable")
    action(user,"enable")
    for i in range(6):
        clock(0 if i<3 else 7)
        t=complete(user,create(user),redo=i==5 and primary=="once")
        report(user,t,minutes=50 if i<3 else 20,checked="no" if i==5 and primary=="checked" else "yes")
    clock(14)
    r=enroll(user,primary+":build:first",True)
    assert r["result"]["before"]["value"]==66.7
    for i in range(3):
        clock(14+i)
        mark(user,i)
        report(user,complete(user,create(user)),minutes=50)
    clock(21)
    r=latest(user)["result"]
    assert r["delta"]==33.3 and r["after"]["unit"]=="%"
    assert r["extra"] is None


def test_preview_flags_missing_samples_and_exhaustion(user,clock):
    p=send(user,"weekly")
    assert all("对照记录不足" in o["preview"] for o in p["proposals"])
    for _ in range(10):
        practice(user,"check")
    clock(1)
    p=send(user,"weekly")
    o=next(o for o in p["proposals"] if o["method"]=="check")
    assert "不足三道新题" in o["preview"] and "对照记录不足" not in o["preview"]
    r=enroll(user,"check")
    assert "preview" not in r["spec"] and "token" not in r["spec"]


def test_apply_requires_explicit_feedback_and_valid_link(user,clock):
    action(user,"enable")
    t=begin(user,"ai")
    for _ in range(3):
        t=pick(user,t)
    clock(1)
    enroll(user,"apply",True)
    job=complete(user,create(user,t))
    report(user,job)
    assert latest(user)["result"]["after"]["value"] is None
    report(user,job,applied="alone")
    assert latest(user)["result"]["after"]["count"]=="1 / 1"
    action(user,"disable")
    assert latest(user)["cancelled"] and "result" not in latest(user)


def test_old_tab_cannot_mark_or_clear_replacement_even_at_same_rev(user):
    enroll(user,"logic")
    outdated=[command(user,"mark",plan="0",value="yes"),command(user,"clear",value="erase-trials")]
    user.execute(command(user,"clear",value="erase-trials"))
    enroll(user,"logic")
    for old in outdated:
        assert send(user,"view")["trials"]["rev"]==old.rev
        with pytest.raises(ValueError):
            user.execute(old)
    assert latest(user)["used"]==0


def test_broken_trial_does_not_block_training_or_deletion(user):
    enroll(user,"check")
    with user.tx() as db:
        db.execute("UPDATE experiments_v1 SET payload='{}' WHERE scope=?",(user.scope,))
    assert send(user,"view")["trials"]["unavailable"]
    t=create(user)
    with pytest.raises(ValueError):
        mark(user,0)
    user.execute(command(user,"clear",value="erase-trials"))
    assert send(user,"view")["tasks"][0]["id"]==t["id"]
