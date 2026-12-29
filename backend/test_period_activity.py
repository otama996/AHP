"""Aggregate history and exact-revision user review using disposable stores only."""
from datetime import datetime
import re

import pytest

import coach
import codex_report as cli
import codex_review as review
import codex_sync as sync
from test_coach import ledger, send
from test_fieldwork import user, clock
from test_companion import enabled, edit, run, step, view
from test_codex_sync import Source, text
from test_global_access import action
from test_impact import action as impact
from test_monthly import date_at
from test_transfer import complete, create, report


def month(store,period="current"):
    return send(store,"monthly",plan=period)


def codes(store):
    return re.findall(r"\| ([a-f0-9]{12}) \|",review.pending(store))


def test_history_days_include_filtered_turns_without_retaining_them(user,tmp_path,monkeypatch):
    date_at(monkeypatch,"2026-02-03T11:00")
    source = Source(tmp_path)
    start = int(datetime.fromisoformat("2026-01-31T23:59").timestamp()*1000)
    source.entries = [("m","userMessage",start,text("kept")),
                      ("m","userMessage",start,text("kept")),
                      ("a","agentMessage",start,None),
                      ("unknown","userMessage",0,text("unknown date")),
                      ("s","userMessage",start+60000,text("password: PRIVATE")),
                      ("i","userMessage",start+60000,[dict(type="image")]),
                      ("d","userMessage",start+86400000*2,text("other day"))]
    action(user,"sync","on")
    sync.synchronize(user,[source,source])
    data = month(user)
    assert datetime.fromisoformat(data["usage"].pop("syncedAt"))
    assert data["usage"]==dict(status="ok",days=2,threads=1,messages=3)
    assert data["days"]==0 and data["chart"][0]["messages"]==2
    assert month(user,"2026-01-01")["usage"]["messages"]==1
    assert not any(s in str(data) for s in ("PRIVATE","kept","other day",user.scope,str(tmp_path)))
    with user.tx(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM hub_messages WHERE body LIKE '%PRIVATE%'").fetchone()
    assert sync.synchronize(user,[source])["last"]["unchanged"]==1
    source.modified+=1
    source.entries.pop()
    sync.synchronize(user,[source])
    assert month(user)["usage"]["messages"]==2
    action(user,"paused","on")
    assert month(user)["usage"]["messages"] is None
    action(user,"paused","off")
    action(user,"exclude",str(tmp_path))
    assert month(user)["usage"]["messages"]==0
    action(user,"purge","delete-sync")
    assert month(user)["usage"]["days"] is None
    with user.tx(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM hub_activity_days").fetchone()


def test_consent_interval_and_unavailable_history(tmp_path,monkeypatch):
    store=coach.local_store(tmp_path)
    send(store,"enable")
    seen=[]
    def sources(stack):
        seen.append(1)
        return [Source(tmp_path)]
    monkeypatch.setattr(sync,"configured_sources",sources)
    assert "暂无已同步" in cli.periods("weekly","current",False,tmp_path)
    assert not seen
    action(store,"sync","on")
    cli.periods("monthly","current",True,tmp_path)
    assert not seen
    for _ in range(2):
        cli.periods("overview","current",False,tmp_path)
    assert len(seen)==1
    action(store,"paused","on")
    assert "同步已暂停" in cli.periods("weekly","current",False,tmp_path)
    assert len(seen)==1


def test_confirmation_keeps_work_on_original_dates_and_deduplicates(enabled,monkeypatch):
    date_at(monkeypatch,"2026-01-31T23:30")
    run(enabled,"tested","deliver","change","tested","deliver")
    run(enabled,"tested")
    run(enabled)
    original=dict(started=3,tested=3,delivered=1,changes=1,pending=1)
    for period in ("monthly","weekly"):
        data=send(enabled,period,plan="current")
        assert data["output"]==original
        assert data["quality"]["accepted"]==0 and data["quality"]["firstRate"] is None
    before=enabled.path.read_bytes()
    [code]=codes(enabled)
    for invalid,reviewed in ((code,False),("all",True),(code+","+code,True),("",True)):
        with pytest.raises(review.ReviewError):
            review.accept(enabled,invalid,reviewed)
    assert enabled.path.read_bytes()==before
    date_at(monkeypatch,"2026-02-02T00:30")
    assert "通过 1 项" in review.accept(enabled,code,True)
    with pytest.raises(review.ReviewError):
        review.accept(enabled,code,True)
    jan=month(enabled,"2026-01-01")
    assert jan["output"]==dict(original,pending=0)
    assert jan["summary"]["completed"]==0
    feb=month(enabled)
    assert not any(feb["output"].values())
    assert feb["quality"]==dict(accepted=1,firstRate=0,checked=0,known=0,checkRate=None)
    assert feb["summary"]["revisions"]==1
    assert len(view(enabled)["drafts"])==2


def test_stale_and_disconnected_batches_are_atomic(enabled):
    first=run(enabled,"deliver")
    run(enabled,"deliver","verify","accept")
    old=codes(enabled)
    assert len(old)==2
    step(enabled,first,"change")
    with pytest.raises(review.ReviewError):
        review.accept(enabled,",".join(old),True)
    assert not send(enabled,"view")["tasks"]
    run(enabled,"deliver","verify")
    edit(enabled,"undo",view(enabled)["drafts"][0])
    detached,other=codes(enabled)
    with pytest.raises(review.ReviewError):
        review.accept(enabled,detached+","+other,True)
    assert not send(enabled,"view")["tasks"]
    review.accept(enabled,detached,True)
    run(enabled,"deliver")
    assert "通过 2 项" in review.accept(enabled,",".join(codes(enabled)),True)
    assert len(send(enabled,"view")["tasks"])==3
    assert not codes(enabled)


def test_manual_and_adopted_tasks_do_not_disclose_titles_or_duplicate_work(enabled,monkeypatch,capsys):
    impact(enabled,"enable")
    run(enabled,"tested","deliver")
    edit(enabled,"adopt",view(enabled)["drafts"][0],value="adopt")
    t=send(enabled,"submit",create(enabled))["tasks"][0]
    monkeypatch.setattr(coach,"local_store",lambda root:enabled)
    assert cli.main(["pending"])==0
    output=capsys.readouterr().out
    assert "工作台任务" in output and "private" not in output and t["id"] not in output
    assert month(enabled)["output"]==dict(started=2,tested=1,delivered=2,changes=0,pending=2)
    for code in codes(enabled):
        assert cli.main(["accept","--codes",code])==1
        assert cli.main(["accept","--codes",code,"--reviewed"])==0
    for task in send(enabled,"view")["tasks"]:
        report(enabled,task,checked="yes" if task["id"]==t["id"] else "no")
    complete(enabled,create(enabled),True)
    assert month(enabled)["quality"]==dict(accepted=3,firstRate=66.7,checked=1,known=2,checkRate=50)
    assert month(enabled)["output"]==dict(started=3,tested=1,delivered=3,changes=1,pending=0)


def test_disabled_and_assessment_guard(enabled):
    from test_growth import PRE
    run(enabled,"deliver")
    [code]=codes(enabled)
    send(enabled,"assess",plan=PRE)
    with pytest.raises(review.ReviewError):
        review.accept(enabled,code,True)
    send(enabled,"disable")
    with pytest.raises(review.ReviewError):
        review.pending(enabled)


def test_excluded_project_no_longer_appears_in_reports_or_acceptance(enabled,tmp_path):
    from test_global_access import grant, dispatch, ready
    action(enabled,"live","on")
    external=tmp_path/"external"
    token=grant(enabled,external)
    draft=dispatch(enabled,"work_start",dict(session=token,ticket=ready(enabled,token),kind="review"))
    dispatch(enabled,"work_step",dict(session=token,handle=draft["handle"],rev=1,event="deliver"))
    [code]=codes(enabled)
    assert month(enabled)["output"]["pending"]==1
    action(enabled,"exclude",str(external))
    assert not codes(enabled) and not any(month(enabled)["output"].values())
    with pytest.raises(review.ReviewError):
        review.accept(enabled,code,True)
    assert not send(enabled,"view")["tasks"]
