"""All fixtures are disposable. No real history, approvals, or model calls."""
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest
import zstandard

import codex_report as cli
import codex_sync as sync
import global_access as hub
from main import create_app
import model_review as review
import model_stats as stats
from report_view import ViewProof
from test_coach import ledger,send,proof_headers
from test_codex_sync import text
from test_global_access import action


def fixture(home,project,modified=1,compressed=True):
    home.mkdir()
    folder=home/"sessions"
    folder.mkdir()
    path=folder/"rollout-2026-01-10-session.jsonl"
    with sqlite3.connect(home/"state_5.sqlite") as db:
        db.execute("""CREATE TABLE threads(id,cwd,source,updated_at_ms,updated_at,archived,
                    creator_account_id,creator_user_id,attached_thread_parent_id,rollout_path)""")
        db.execute("INSERT INTO threads VALUES ('session',?,'vscode',?,1,0,'acct','user',NULL,?)",
                   (str(project),modified,str(path)))
    events=[]
    with sqlite3.connect(home/"thread_history_1.sqlite") as db:
        db.execute("""CREATE TABLE thread_turns(thread_id,turn_id,rollout_ordinal,started_at,
                   duration_ms,status,first_user_item_id,final_agent_item_id)""")
        db.execute("CREATE TABLE thread_items(thread_id,turn_id,item_id,item_type,created_at_ms,item_json)")
        for i,status in enumerate(["completed"]*5+["failed","interrupted","inProgress","completed"]):
            tid="turn"+str(i)
            user="u"+str(i)
            agent="a"+str(i)
            db.execute("INSERT INTO thread_turns VALUES ('session',?,?,1736500000,?,?,?,?)",
                       (tid,i,None if i==2 else (i+1)*1000,status,user,agent if i!=8 else None))
            for name,kind,body in [(user,"userMessage",dict(content=text("test request "+str(i)))),
                                    (agent,"agentMessage",dict(text="answer private@example.com "+str(i)))]:
                db.execute("INSERT INTO thread_items VALUES ('session',?,?,?,10,?)",
                           (tid,name,kind,json.dumps(body)))
            if i!=4:
                events.append(json.dumps(dict(type="turn_context",payload=dict(
                    turn_id=tid,model="A" if i!=3 else "B",effort="high" if i<2 else "medium"))))
    encoded="\n".join(events).encode()
    if compressed:
        path.with_suffix(".jsonl.zst").write_bytes(zstandard.ZstdCompressor().compress(encoded))
    else:
        path.write_bytes(encoded)
    return home


@pytest.fixture
def history(ledger,tmp_path,monkeypatch):
    send(ledger,"enable")
    home=fixture(tmp_path/"new",tmp_path,modified=2)
    old=fixture(tmp_path/"old",tmp_path,compressed=False)
    monkeypatch.setattr(sync,"local_sources",lambda:[old,home])
    action(ledger,"once")
    sync.synchronize(ledger,None)
    stats.refresh(ledger)
    return ledger,home


def decision(store):
    batch=review.sample(store)
    return dict(snapshot=batch["snapshot"],total=batch["total"],
                votes={"wrong":[1],"solved":[2],"partial":[3],"error":[4],"unknown":[5]})


def test_per_turn_across_tiers_and_stores(history,monkeypatch,capsys):
    store,home=history
    data=stats.view(store)
    assert data["threads"]==1 and data["skipped"]==4
    assert data["total"]["pending"]==5 and data["total"]["errorRate"] is None
    assert "private@example.com" not in str(review.sample(store))
    assert "test request 1" in review.sample(store)["items"][0][4]
    assert review.publish(store,decision(store))==dict(reviewed=5,pending=0)
    stats.refresh(store)
    data=stats.view(store)
    assert data["total"]==dict(turns=5,timed=4,seconds=3.0,errors=2,checked=3,errorRate=66.7,
        solved=1,first=3,firstRate=33.3,pending=0,unclear=1,partial=1)
    med,high,b,unknown=data["rows"]
    assert med["seconds"] is None and med["firstRate"]==0 and med["errorRate"] is None
    assert high["effort"]=="high" and high["seconds"]==1.5 and high["errorRate"]==50
    assert b["model"]=="B" and b["errorRate"]==100 and b["firstRate"] is None
    assert unknown["model"]=="未知" and unknown["effort"]=="未知"
    assert "test request" not in str(data) and "private" not in str(data)
    with store.tx(readonly=True) as db:
        assert "private" not in str([tuple(r) for r in db.execute("SELECT * FROM model_turns")])
    monkeypatch.setattr(cli.coach,"local_store",lambda root:store)
    assert cli.main(["models"])==0
    assert "66.7%（2/3）" in capsys.readouterr().out
    for args in (["profile","--refresh"],["models","--demo"],["models","--source=chatgpt"]):
        assert cli.main(args)==1


@pytest.mark.parametrize("raw",[
    None, '{"text":""}', json.dumps({"text":" \t\n"}), '{}', '{"text":null}',
    '{"text":42}', '[]', '{"text":',
],ids=["missing-row","empty","whitespace","missing-text","null","non-string","non-object","invalid-json"])
def test_unusable_final_reply_is_skipped_for_timing_and_review(history,raw):
    store,home=history
    with sqlite3.connect(home/"thread_history_1.sqlite") as db:
        if raw is None:
            db.execute("DELETE FROM thread_items WHERE item_id='a0'")
        else:
            db.execute("UPDATE thread_items SET item_json=? WHERE item_id='a0'",(raw,))
    stats.refresh(store)
    data=stats.view(store)
    total=data["total"]
    assert data["skipped"]==5 and total["turns"]==4
    assert total["timed"]==3 and total["seconds"]==3.7  # (2 + 4 + 5) / 3
    high=next(r for r in data["rows"] if r["effort"]=="high")
    assert high["turns"]==high["timed"]==1 and high["seconds"]==2
    batch=review.sample(store)
    assert batch["total"]==total["pending"]==4
    assert [item[2] for item in batch["items"]]==[f"test request {i}" for i in range(1,5)]


def test_missing_reply_preserves_adjacent_feedback_and_other_verdicts(history):
    store,home=history
    review.publish(store,decision(store))
    with sqlite3.connect(home/"thread_history_1.sqlite") as db:
        db.execute("DELETE FROM thread_items WHERE item_id='a1'")
    stats.refresh(store)
    total=stats.view(store)["total"]
    assert total["pending"]==0 and total["solved"]==0
    assert total["checked"]==total["errors"]==2
    assert total["first"]==2 and total["firstRate"]==0
    assert review.sample(store)["items"]==[]


def test_replay_changes_and_atomic_checks(history):
    store,home=history
    vote=decision(store)
    for patch in [dict(total=3),dict(snapshot="invalid"),dict(votes={"error":[1,1]}),
                  dict(votes={"bad":[1]}),dict(votes={"wrong":[True]}),dict(votes={"solved":[6]})]:
        with pytest.raises(ValueError):
            review.publish(store,vote|patch)
    with sqlite3.connect(home/"thread_history_1.sqlite") as db:
        db.execute("UPDATE thread_items SET item_json=? WHERE item_id='a0'",(json.dumps(dict(text="edited")),))
    with pytest.raises(ValueError):
        review.publish(store,vote)
    stats.refresh(store)
    vote=decision(store)
    review.publish(store,vote)
    with pytest.raises(ValueError):
        review.publish(store,vote)
    with sqlite3.connect(home/"thread_history_1.sqlite") as db:
        db.execute("UPDATE thread_items SET item_json=? WHERE item_id='a0'",(json.dumps(dict(text="again")),))
    stats.refresh(store)
    assert stats.view(store)["total"]["pending"]==1
    assert review.sample(store)["items"][0][3]=="again"


def test_privacy_exclusion_revocation_and_erasure(history,tmp_path):
    store,home=history
    vote=decision(store)
    pid=hub.project(str(tmp_path),store.scope)[0]
    action(store,"exclude",task=pid)
    assert stats.view(store)==dict(status="empty")
    assert review.sample(store)["items"]==[]
    action(store,"include",task=pid)
    with pytest.raises(ValueError):
        review.publish(store,vote)
    action(store,"paused","on")
    assert stats.view(store)==dict(status="disabled")
    with pytest.raises(PermissionError):
        review.sample(store)
    action(store,"paused","off")
    action(store,"purge","delete-sync")
    with store.tx(readonly=True) as db:
        for table in ("model_scans","model_turns"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()


def test_owner_and_path_checks(history,tmp_path):
    store,home=history
    assert stats.rollout(home,str(tmp_path/"rollout-demo-session.jsonl"),"session") is None
    assert stats.rollout(home,str(home/"sessions"/"rollout-demo-other.jsonl"),"session") is None
    with sqlite3.connect(home/"state_5.sqlite") as db:
        db.execute("UPDATE threads SET creator_user_id='someone else'")
    with pytest.raises(PermissionError):
        stats.refresh(store)
    with pytest.raises(PermissionError):
        review.sample(store)


def test_newer_unsynced_history_stays_out_until_fresh_consent(history):
    store,home=history
    old=stats.view(store)
    with sqlite3.connect(home/"state_5.sqlite") as db:
        db.execute("UPDATE threads SET updated_at_ms=3")
    with pytest.raises(PermissionError):
        stats.refresh(store)
    assert stats.view(store)==old
    action(store,"once")
    sync.synchronize(store,None)
    assert stats.view(store)["stale"]==1
    stats.refresh(store)
    assert stats.view(store)["stale"]==0


def test_no_consent_does_not_open_history(ledger,monkeypatch):
    monkeypatch.setattr(sync,"local_sources",lambda:pytest.fail("unexpected history scan"))
    with pytest.raises(PermissionError):
        stats.refresh(ledger)
    with pytest.raises(PermissionError):
        review.sample(ledger)
    assert stats.view(ledger)==dict(status="disabled")
    assert not ledger.path.exists()


def test_read_only_api(history,tmp_path):
    store,_=history
    key=tmp_path/"secret"
    key.write_bytes(b"s"*32)
    api=create_app("sqlite://",coach_store=store)
    api.state.view_proof=ViewProof(key)
    with TestClient(api,base_url="http://127.0.0.1") as client:
        def request(data,kind="models"):
            return client.post("/api/v1/local/models",headers=proof_headers(key.read_bytes(),data,kind),content=data)
        assert request(b'{"action":"refresh"}').status_code==422
        assert request(b'{"action":"view"}',"score").status_code==403
        result=request(b'{"action":"view"}')
        assert result.headers["Cache-Control"]=="no-store"
        assert result.json()==stats.view(store)
        send(store,"disable")
        assert request(b'{"action":"view"}').json()==dict(status="disabled")

