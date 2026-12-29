"""Synthetic calendar boundaries, consent, privacy and whole-month comparisons."""
from datetime import datetime,timezone
import pytest

import coach
from test_coach import ledger, send
from test_transfer import create,complete,report
from test_impact import action as impact
from test_routine import action as routine
from test_focus import change,start


def date_at(monkeypatch, date):
    value=datetime.fromisoformat(date).astimezone(timezone.utc).isoformat()
    monkeypatch.setattr(coach,"now",lambda:value)


def read(store,period=""):
    return send(store,"monthly",plan=period)


@pytest.mark.parametrize("date,count",[("2024-02",29),("2025-02",28),("2026-04",30),("2026-12",31)])
def test_empty_month_and_disabled(ledger,monkeypatch,date,count):
    date_at(monkeypatch,date+"-09T12:00")
    with pytest.raises(PermissionError):
        read(ledger)
    assert not ledger.path.exists()
    send(ledger,"enable")
    data=read(ledger)
    assert data["basis"]=="month" and data["version"]=="monthly-v1" and not data["closed"]
    assert data["start"]==date+"-01" and data["end"]==date+"-"+str(count)
    assert len(data["chart"])==count and sum(d["future"] for d in data["chart"])==count-9
    assert data["refs"]==[] and data["prior"] is data["goal"] is data["previous"] is None
    for bad in (date+"-02","2099-11-01","20241201","bad","2020-01-01"):
        with pytest.raises(ValueError):
            read(ledger,bad)
    with pytest.raises(ValueError):
        send(ledger,"monthly",title="text")
    send(ledger,"disable")
    with pytest.raises(PermissionError):
        read(ledger)


def test_december_january_local_boundary(ledger,monkeypatch):
    date_at(monkeypatch,"2025-12-31T23:55")
    send(ledger,"enable")
    routine(ledger,"enable")
    change(ledger,"enable")
    complete(ledger,create(ledger))
    t=create(ledger)
    start(ledger,t)
    date_at(monkeypatch,"2026-01-01T00:05")
    complete(ledger,t,True)
    before=ledger.path.read_bytes()
    dec=read(ledger)
    jan=read(ledger,dec["following"])
    assert dec["start"]=="2025-12-01" and dec["chart"][-1]["tasks"]==1
    assert dec["summary"]["seconds"]==0 and jan["summary"]["seconds"]==600
    assert jan["previous"]==dec["start"] and jan["prior"] is None
    assert jan["chart"][0]["tasks"]==1 and jan["summary"]["revisions"]==1
    assert read(ledger,"current")==jan and ledger.path.read_bytes()==before
    assert send(ledger,"weekly")["basis"]=="routine"
    assert "private" not in str(jan) and t["id"] not in str(jan)
    assert "proposals" not in jan and "本周" not in str(jan)


def test_full_month_compares_february_to_january_and_retracts(ledger,monkeypatch):
    date_at(monkeypatch,"2024-01-01T10:00")
    send(ledger,"enable")
    impact(ledger,"enable")
    for day in (1,29,31):
        date_at(monkeypatch,f"2024-01-{day:02}T16:00")
        report(ledger,complete(ledger,create(ledger)),minutes=40)
    for day in (1,15,29):
        date_at(monkeypatch,f"2024-02-{day:02}T23:59")
        t=complete(ledger,create(ledger),redo=day==29)
        report(ledger,t,minutes=30)
    assert read(ledger,"current")["work"]["groups"][0]["delta"]=={}
    date_at(monkeypatch,"2024-03-01T00:00")
    data=read(ledger)
    assert data["end"]=="2024-02-29" and data["days"]==3
    assert data["prior"]["first"]==3 and data["summary"]["first"]==2
    assert data["work"]["groups"][0]["delta"]["once"]==-33.3
    assert "前一月" in data["actions"][0]["reason"]
    assert len([r for r in data["refs"] if r["kind"]=="prior"])==3
    impact(ledger,"remove",t["id"])
    assert read(ledger)["work"]["groups"][0]["delta"]=={}
    impact(ledger,"disable")
    assert read(ledger)["work"] is None
    assert read(ledger)["summary"]["reworked"]==1
