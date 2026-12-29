from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest
import coach
import focus
from assessment_bank import PRE
from coach import Ledger, Command, LESSON
from coach_bridge import invoke
from test_coach import ledger, send

START = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
def clock(monkeypatch):
    def set_time(sec):
        stamp = (START + timedelta(seconds=sec)).isoformat()
        monkeypatch.setattr(coach, "now", lambda: stamp)
    set_time(0)
    return set_time


def state(store):
    return send(store, "view")["focus"]


def change(store, op, **fields):
    return store.execute(Command(action="focus_"+op, rev=state(store)["rev"],
                                 nonce=uuid4().hex, **fields))["focus"]


def new(store):
    return send(store,"create",title="Private goal",criterion="check")["tasks"][0]


def start(store, t, duration="10"):
    return change(store,"start",task=t["id"],value=duration,title="local step")


def act(store, task, action, value=""):
    return next(t for t in send(store,action,task,value=value)["tasks"] if t["id"]==task["id"])


@pytest.fixture
def user(ledger, clock):
    send(ledger,"enable")
    change(ledger,"enable")
    return ledger


def test_opt_in_required_no_table(ledger):
    with pytest.raises(PermissionError):
        send(ledger,"focus_enable")
    send(ledger,"enable")
    t = new(ledger)
    assert state(ledger) == dict(enabled=False,rev=0)
    with pytest.raises(PermissionError):
        start(ledger,t)
    with ledger.tx() as db:
        assert not focus.exists(db)
    assert not change(ledger,"enable")["prompts"]


def test_boundaries_and_replay(user,clock):
    t = new(user)
    cmd = Command(action="focus_start",task=t["id"],value="10",rev=1,nonce="unique")
    result = user.execute(cmd)
    assert result == user.execute(cmd)
    with pytest.raises(ValueError):
        user.execute(cmd.model_copy(update={"value":"25"}))
    with pytest.raises(ValueError):
        user.execute(cmd.model_copy(update={"nonce":"stale"}))
    with pytest.raises(ValueError):
        start(user,new(user))
    clock(599)
    assert state(user)["active"]["elapsed"] == 599
    clock(600)
    result = state(user)
    assert not result["active"] and not result["notice"]
    assert result["recent"][0]["reason"] == "elapsed"
    assert result["totals"]["seconds"] == 600
    assert state(Ledger(user.path,user.scope)) == result
    clock(605401)
    assert state(user)["totals"]["blocks"] == 0


def test_pauses_interruptions_returns_and_effect(user,clock):
    t = new(user)
    change(user,"prompt_on")
    start(user,t)
    clock(25)
    t = act(user,t,"pause")
    clock(1025)
    assert state(user)["active"]["elapsed"] == 25
    t = act(user,t,"resume")
    for n in range(2):
        clock(1040+n*100)
        t = act(user,t,"interrupt")
        assert not state(user)["notice"]
        clock(1080+n*100)
        t = act(user,t,"resume")
    result = state(user)
    assert result["active"]["elapsed"] == 100
    assert result["active"]["returns"] == [40,40]
    assert result["notice"]["reason"] == "return" and result["notice"]["count"] == 2
    assert change(user,"helpful")["trace"][0]["response"] == "helpful"
    clock(1190)
    act(user,t,"submit")
    result = state(user)
    assert not result["active"]
    assert result["recent"][0]["reason"] == "submit"
    assert result["totals"] == dict(blocks=1,seconds=110,interruptions=2,returns=2)


def test_rework_tracked_only_for_chosen_task(user,clock):
    change(user,"prompt_on")
    t, other = new(user),new(user)
    start(user,t)
    for _ in range(2):
        other = act(user,other,"submit")
        other = act(user,other,"revise","sensitive reason")
    assert state(user)["active"]["task"] == t["id"] and not state(user)["notice"]
    for i in range(2):
        t = act(user,t,"submit")
        t = act(user,t,"revise","sensitive reason")
        assert bool(state(user)["notice"]) == (i==1)
    notice = state(user)["notice"]
    assert notice["reason"] == "revise" and notice["task"] == t["id"]
    assert change(user,"dismiss")["trace"][0]["response"]=="dismiss"
    with user.tx() as db:
        assert "sensitive" not in str([tuple(r) for r in db.execute("SELECT detail FROM focus_v1")])


def test_prompt_cooldown_limit_and_expiry(user,clock):
    t = new(user)
    change(user,"prompt_on")
    for i in range(4):
        start(user,t)
        clock(600*(i+1))
        result = state(user)
        assert bool(result["notice"]) == (i < 3)
        if i < 3:
            change(user,"dismiss")
    assert len(result["trace"]) == 3
    clock(86400)
    start(user,t)
    clock(87000)
    assert state(user)["notice"]["reason"] == "break"
    clock(87900)
    assert not state(user)["notice"]


def test_mute_and_cooldown(user,clock):
    t = new(user)
    change(user,"prompt_on")
    start(user,t)
    clock(600)
    assert change(user,"mute")["mutedSeconds"] == 1800
    start(user,t)
    clock(1200)
    assert not state(user)["notice"]
    assert not change(user,"unmute")["mutedUntil"]
    start(user,t)
    clock(1800)
    change(user,"dismiss")
    start(user,t)
    for _ in range(2):
        t = act(user,act(user,t,"interrupt"),"resume")
    assert not state(user)["notice"]
    clock(2400)
    assert state(user)["notice"]
    assert not change(user,"prompt_off")["notice"]
    assert not change(user,"prompt_on")["notice"]


def test_isolation_stop_erase_and_disable(user,clock):
    t = new(user)
    change(user,"prompt_on")
    start(user,t)
    other = Ledger(user.path,"other")
    send(other,"enable")
    change(other,"enable")
    with pytest.raises(ValueError):
        start(other,t)
    assert not state(other)["active"]
    clock(123)
    send(user,"disable")
    assert not send(user,"enable")["focus"]["enabled"]
    result = change(user,"enable")
    assert not result["prompts"] and not result["active"]
    assert result["recent"][0]["elapsed"] == 123
    assert change(user,"clear",value="erase-focus") == dict(enabled=False,rev=0)
    assert send(user,"view")["tasks"][0]["id"] == t["id"]
    change(user,"enable")
    start(user,t)
    send(user,"erase",value="erase-growth")
    assert send(user,"enable")["focus"]["rev"] == 0
    assert state(other)["enabled"]


def test_assessment_stops_timer_and_blocks_start(user,clock):
    t = new(user)
    start(user,t)
    before = send(user,"view")["growth"]
    clock(50)
    test = send(user,"assess",plan=PRE)["tasks"][0]
    assert state(user)["recent"][0]["reason"] == "assessment"
    for target in (test,t):
        with pytest.raises(ValueError):
            start(user,target)
    act(user,test,"cancel")
    assert send(user,"view")["growth"]["points"] == before["points"] == []


def test_no_leak_through_mcp_and_completion(user,clock):
    send(user,"bridge",value="answer")
    t = send(user,"accept",plan=LESSON)["tasks"][0]
    start(user,t)
    clock(13)
    for choice in "BACBA":
        brief=invoke(user,"coach_status",{})
        assert "local step" not in json.dumps(brief) and "focus" not in brief
        invoke(user,"coach_respond",dict(task=t["id"],rev=brief["rev"],choice=choice))
    assert state(user)["recent"][0]["reason"]=="done"
    with pytest.raises(PermissionError),user.tx() as db:
        user.apply(db,Command(action="focus_enable"),"codex",())


def test_bad_input_and_inactive_tasks(user):
    t = new(user)
    for length in ("-1","0","10000","10.0",""):
        with pytest.raises(ValueError):
            start(user,t,length)
    t=act(user,t,"pause")
    with pytest.raises(ValueError):
        start(user,t)
    with pytest.raises(ValueError):
        change(user,"stop")
    with pytest.raises(ValueError):
        change(user,"helpful")
    with pytest.raises(ValueError):
        change(user,"clear",value="wrong")


def test_subsecond_pauses_and_overdue_reopen(user,clock):
    change(user,"prompt_on")
    t = new(user)
    start(user,t)
    clock(0.75)
    t=act(user,t,"pause")
    clock(1.75)
    act(user,t,"resume")
    clock(2.5)
    assert state(user)["active"]["elapsed"] == 1
    clock(2500)
    result=state(Ledger(user.path,user.scope))
    assert result["totals"]["seconds"] == 600
    assert result["recent"][0]["ended"] == (START+timedelta(seconds=601)).isoformat()
    assert not result["notice"]


def test_private_log_cleanup_preserves_growth(user,clock):
    t = new(user)
    start(user,t)
    clock(60)
    act(user,t,"cancel")
    assert state(user)["recent"][0]["reason"] == "cancel"
    initial=send(user,"view")
    change(user,"clear",value="erase-focus")
    final=send(user,"view")
    assert initial["tasks"]==final["tasks"] and initial["growth"]==final["growth"]
    with user.tx() as db:
        assert not db.execute("SELECT * FROM focus_v1 WHERE scope=?",(user.scope,)).fetchone()
