"""Practice isolation, coverage, scheduling and recovery on real SQLite ledgers."""
import json
import sqlite3
import pytest

import drills
from coach import Ledger, LESSON
from coach_bridge import invoke
from assessment_bank import FORMS, PRE, REVIEWS
from drill_bank import BANK, TRACKS, SKILL
from test_coach import command, send, ledger
from test_growth import solve, clock


def offer(store,track):
    view=send(store,"view")["drills"]
    return next(o for o in view["options"] if o["track"]==track)


def begin(store,track="logic"):
    spec=offer(store,track)
    return send(store,"drill",plan=track,value=spec["token"])["tasks"][0]


def pick(store,t,correct=True):
    d=t["drill"]
    q=d["current"]
    case=drills.question(d["track"],q["index"])
    index=q["options"].index(case.choices[case.key])
    return send(store,"answer",t,value=str(index if correct else (index+1)%3))["tasks"][0]


def test_frozen_cases_distinct():
    prompts=set()
    for track,skills in BANK.items():
        assert len(skills)==len(SKILL[track])==5
        for pair in skills:
            assert len(pair)==2
            for case in pair:
                assert len(set(case.choices))==3 and case.key in range(3)
                assert case.hint and case.why and case.choices[case.key] not in case.hint
                prompts.add(case.prompt)
    assert len(prompts)==30
    assert prompts.isdisjoint(q.prompt for form in FORMS.values() for q in form)


@pytest.mark.parametrize("track",TRACKS)
def test_round_coverage_and_independent_counts(ledger,track):
    send(ledger,"enable")
    exposed=set()
    for _ in range(11):
        t=begin(ledger,track)
        skills=set()
        for _ in range(3):
            q=t["drill"]["current"]
            assert "key" not in q and "why" not in q and q["hint"] is None
            assert q["fresh"]==(q["index"] not in exposed)
            if len(exposed)<30:
                assert q["fresh"]
            exposed.add(q["index"])
            skills.add(q["skill"])
            t=pick(ledger,t)
        assert len(skills)==3 and t["state"]=="done"
        assert [r["evidence"] for r in t["outcomes"]]==[a["choice"] for a in t["drill"]["answers"]]
    assert len(exposed)==30
    assert offer(ledger,track)["stats"]==dict(completed=11,fresh=30,independent=30,hints=0,repeats=3)
    data=send(ledger,"view")["growth"]
    assert not data["points"] and data["practice"] is None and data["next"] is None


def test_baseline_priority_lock_and_recovery(ledger,clock):
    clock(0)
    info=send(ledger,"enable")["drills"]
    spec=info["options"][0]
    assert info["pre"]
    base=solve(ledger,PRE,"20121")
    with pytest.raises(ValueError):
        send(ledger,"drill",plan=spec["track"],value=spec["token"])
    t=begin(ledger)
    assert t["drill"]["current"]["skill"]=="跨场景迁移"
    assert "前测" in t["drill"]["reason"]
    assert send(ledger,"view")["growth"]==base
    solve(ledger,LESSON,"10210")
    clock(1)
    view=send(ledger,"assess",plan=REVIEWS[0])
    assert view["drills"]=={"locked":True}
    assert all("drill" not in row for row in view["tasks"])
    r=send(ledger,"pause",view["tasks"][0])["tasks"][0]
    with pytest.raises(ValueError):
        send(ledger,"hint",t)
    with pytest.raises(ValueError):
        pick(ledger,t)
    with pytest.raises(ValueError):
        send(ledger,"drill",plan=spec["track"],value=spec["token"])
    r=send(ledger,"resume",r)["tasks"][0]
    for i in "02101":
        view=send(ledger,"answer",r,value=i)
        r=view["tasks"][0]
    assert view["drills"]["active"]==t["id"]
    assert view["growth"]["delta"]==20


def test_no_second_chance_by_cancelling_and_reopening(ledger):
    send(ledger,"enable")
    t=begin(ledger,"check")
    first=t["drill"]["current"]
    send(ledger,"cancel",t)
    with pytest.raises(ValueError):
        send(ledger,"assess",plan=PRE)
    for _ in range(11):
        t=begin(ledger,"check")
        for _ in range(3):
            q=t["drill"]["current"]
            if q["prompt"]==first["prompt"]:
                assert not q["fresh"]
                assert pick(ledger,t)["outcomes"][-1]["result"]=="practice_correct"
                return
            t=pick(ledger,t)
    pytest.fail("expected review of the cancelled case")


def test_hint_miss_and_targeted_followup_survive_reload(ledger):
    send(ledger,"enable")
    t=begin(ledger,"ai")
    first=t["drill"]["current"]
    t=send(ledger,"hint",t)["tasks"][0]
    assert t["drill"]["current"]["hint"]
    with pytest.raises(ValueError):
        send(ledger,"hint",t)
    paused=send(ledger,"pause",t)["tasks"][0]
    assert paused["drill"]["current"] is None
    with pytest.raises(ValueError):
        send(ledger,"answer",paused,value="1")
    reopened=Ledger(ledger.path,ledger.scope)
    t=send(reopened,"resume",paused)["tasks"][0]
    assert t["drill"]["current"]["options"]==first["options"]
    t=pick(reopened,t)
    t=pick(reopened,t,False)
    t=pick(reopened,t)
    assert t["drill"]["answers"][0]["hinted"]
    assert not t["drill"]["answers"][1]["correct"]
    assert t["outcomes"][0]["result"]=="practice_correct"
    assert t["outcomes"][1]["result"]=="practice_miss"
    new=send(reopened,"view")["drills"]["options"][0]
    assert new["track"]=="ai" and new["stats"]["independent"]==1 and new["stats"]["hints"]==1
    assert new["skills"][0]==first["skill"] and new["cases"][0]!=first["index"]
    assert t["id"][:8] in new["reason"]


def test_evidence_for_ai_and_verify_suggestions(ledger):
    send(ledger,"enable")
    state=ledger.execute(command("view"),plans=[dict(id="verify-v1",refs=[{"chat":1}])])
    assert state["drills"]["options"][0]["track"]=="check"
    t=send(ledger,"create",title="目标",criterion="标准")["tasks"][0]
    for _ in range(2):
        t=send(ledger,"submit",t)["tasks"][0]
        t=send(ledger,"revise",t,value="返工原因")["tasks"][0]
    top=send(ledger,"view")["drills"]["options"][0]
    assert top["track"]=="ai" and top["skills"][0]=="定向修订"
    assert "返工原因" not in top["reason"] and t["id"][:8] in top["reason"]


def test_newer_review_can_supersede_earlier_practice(ledger,clock):
    clock(0)
    send(ledger,"enable")
    solve(ledger,PRE,"20120")
    solve(ledger,LESSON,"10210")
    t=begin(ledger)
    for _ in range(3):
        t=pick(ledger,t)
    clock(1)
    solve(ledger,REVIEWS[0],"12101")
    assert "复测 1 · 第 1 题" in offer(ledger,"logic")["reason"]


def test_authorization_replay_and_isolation(ledger):
    with pytest.raises(PermissionError):
        send(ledger,"drill",plan="ai")
    spec=send(ledger,"enable")["drills"]["options"][0]
    start=command("drill",plan=spec["track"],value=spec["token"])
    t=ledger.execute(start)["tasks"][0]
    assert ledger.execute(start)["tasks"][0]==t
    with pytest.raises(ValueError):
        begin(ledger)
    with pytest.raises(ValueError):
        send(ledger,"submit",t)
    with pytest.raises(ValueError):
        send(ledger,"answer",t,value="3")
    send(ledger,"bridge",value="answer")
    assert "task" not in invoke(ledger,"coach_status",{})
    with pytest.raises(PermissionError):
        invoke(ledger,"coach_respond",dict(task=t["id"],rev=1,choice="A"))
    with pytest.raises(PermissionError),ledger.tx() as db:
        ledger.apply(db,command("answer",t,value="0"),"codex",())
    answer=command("answer",t,value="0")
    view=ledger.execute(answer)
    assert view["tasks"]==ledger.execute(answer)["tasks"]
    with pytest.raises(ValueError):
        send(ledger,"answer",t,value="1")
    other=Ledger(ledger.path,"another")
    assert not send(other,"enable")["tasks"]
    begin(other)
    assert "drills" not in send(ledger,"disable")
    assert send(ledger,"enable")["drills"]["active"]==t["id"]
    send(ledger,"erase",value="erase-growth")
    assert not send(ledger,"enable")["tasks"]
    assert send(other,"view")["drills"]["active"]


def test_damaged_case_fails_closed_without_hiding_controls(ledger):
    send(ledger,"enable")
    t=pick(ledger,begin(ledger))
    with sqlite3.connect(ledger.path) as db:
        data=json.loads(t["events"][1]["payload"])
        data["choice"]="bad evidence"
        db.execute("UPDATE events SET payload=? WHERE task=? AND rev=2",(json.dumps(data),t["id"]))
    view=send(ledger,"view")
    assert view["drills"]=={"unavailable":True}
    assert "drill" not in view["tasks"][0]
    with pytest.raises(ValueError):
        send(ledger,"answer",t,value="0")
    assert not send(ledger,"disable")["enabled"]
