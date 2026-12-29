"""M22 strategy lifecycle on disposable ledgers and controlled UTC clocks."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

import coach
import strategy
from test_coach import ledger, command, send
from test_companion import enabled, run, edit, view
from test_fieldwork import user, clock, PRE
from test_focus import start as focus, change as timer
from test_global_access import action, grant, ready, dispatch
from test_long_term import change, get
from test_transfer import create, complete
from test_work_review import confirm


def plan(db):
    return send(db,"view").get("strategy")


def opt(db):
    return command("strategy_start",value="observe-14-days",plan=plan(db)["tag"])


def pin(db):
    return db.execute(opt(db))["strategy"]


def baseline(db,clock,days=range(5),*,miss=5):
    change(db)
    for i,day in enumerate(days):
        clock(day)
        complete(db,create(db),redo=i<miss)


def test_no_grant_no_data_collection_and_no_auto_start(user,clock):
    assert plan(user) is None
    baseline(user,clock)
    assert plan(user)["phase"]=="offer"
    assert "private" not in json.dumps(plan(user))
    with user.tx(readonly=True) as db:
        assert not strategy.long_term.exists(db,"strategy_v1")
    other=coach.Ledger(user.path,"another")
    send(other,"enable")
    change(other)
    assert plan(other)["phase"]=="collect"
    with pytest.raises(ValueError):
        other.execute(opt(user))


@pytest.mark.parametrize("days,miss,status",[
    ([0,1,2,3],4,"collect"),([0]*6,6,"collect"),([0,0,0,1,2],3,"stable"),
    (range(6),2,"stable"),(range(7),3,"stable"),(range(6),3,"offer")
])
def test_minimum_sample_and_repeated_days(user,clock,days,miss,status):
    baseline(user,clock,days,miss=miss)
    assert plan(user)["phase"]==status


def test_only_new_full_tasks_count_and_no_early_change(user,clock):
    baseline(user,clock,miss=3)
    before=send(user,"view")
    old=create(user)
    p=pin(user)
    assert p["phase"]=="active" and p["before"]["hits"]==2
    assert p["after"]["total"]==0 and p["delta"] is None
    clock(5)
    complete(user,old)
    for i in range(5):
        clock(5+i)
        complete(user,create(user),redo=i==2)
    assert plan(user)["after"]["total"]==5 and plan(user)["delta"] is None
    clock(17,86399)
    assert plan(user)["phase"]=="active"
    assert "efficiency" not in plan(user)
    clock(18)
    assert plan(user)["delta"]==40 and plan(user)["phase"]=="closed"
    costs=plan(user)["efficiency"]
    assert costs["before"]==dict(reworked=3,redos=3,perTask=.6,timed=0,timedDays=0,medianSeconds=None)
    assert costs["after"]==dict(reworked=1,redos=1,perTask=.2,timed=0,timedDays=0,medianSeconds=None)
    clock(19)
    complete(user,create(user),redo=True)
    assert plan(user)["after"]["total"]==5
    clock(45)
    assert plan(user)["delta"]==40 and len(send(user,"view")["workReviews"])==1
    assert send(user,"view")["growth"]==before["growth"]
    clock(180)
    assert plan(user)==dict(phase="expired",tag=p["tag"])


def test_sparse_end_and_clock_rollback(user,clock):
    baseline(user,clock)
    pinned=pin(user)
    clock(3)
    assert plan(user)==dict(phase="clock",tag=pinned["tag"])
    clock(18)
    complete(user,create(user))
    assert plan(user)["phase"]=="closed" and plan(user)["delta"] is None
    assert "efficiency" not in plan(user)
    assert plan(user)["after"]["total"]==1


def test_lower_boundary_excluded_and_anchor_belongs_to_baseline(user,clock):
    change(user)
    for day in (0,1,2,3,4,5):
        clock(day)
        complete(user,create(user),redo=True)
    clock(14)
    assert pin(user)["before"]["total"]==5
    complete(user,create(user))
    # The same instant as the anchor is part of the baseline, never the later window.
    assert plan(user)["after"]["total"]==0
    clock(14,1)
    complete(user,create(user))
    assert plan(user)["after"]["total"]==1


def test_stale_offer_concurrent_start_and_clearing(user,clock):
    baseline(user,clock)
    initial=opt(user)
    clock(5)
    complete(user,create(user))
    with pytest.raises(ValueError):
        user.execute(initial)
    current=opt(user)
    for invalid in (dict(task="untrusted"),dict(nonce=""),dict(title="private"),dict(value="yes")):
        with pytest.raises(ValueError):
            user.execute(current.model_copy(update=invalid))
    with user.tx() as db,pytest.raises(PermissionError):
        user.apply(db,current,"codex",())
    def attempt(_):
        try:
            return user.execute(current)["strategy"]["phase"]
        except ValueError:
            return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert list(pool.map(attempt,range(3))).count("active")==1
    state=send(user,"view")
    tag=plan(user)["tag"]
    cleared=send(user,"strategy_clear",value="remove",plan=tag)
    assert cleared["tasks"]==state["tasks"] and cleared["memory"]==state["memory"]
    assert cleared["strategy"]["phase"]=="offer"
    with pytest.raises(ValueError):
        user.execute(current)
    with user.tx(readonly=True) as db:
        row=strategy.current(db,user.scope)
        assert all(row[k] is None for k in ("topic","project","kind","started"))


def test_corrections_recompute_and_forgetting_closes(user,clock):
    baseline(user,clock)
    pin(user)
    ref=get(user)["refs"][0]["ref"]
    change(user,"ignore","redo",ref)
    assert plan(user)["phase"]=="changed" and "before" not in plan(user)
    change(user,"restore","redo",ref)
    assert plan(user)["phase"]=="active"
    change(user,"forget","redo","forget-topic")
    assert plan(user)["phase"]=="collect"
    with user.tx(readonly=True) as db:
        assert strategy.current(db,user.scope)["started"] is None


def test_older_release_revocation_cannot_resurrect_a_strategy(user,clock):
    baseline(user,clock)
    p=pin(user)
    with user.tx() as db:
        db.execute("UPDATE memory_policy SET tag='legacy' WHERE scope=?",(user.scope,))
    assert plan(user)==dict(phase="changed",tag=p["tag"])
    change(user,"activity",value="on")
    assert plan(user)==dict(phase="changed",tag=p["tag"])


def test_unrelated_activity_consent_and_sync_purge_retain_approved_task_basis(user,clock):
    baseline(user,clock)
    p=pin(user)
    change(user,"activity",value="on")
    assert plan(user)==p
    action(user,"purge","delete-sync")
    assert plan(user)==p


@pytest.mark.parametrize("op",["disable","clear","coach","erase"])
def test_grant_removal_deletes_plan(user,clock,op):
    baseline(user,clock)
    pin(user)
    if op=="coach":
        send(user,"disable")
    elif op=="erase":
        send(user,"erase",value="erase-growth")
    else:
        change(user,op,value="erase-memory" if op=="clear" else "")
    assert plan(user) is None
    with user.tx(readonly=True) as db:
        assert strategy.current(db,user.scope) is None


def test_rank_actor_order_and_kind_isolation(enabled,clock):
    change(enabled)
    for day in range(5):
        clock(day)
        confirm(enabled,"tested","deliver","verify","change","deliver")
    p=plan(enabled)
    assert p["topic"]=="redo" and p["choices"]==3
    # A pre-revision verification cannot substitute for a check of the final version.
    for day in range(5,7):
        clock(day)
        confirm(enabled,"compare","deliver")
    assert plan(enabled)["topic"]=="verify"
    assert pin(enabled)["before"]["hits"]==0
    clock(8)
    confirm(enabled,"deliver","verify",kind="build")
    assert plan(enabled)["after"]["total"]==0
    confirm(enabled,"deliver","verify")
    assert plan(enabled)["after"]["hits"]==1
    change(enabled,"forget","verify","forget-topic")
    assert plan(enabled)["phase"]!="active"


def test_logic_excludes_non_comparison_work_and_assessment(enabled,clock):
    change(enabled)
    for day in range(5):
        clock(day)
        confirm(enabled,"deliver","verify",kind="write")
    assert plan(enabled)["phase"]=="stable"
    for day in range(5):
        clock(day+5)
        confirm(enabled,"deliver","verify")
    assert pin(enabled)["topic"]=="compare"
    send(enabled,"assess",plan=PRE)
    assert plan(enabled) is None


def test_efficiency_times_only_visible_tasks_and_respects_revocation(user,clock):
    change(user)
    timer(user,"enable")
    for day in range(10):
        clock(day)
        t=create(user)
        focus(user,t)
        clock(day,100+day)
        complete(user,t,redo=day<3)
        if day==4:
            pin(user)
    clock(19)
    costs=plan(user)["efficiency"]
    assert [costs[k]["medianSeconds"] for k in ("before","after")]==[102,107]
    timer(user,"disable")
    assert all(p["timed"]==0 and p["medianSeconds"] is None for p in plan(user)["efficiency"].values())
    change(user,"ignore","redo",get(user)["refs"][0]["ref"])
    assert "efficiency" not in plan(user)


def test_efficiency_sums_per_task_and_hides_one_sided_timing():
    records=[dict(task=i,ended=f"2026-01-{i+1:02d}T09:00:00+00:00",redos=2 if i==0 else 0,
                  timers=[dict(seconds=i+1),dict(seconds=10)]) for i in range(11)]
    before,after=({"refs":records[:5]},{"refs":records[5:10]})
    result=strategy.efficiency(records,before,after)
    assert result["before"]==dict(reworked=1,redos=2,perTask=.4,timed=5,timedDays=5,medianSeconds=13)
    assert result["after"]["medianSeconds"]==18
    for r in records[5:]:
        r["ended"]=records[5]["ended"]
    assert all(p["medianSeconds"] is None for p in strategy.efficiency(records,before,after).values())


def test_focus_is_measured_by_task_and_revoked(user,clock):
    change(user)
    timer(user,"enable")
    for day in range(5):
        clock(day)
        t=create(user)
        focus(user,t)
        clock(day,60)
        t=send(user,"interrupt",t)["tasks"][0]
        clock(day,75)
        t=send(user,"resume",t)["tasks"][0]
        clock(day,100)
        complete(user,t)
    p=pin(user)
    assert p["topic"]=="interrupt" and p["before"]["total"]==5
    clock(6)
    complete(user,create(user))
    assert plan(user)["after"]["total"]==0
    timer(user,"disable")
    assert plan(user)["phase"]=="stable"


@pytest.mark.parametrize("remove", [False, True])
def test_distinct_projects_cannot_pool_and_pause_hides(enabled,tmp_path,clock,remove):
    change(enabled)
    action(enabled,"live","on")
    for day in range(7):
        clock(day)
        path=tmp_path/("privateA" if day%2==0 or day==5 else "privateB")
        token=grant(enabled,path,str(day))
        d=dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind="build"))
        dispatch(enabled,"work_step",dict(session=token,handle=d["handle"],rev=1,event="deliver"))
        edit(enabled,"confirm",view(enabled)["drafts"][0],"confirm")
        if day==4:
            assert plan(enabled)["phase"]=="collect"
    p=pin(enabled)
    assert p["before"]["total"]==5 and p["topic"]=="verify"
    assert "private" not in str(p)
    action(enabled,"paused","on")
    assert plan(enabled)==dict(phase="paused",tag=p["tag"])
    action(enabled,"paused","off")
    assert plan(enabled)["phase"]=="active"
    if remove:
        pid=next(p["project"] for p in send(enabled,"view")["hub"]["projects"] if p["label"]=="privateA")
        action(enabled,"remove","remove-and-block",pid)
    else:
        action(enabled,"exclude",str(tmp_path/"privateA"))
    assert plan(enabled)["phase"]=="collect"
