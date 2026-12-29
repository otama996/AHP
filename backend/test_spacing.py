"""M14 tests use isolated SQLite stores and a frozen UTC clock."""
from datetime import timedelta
from hashlib import sha256
import json
import sqlite3

import pytest

import drills
from assessment_bank import FORMS
from coach import Ledger,LESSON
from coach_bridge import invoke
from drill_bank import TRACKS,BANK
from test_coach import command,ledger,send
from test_drills import begin,pick
from test_growth import START,clock,PRE,R1,solve
from test_routine import action as plan
from test_experiments import enroll,latest


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    return ledger


def due(n):
    return (START+timedelta(days=n)).isoformat()


def board(user):
    return send(user,"view")["drills"]["recall"]


def batch(user,track="logic"):
    g=next(g for g in board(user)["groups"] if g["track"]==track)
    return command("drill",plan=track,value=g["token"])


def round_one(user,track="logic"):
    t=begin(user,track)
    t=pick(user,t,False)
    t=send(user,"hint",t)["tasks"][0]
    return pick(user,pick(user,t))


def test_all_ids_are_unique_and_originals_are_unchanged():
    prompts=set()
    for track in TRACKS:
        for i in range(30):
            q=drills.question(track,i)
            if i<10:
                assert q==BANK[track][i//2][i%2]
            assert q.prompt not in prompts and len(q.choices)==len(set(q.choices))==3
            assert q.hint and q.why and q.choices[q.key] not in q.hint
            prompts.add(q.prompt)
            for order in ([0,1,2],[2,0,1],[1,2,0]):
                item=drills.item(track,i,order)
                assert item["options"][item["key"]]==q.choices[q.key]
    assert len(prompts)==90
    assert prompts.isdisjoint(q.prompt for form in FORMS.values() for q in form)
    for i in [-1,30,True,2.0]:
        with pytest.raises(ValueError):
            drills.question("ai",i)


def test_due_boundaries_answer_provenance_and_stale_offer(user,clock):
    t=round_one(user)
    r=board(user)
    assert [c["outcome"] for c in r["items"]]==["miss","hint","pass"]
    assert [c["due"] for c in r["items"]]==[due(1),due(2),due(3)]
    assert not r["groups"] and r["next"]==due(1)
    assert [c["rev"] for c in r["items"]]==[2,4,5]
    assert all(c["task"]==t["id"][:8] for c in r["items"])
    assert t["id"] not in str(r) and t["drill"]["answers"][0]["prompt"] not in str(r)
    clock(0,86399)
    assert board(user)["due"]==0
    clock(1)
    c=batch(user)
    assert board(user)["due"]==1
    clock(2)
    with pytest.raises(ValueError):
        user.execute(c)
    rev=user.execute(batch(user))["tasks"][0]
    assert rev["drill"]["total"]==2 and not rev["drill"]["current"]["fresh"]
    assert "2 道" in rev["criterion"]
    assert rev["drill"]["review"]["basis"]==r["items"][:2]
    assert "key" not in rev["drill"]["current"]
    with pytest.raises(ValueError):
        begin(user,"ai")
    paused=send(user,"pause",rev)["tasks"][0]
    stored=Ledger(user.path,user.scope)
    resumed=send(stored,"resume",paused)["tasks"][0]
    assert resumed["drill"]["current"]==rev["drill"]["current"]
    finished=pick(user,pick(user,resumed))
    assert finished["state"]=="done" and not any(a["fresh"] for a in finished["drill"]["answers"])
    assert [a["result"] for a in finished["outcomes"]]==["practice_correct"]*2
    assert board(user)["due"]==0 and board(user)["next"]==due(3)
    assert [c["due"] for c in board(user)["items"]]==[due(3),due(9),due(9)]


def test_interval_ladder_cap_and_reset_on_hint_or_miss(user,clock):
    t=begin(user)
    for _ in range(3):
        t=pick(user,t)
    for day,following in ((3,10),(10,24),(24,54),(54,84)):
        clock(day)
        t=user.execute(batch(user))["tasks"][0]
        for _ in range(3):
            t=pick(user,t)
        assert [x["due"] for x in board(user)["items"]]==[due(following)]*3
    clock(84)
    t=user.execute(batch(user))["tasks"][0]
    t=send(user,"hint",t)["tasks"][0]
    t=pick(user,pick(user,pick(user,t),False))
    assert [x["due"] for x in board(user)["items"]]==[due(85),due(86),due(114)]
    assert [x["stage"] for x in board(user)["items"]]==[0,0,3]


def test_one_item_after_cancellation_no_unanswered_credit(user,clock):
    t=pick(user,begin(user),False)
    send(user,"cancel",t)
    clock(1)
    c=batch(user)
    r=user.execute(c)["tasks"][0]
    assert r["drill"]["total"]==1
    send(user,"cancel",r)
    assert board(user)["due"]==1
    r=user.execute(batch(user))["tasks"][0]
    a=command("answer",r,value="1")
    end=user.execute(a)
    assert end==user.execute(a) and end["tasks"][0]["state"]=="done"
    assert board(user)["due"]==0


def test_mixed_queue_is_per_track_and_per_skill(user,clock):
    for name in ("logic","ai","logic","logic"):
        round_one(user,name)
    clock(3)
    r=board(user)
    assert r["due"]==12 and len(r["groups"])==2 and r["next"] is None
    assert all(len({x["skill"] for x in g["basis"]})==3 for g in r["groups"])
    t=user.execute(batch(user,"ai"))["tasks"][0]
    assert all(x["track"]=="ai" for x in t["drill"]["review"]["basis"])
    t=pick(user,pick(user,pick(user,t)))
    assert board(user)["due"]==9 and len(board(user)["groups"])==1


def test_early_repeat_never_pushes_deadline_out(user,clock):
    for _ in range(10):
        t=begin(user)
        for _ in range(3):
            t=pick(user,t)
    assert len(board(user)["items"])==30
    clock(1)
    t=begin(user)
    t=pick(user,pick(user,t))
    t=pick(user,t,False)
    assert [c["due"] for c in board(user)["items"]]==[due(2)]+[due(3)]*29


def test_plan_weekly_and_trial_denominators(user,clock):
    plan(user,"enable")
    round_one(user)
    clock(3)
    assert send(user,"view")["routine"]["next"]["page"]=="tasks"
    plan(user,"focus","logic")
    v=send(user,"view")
    assert v["routine"]["next"]["target"]=="recall-logic"
    assert plan(user,"rest","on")["next"] is None
    plan(user,"rest","off")
    enroll(user,"logic")
    t=user.execute(batch(user))["tasks"][0]
    t=pick(user,pick(user,pick(user,t)),False)
    after=send(user,"view")
    assert after["growth"]==v["growth"]
    assert latest(user)["result"]["after"]["count"]=="0 / 0"
    p=send(user,"weekly")
    assert p["training"]["recalled"]==3 and p["training"]["retained"]==2
    assert p["training"]["fresh"]==3 and p["training"]["repeats"]==3
    assert any("到期复习无提示答对 2 / 3" in r["detail"] for r in p["refs"])
    assert p["days"]==2


def test_assessment_priority_lock_and_restore(user,clock):
    solve(user,PRE,"20120")
    solve(user,LESSON,"10210")
    round_one(user)
    clock(1)
    c=batch(user)
    t=send(user,"assess",plan=R1)["tasks"][0]
    assert send(user,"pause",t)["drills"]=={"locked":True}
    assert not send(user,"weekly")["proposals"]
    with pytest.raises(ValueError):
        user.execute(c)
    assert not any("drill" in x for x in send(user,"view")["tasks"])
    t=send(user,"resume",send(user,"view")["tasks"][0])["tasks"][0]
    for i in "02101":
        t=send(user,"answer",t,value=i)["tasks"][0]
    assert board(user)["due"]==1


def test_consent_scope_bridge_and_clock_guard(user,clock):
    round_one(user)
    clock(1)
    send(user,"bridge",value="answer")
    c=batch(user)
    assert "recall" not in str(invoke(user,"coach_status",{}))
    with pytest.raises(PermissionError),user.tx() as db:
        user.apply(db,c,"codex",())
    other=Ledger(user.path,"other")
    assert send(other,"enable")["drills"]["recall"]["items"]==[]
    with pytest.raises(ValueError):
        other.execute(c)
    send(user,"disable")
    with pytest.raises(PermissionError):
        user.execute(c)
    send(user,"enable")
    before=sha256(user.path.read_bytes()).digest()
    assert board(user)["due"]==1
    assert before==sha256(user.path.read_bytes()).digest()
    clock(-1)
    assert board(user)["clockError"] and not board(user)["items"]
    with pytest.raises(ValueError):
        begin(user)
    clock(1)
    assert board(user)["due"]==1
    send(user,"erase",value="erase-growth")
    assert send(user,"enable")["drills"]["recall"]["items"]==[]


def test_invalid_review_basis_fails_closed(user,clock):
    round_one(user)
    clock(1)
    t=user.execute(batch(user))["tasks"][0]
    start=json.loads(t["events"][0]["payload"])
    start["review"]["basis"][0]["rev"]=9999
    with sqlite3.connect(user.path) as db:
        db.execute("UPDATE events SET payload=? WHERE task=? AND rev=1",(json.dumps(start),t["id"]))
    assert send(user,"view")["drills"]=={"unavailable":True}
    assert not send(user,"disable")["enabled"]
