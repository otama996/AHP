"""M19 status checks use disposable configs, records and sync providers."""
import json
from pathlib import Path
import sqlite3
import sys
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import coach
import codex_sync as sync
import register_coach
import register_global
from report_view import ViewProof
import runtime_status as runtime
from main import create_app
from test_coach import ledger, send, proof_headers
from test_companion import enabled, edit, view, run
from test_contextual import history, control, REDO
from test_fieldwork import user,clock,PRE
from test_global_access import action,grant,ready,dispatch
from test_codex_sync import Source,text


def snapshot(db, worker=None):
    return runtime.snapshot(db,worker,coach.now(),isolated=True)


def test_empty_and_disabled_never_create_or_read_sources(ledger,monkeypatch):
    monkeypatch.setattr(sync,"local_sources",lambda:pytest.fail("Source access"))
    assert snapshot(ledger)["database"]=="absent" and not ledger.path.exists()
    send(ledger,"enable")
    send(ledger,"disable")
    before=ledger.path.read_bytes()
    assert snapshot(ledger)["coach"] is None and before==ledger.path.read_bytes()


def test_unknown_store_is_untouched(ledger):
    ledger.path.write_bytes(b"not a database")
    assert snapshot(ledger)["database"]=="unavailable"
    assert ledger.path.read_bytes()==b"not a database"


def test_project_registration_is_not_runtime_evidence(tmp_path):
    root=tmp_path/"demo"
    home=root/".codex"
    (root/"backend").mkdir(parents=True)
    (root/"backend"/"coach_bridge.py").touch()
    register_coach.register(root,Path(sys.executable))
    assert runtime.installation(root,home,False,True)==dict(server="ok",hook="ok",skill="ok",tools=None)
    config=home/"config.toml"
    with config.open("a") as f:
        f.write("enabled = false\n")
    (home/"hooks.json").write_text("{}")
    status=runtime.installation(root,home,False)
    assert status["server"]=="disabled" and status["hook"]=="missing"


def test_user_registration_config_drift_is_readonly(tmp_path):
    home=tmp_path/"h"
    root=tmp_path/"p"
    (root/"backend").mkdir(parents=True)
    (root/"backend"/"global_bridge.py").touch()
    register_global.apply(home,home,root)
    files=register_global.targets(home,home)
    expected={p:p.read_bytes() for p in files}
    assert runtime.installation(root,home,True)==dict(server="ok",hook="ok",manifest="ok",skill="ok",tools=None)
    assert all(p.read_bytes()==raw for p,raw in expected.items())
    cfg,hooks,skill,manifest=files
    cfg.write_bytes(expected[cfg].replace(b"command =",b"disabled_command ="))
    hooks.write_text("invalid")
    assert runtime.installation(root,home,True)["hook"]=="unknown"
    skill.write_text("private")
    status=runtime.installation(root,home,True)
    assert status["server"]==status["skill"]==status["manifest"]=="changed"
    assert "private" not in str(status)
    manifest.unlink()
    assert runtime.installation(root,home,True)["manifest"]=="missing"


def test_config_cannot_supply_probe_command(tmp_path,monkeypatch):
    home=tmp_path/"h"
    register_global.apply(home,home)
    config=home/"config.toml"
    config.write_text('[mcp_servers.ahp_global]\ncommand="other"\nargs=["private"]')
    monkeypatch.setattr(runtime,"probe",lambda *a:pytest.fail("unexpected process"))
    result=runtime.installation(runtime.ROOT,home,True,True)
    assert result["server"]=="changed" and result["tools"] is None and "private" not in str(result)


def test_scoped_session_expiry_and_draft_counts(enabled,clock,tmp_path):
    db=enabled
    action(db,"live","on")
    token=grant(db,tmp_path/"private")
    cfg=snapshot(db)["coach"]
    assert cfg["sessions"]==1 and cfg["linked"]==cfg["drafts"]==0
    dispatch(db,"work_start",dict(session=token,ticket=ready(db,token),kind="build"))
    cfg=snapshot(db)["coach"]
    assert cfg["drafts"]==cfg["linked"]==1
    assert token not in str(cfg) and "private" not in str(cfg)
    clock(1)
    cfg=snapshot(db)["coach"]
    assert cfg["sessions"]==cfg["linked"]==0 and cfg["drafts"]==1
    action(db,"exclude",str(tmp_path/"private"))
    assert snapshot(db)["coach"]["excluded"]==1
    other=coach.Ledger(db.path,"separate")
    send(other,"enable")
    assert snapshot(other)["coach"]["drafts"]==0


def test_activity_counts_never_include_raw_content(enabled,clock):
    db=enabled
    history(db,clock,REDO)
    control(db,"measure","start-local")
    clock(6)
    run(db,"deliver")
    entry=snapshot(db)["coach"]
    assert entry["promoted"]==entry["approved"]==5
    assert entry["offered"]==entry["tracked"]==1 and entry["lastDraft"]==coach.now()
    assert "private" not in str(entry) and "suggestion" not in str(entry)
    edit(db,"adopt",view(db)["drafts"][0],"adopt")
    entry=snapshot(db)["coach"]
    assert entry["promoted"]==6 and entry["approved"]==5
    send(db,"assess",plan=PRE)
    entry=snapshot(db)["coach"]
    assert entry["assessment"] and not entry["offered"]


def test_mirror_is_aggregate_only_even_with_coach_off(ledger,tmp_path):
    source=Source(tmp_path/"PRIVATE")
    source.entries.append(("secret","userMessage",15,text("password=never-show")))
    sync.synchronize(ledger,[source],direct=True)
    result=snapshot(ledger)
    h=result["history"]
    assert h["threads"]==h["archived"]==h["projects"]==h["filtered"]==h["messages"]==1
    assert result["coach"] is None and result["sync"]==0
    assert all(x not in str(result) for x in ("normal first","PRIVATE","never-show","account",ledger.scope))
    with ledger.tx(readonly=True) as sql:
        def deny(op,table,col,*_):
            if op==sqlite3.SQLITE_READ and col in ("body","digest","owner","label","seed","token"):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        sql.set_authorizer(deny)
        assert runtime.mirror(sql,ledger.scope,None)==h


def test_no_live_handle_cannot_claim_sync_is_running(user,tmp_path):
    action(user,"once")
    sync.synchronize(user,[Source(tmp_path)])
    with user.tx() as sql:
        sql.execute("UPDATE hub_runs SET status='running',finished=NULL WHERE scope=?",(user.scope,))
    h=snapshot(user)["history"]
    assert h["status"]=="unconfirmed" and h["progress"] is None


def test_worker_reports_only_its_own_run_and_stops(user,tmp_path,monkeypatch):
    action(user,"sync","on")
    worker=sync.Worker(lambda:user)
    source=Source(tmp_path)
    entered,release=Event(),Event()
    def pause(tid):
        entered.set()
        release.wait(15)
        yield from source.entries
    source.items=pause
    monkeypatch.setattr(sync,"configured_sources",lambda stack:[source])
    worker.thread.start()
    try:
        assert entered.wait(9)
        r=snapshot(user,worker)
        assert r["worker"] and r["history"]["status"]=="running"
        p=r["history"]["progress"]
        assert p["phase"]=="scanning" and p["done"]==0 and p["total"]==1
        assert worker.snapshot("other",worker.current[1]) is None
        assert worker.snapshot(user.scope,"wrong") is None
    finally:
        release.set()
        worker.stop.set()
        worker.thread.join(10)
    r=snapshot(user,worker)
    assert not r["worker"] and r["history"]["status"]=="ok" and not r["history"]["progress"]


def test_signed_status_rejects_paths_and_replays(ledger,tmp_path,monkeypatch):
    secret=b"d"*32
    key=tmp_path/"key"
    key.write_bytes(secret)
    app=create_app("sqlite://",coach_store=ledger)
    app.state.view_proof=ViewProof(key)
    monkeypatch.setattr(runtime,"registrations",lambda *a:pytest.fail("No personal config in test server"))
    with TestClient(app,base_url="http://127.0.0.1") as client:
        url="/api/v1/local/coach"
        data=coach.Command(action="runtime_status",nonce=uuid4().hex).model_dump_json().encode()
        headers=proof_headers(secret,data)
        assert client.post(url,content=data).status_code==403
        response=client.post(url,headers=headers,content=data)
        assert response.status_code==200 and response.json()["registration"] is None
        assert response.headers["cache-control"]=="no-store"
        assert client.post(url,headers=headers,content=data).status_code==403
        bad=b'{"action":"runtime_probe","value":"custom"}'
        assert client.post(url,headers=proof_headers(secret,bad),content=bad).status_code==409
    assert not ledger.path.exists()
