"""M4 regression tests use temporary data and an injected UTC clock only."""
from datetime import datetime, timedelta, timezone

import pytest

import coach
from assessment_bank import FORMS, PRE, REVIEWS
from coach import Ledger, LESSON
from coach_bridge import invoke
from test_coach import command, send, ledger

START = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
R1, R2, R3 = REVIEWS


@pytest.fixture
def clock(monkeypatch):
    def set_time(days, seconds=0):
        moment = START + timedelta(days=days, seconds=seconds)
        monkeypatch.setattr(coach, "now", lambda: moment.isoformat())
    set_time(0)
    return set_time


def begin(store, code):
    return send(store, "accept" if code == LESSON else "assess", plan=code)["tasks"][0]


def solve(store, code, choices):
    task = begin(store, code)
    for choice in choices:
        view = send(store, "answer", task, value=choice)
        task = view["tasks"][0]
    assert task["state"] == "done"
    return view["growth"]


def test_distinct_forms_and_keys():
    assert len({q.prompt for form in FORMS.values() for q in form}) == 20
    for code, keys in zip((PRE, *REVIEWS), ("20120","02101","10212","21020"), strict=True):
        assert "".join(str(q.key) for q in FORMS[code]) == keys
        assert all(len(set(q.options)) == 3 and q.explanation for q in FORMS[code])


def test_no_answer_leak_no_submission_shortcut(ledger, clock):
    view = send(ledger, "enable")
    assert not view["growth"]["points"] and view["growth"]["delta"] is None
    t = begin(ledger, PRE)
    assert "key" not in t["assessment"]
    for action in ("submit", "hint", "finish"):
        with pytest.raises(ValueError):
            send(ledger, action, t)
    with pytest.raises(ValueError):
        begin(ledger, LESSON)
    cmd = command("answer", t, value="0")
    pending = ledger.execute(cmd)
    assert pending == ledger.execute(cmd)
    assert not pending["growth"]["points"]
    assert "correct" not in str(pending) and "expected" not in str(pending)
    assert pending["tasks"][0]["outcomes"][0]["result"] == "recorded"
    with pytest.raises(ValueError):
        send(ledger, "answer", t, value="2")
    t = send(ledger, "interrupt", pending["tasks"][0])["tasks"][0]
    assert send(ledger, "resume", t)["tasks"][0]["assessment"]["index"] == 1


def test_pretest_is_optional_once(ledger, clock):
    send(ledger,"enable")
    t = begin(ledger, PRE)
    send(ledger,"cancel",t)
    with pytest.raises(ValueError):
        begin(ledger, PRE)
    assert not solve(ledger, LESSON, "10210")["points"]


def test_growth_timeline_and_forced_wait(ledger, clock):
    send(ledger, "enable")
    growth = solve(ledger, PRE, "20121")
    assert growth["points"][0]["score"] == 80 and growth["advice"]["skill"] == "跨场景迁移"
    assert growth["delta"] is None and growth["hasBaseline"]
    growth = solve(ledger, LESSON, "10210")
    assert growth["practice"]["score"] == 100 and growth["delta"] is None
    for code in (PRE, R1, R2, R3):
        with pytest.raises(ValueError):
            begin(ledger, code)
    for index, (day, code, choices, delta) in enumerate(
            [(1,R1,"02101",20), (8,R2,"00000",-60), (38,R3,"21020",20)], 1):
        clock(day, -1)
        assert not send(ledger,"view")["growth"]["next"]["ready"]
        with pytest.raises(ValueError):
            begin(ledger, code)
        clock(day)
        assert send(ledger,"view")["growth"]["next"]["ready"]
        growth = solve(ledger, code, choices)
        assert growth["delta"] == delta and growth["completed"] == index
        assert growth["points"][-1]["transfer"] == (index != 2)
        with pytest.raises(ValueError):
            begin(ledger, code)
    assert growth["next"] is None
    assert [p["score"] for p in growth["points"]] == [80,100,20,100]
    assert growth["previousDelta"] == 80
    assert growth["skills"][-1] == dict(skill="跨场景迁移", series=[False,True,False,True], reviewPasses=2)
    other = Ledger(ledger.path, ledger.scope)
    assert send(other,"view")["growth"] == growth
    for point in growth["points"]:
        assert [e["rev"] for e in point["evidence"]] == [2,3,4,5,6]


def test_no_backfill_legacy_and_late_attempt(ledger, clock):
    send(ledger, "enable")
    solve(ledger, LESSON, "10210")
    with pytest.raises(ValueError):
        begin(ledger, PRE)
    clock(50)
    first = solve(ledger, R1, "02101")
    assert first["delta"] is None and not first["hasBaseline"]
    assert first["next"]["due"] == (START + timedelta(days=57)).isoformat()
    clock(57)
    assert solve(ledger, R2, "10212")["delta"] == 0


def test_practice_first_exposure_across_restart(ledger, clock):
    send(ledger, "enable")
    t = begin(ledger, LESSON)
    t = send(ledger,"hint",t)["tasks"][0]
    t = send(ledger,"answer",t,value="1")["tasks"][0]
    t = send(ledger,"answer",t,value="1")["tasks"][0]
    send(ledger,"cancel",t)
    g = solve(ledger, LESSON, "10210")
    assert g["practice"]["first"] == 3
    assert g["practice"]["evidence"][0]["task"] == t["id"]
    assert g["practice"]["evidence"][0]["choice"] == "请求提示"


def test_scope_and_erasure(ledger, clock):
    send(ledger, "enable")
    solve(ledger, PRE, "00000")
    other = Ledger(ledger.path, "other")
    assert not send(other,"enable")["growth"]["points"]
    task = send(ledger,"create",title="goal",criterion="proof")["tasks"][0]
    t = send(ledger,"submit",task)["tasks"][0]
    state = send(ledger,"finish",t,value="completed")
    assert len(state["growth"]["points"]) == 1
    assert "growth" not in send(ledger,"disable")
    assert send(ledger,"enable")["growth"]["points"]
    send(ledger,"erase",value="erase-growth")
    assert not send(ledger,"enable")["growth"]["points"]


def test_unauthorized_assessment_and_codex_boundary(ledger, clock):
    with pytest.raises(PermissionError):
        begin(ledger, PRE)
    send(ledger,"enable")
    send(ledger,"bridge",value="answer")
    t = begin(ledger, PRE)
    summary = invoke(ledger,"coach_status",{})
    assert not ({"growth","assessment","lesson","task"} & summary.keys())
    with pytest.raises(PermissionError):
        invoke(ledger,"coach_respond",dict(task=t["id"],rev=t["rev"],choice="C"))
    with pytest.raises(PermissionError), ledger.tx() as db:
        ledger.apply(db,command("answer",t,value="2"),"codex",())


def test_review_cannot_reset_or_preview(ledger, clock):
    send(ledger,"enable")
    solve(ledger,LESSON,"10210")
    clock(1)
    t = begin(ledger,R1)
    with pytest.raises(ValueError):
        send(ledger,"cancel",t)
    t = send(ledger,"pause",t)["tasks"][0]
    assert "assessment" not in t
    with pytest.raises(ValueError):
        begin(ledger,R1)
    t = send(ledger,"resume",t)["tasks"][0]
    assert t["assessment"]["index"] == 0


def test_zero_distinct_from_missing_and_bad_evidence(ledger, clock):
    send(ledger,"enable")
    g = solve(ledger,PRE,"01201")
    assert g["points"][0]["score"] == 0
    with ledger.tx() as db:
        db.execute("DELETE FROM outcomes WHERE rev=3")
    assert send(ledger,"view")["growth"] == {"unavailable":True}
    assert not send(ledger,"erase",value="erase-growth")["enabled"]
