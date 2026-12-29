"""Local calendar, consent and evidence. No wall-clock sleeps or personal files."""
from datetime import datetime, timedelta, timezone
import json

import pytest

import coach
from coach import Ledger, LESSON
from coach_bridge import invoke
from test_coach import ledger, send
from uuid import uuid4
from test_growth import clock, solve, PRE, R1
from test_transfer import practice, create, complete


def view(db):
    return send(db,"view")["routine"]


def command(op,**fields):
    return coach.Command(action=op,nonce=uuid4().hex,**fields)


def action(db,op,value=""):
    info=send(db,"view").get("routine",{})
    day=info.get("today","") if op in ("focus","review","rest") else ""
    return db.execute(command("routine_"+op,rev=info.get("rev",0),value=value,plan=day)).get("routine")


@pytest.fixture
def user(ledger,clock):
    send(ledger,"enable")
    action(ledger,"enable")
    return ledger


def test_default_off_and_scope_boundaries(ledger,clock):
    with pytest.raises(PermissionError):
        send(ledger,"routine_enable")
    assert "routine" not in send(ledger,"enable")
    with ledger.tx() as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='routine_v1'").fetchone()
    plan=action(ledger,"enable")
    assert plan["number"]==1 and plan["current"]["goal"]==3
    assert [i for i,d in enumerate(plan["calendar"]) if d["status"]=="planned"]==[0,3,6]
    assert plan["next"]["page"]=="tasks" and "实际任务" in plan["next"]["label"]
    assert not send(ledger,"view")["tasks"]
    other=Ledger(ledger.path,"other")
    assert "routine" not in send(other,"enable")
    action(other,"enable")
    action(ledger,"focus","check")
    send(ledger,"disable")
    assert not send(ledger,"enable")["routine"]["enabled"]
    clock(1)
    new=action(ledger,"enable")
    assert new["focus"]=="auto" and new["start"]==new["today"]
    send(ledger,"erase",value="erase-growth")
    assert "routine" not in send(ledger,"enable")
    assert view(other)["enabled"]


def test_same_day_repeats_and_valid_completions_only(user,clock):
    t=send(user,"assess",plan=PRE)["tasks"][0]
    pending=view(user)
    assert pending["next"]["task"]==t["id"] and pending["totalDays"]==0
    for v in "20120":
        t=send(user,"answer",t,value=v)["tasks"][0]
    solve(user,LESSON,"10210")
    complete(user,create(user))
    result=view(user)
    assert result["totalEvents"]==3 and result["totalDays"]==1
    assert "task" in {i["kind"] for i in result["current"]["items"]}
    assert result["next"] is None and result["calendar"][0]["status"]=="done"
    assert result["calendar"][1]["review"]
    clock(1,-1)
    assert "稍后" in view(user)["next"]["reason"]
    clock(1)
    assert view(user)["next"]["label"]=="复测 1 已开放"
    solve(user,R1,"02101")
    assert view(user)["current"]["completed"]==2


def test_delayed_retest_is_preserved_across_rest_and_week(user,clock):
    solve(user,PRE,"20120")
    solve(user,LESSON,"10210")
    clock(1)
    due=view(user)["reviewDue"]
    p=action(user,"rest","on")
    assert p["rest"] and p["next"] is None and p["reviewDue"]==due
    assert p["calendar"][1]["review"] and p["calendar"][1]["status"]=="rest"
    clock(7)
    p=view(user)
    assert p["number"]==2 and p["reviewDue"]==due and not p["rest"]
    assert "复测" in p["next"]["label"]
    assert p["history"][0]["completed"]==1 and p["current"]["goal"]==2
    assert send(user,"view")["growth"]["next"]["ready"]


def test_personal_direction_and_field_task(user,clock):
    practice(user)
    clock(3)
    result=action(user,"focus","check")
    assert result["next"]["target"]=="track-check"
    assert result["next"]["page"]=="drills"
    assert action(user,"rest","on")["next"] is None
    assert action(user,"rest","off")["next"]["target"]=="track-check"
    src=send(user,"view")["tasks"][0]
    t=create(user,src)
    assert view(user)["next"]["task"]==t["id"]
    done=complete(user,t)
    p=view(user)
    assert p["totalDays"]==2 and p["totalEvents"]==2
    assert p["current"]["items"][-1]["rev"]==done["rev"]
    assert "private" not in json.dumps(p)
    send(user,"bridge",value="read")
    assert "routine" not in invoke(user,"coach_status",{})
    with pytest.raises(PermissionError),user.tx() as db:
        user.apply(db,command("routine_enable"),"codex",())


def test_review_corrections_do_not_rewrite_history(user,clock):
    with pytest.raises(ValueError):
        action(user,"review","more")
    clock(7)
    p=action(user,"review","more")
    assert p["current"]["goal"]==4 and p["history"][0]["goal"]==3
    p=action(user,"review","keep")
    assert p["current"]["goal"]==3 and p["history"][0]["rating"]=="keep"
    for i in range(2,6):
        clock(i*7)
        p=action(user,"review","more")
    assert p["current"]["goal"]==5 and len(p["history"])==4
    p=action(user,"review","lighter")
    assert p["current"]["goal"]==4 and p["history"][0]["goal"]==5
    clock(6*7)
    assert view(user)["history"][0]["goal"]==4
    assert view(user)["current"]["goal"]==3


def test_request_replay_stale_dates_clock_rollback_and_reset(user,clock):
    p=view(user)
    c=command("routine_focus",rev=p["rev"],plan=p["today"],value="ai")
    updated=user.execute(c)["routine"]
    assert user.execute(c)["routine"]==updated
    with pytest.raises(ValueError):
        user.execute(c.model_copy(update={"value":"logic"}))
    with pytest.raises(ValueError):
        user.execute(command("routine_rest",value="on",rev=p["rev"],plan=p["today"]))
    clock(1)
    with pytest.raises(ValueError):
        user.execute(command("routine_rest",value="on",rev=updated["rev"],plan=p["today"]))
    action(user,"rest","on")
    clock(0)
    assert view(user)["clockError"]
    assert not action(user,"disable")["enabled"]
    with pytest.raises(PermissionError):
        action(user,"focus","auto")
    assert action(user,"clear","erase-routine") is None
    assert send(user,"view")["enabled"]


def test_local_day_rollover_and_no_active_hours_inference(user,monkeypatch):
    today=datetime.fromisoformat(view(user)["today"])
    def set_local(when):
        monkeypatch.setattr(coach,"now",lambda:when.astimezone(timezone.utc).isoformat())
    set_local(today+timedelta(hours=23,minutes=59,seconds=59))
    prev=action(user,"rest","on")
    midnight=today+timedelta(days=1)
    assert datetime.fromisoformat(prev["midnight"])==midnight.astimezone()
    set_local(midnight)
    assert not view(user)["rest"] and view(user)["today"]!=prev["today"]


def test_clear_retains_original_records_and_ratings_never_modify_scores(user,clock):
    solve(user,PRE,"20120")
    clock(7)
    before=send(user,"view")
    action(user,"review","more")
    action(user,"focus","ai")
    action(user,"clear","erase-routine")
    after=send(user,"view")
    assert after=={k:v for k,v in before.items() if k!="routine"}


def test_preview_schedules_only_the_known_review_and_respects_future_dates(user,clock):
    solve(user,PRE,"20120")
    solve(user,LESSON,"10210")
    clock(1)
    solve(user,R1,"02101")
    weeks=view(user)["preview"]
    assert len(weeks)==4
    reviews=[slot for w in weeks for slot in w["sessions"] if slot["review"]]
    assert len(reviews)==1 and reviews[0]["label"]=="复测 2"
    assert reviews[0]["day"]==coach.routine.local_day(view(user)["reviewDue"]).isoformat()
    assert all(len(w["sessions"])==3 for w in weeks[1:])
    assert all(slot["label"]=="独立验证" for slot in action(user,"focus","check")["preview"][-1]["sessions"])


def test_field_day_during_independent_assessment_stays_counted(user,clock):
    solve(user,PRE,"20120")
    solve(user,LESSON,"10210")
    clock(1)
    source=practice(user)
    clock(2)
    complete(user,create(user,source))
    old=view(user)
    assert old["totalDays"]==3
    send(user,"assess",plan=R1)
    new=view(user)
    assert new["totalDays"]==old["totalDays"]
    assert "专项 " not in str(new["preview"])


@pytest.mark.parametrize("op,value",[("focus","fake"),("rest","forever"),("review","fake"),("clear","wrong")])
def test_prevent_arbitrary_content(user,clock,op,value):
    clock(7)
    before=view(user)
    with pytest.raises(ValueError):
        action(user,op,value)
    assert view(user)==before
