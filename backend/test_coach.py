import hmac
import sqlite3
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from coach import Command, Ledger, scoped, sha256
from main import create_app, EXTENSION_ORIGIN
from report_view import ViewProof


def command(action,t=None,**fields):
    return Command(action=action,nonce=uuid4().hex,task=t["id"] if t else "",
                   rev=t["rev"] if t else 0,**fields)


def send(store,action,t=None,**kw):
    return store.execute(command(action,t,**kw))


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path/"coach.db",scoped("A","W","P"))


def test_consent_lifecycle_and_replay(ledger):
    create=command("create",title="合成目标",criterion="通过两项检查")
    with pytest.raises(PermissionError):
        ledger.execute(create)
    send(ledger,"enable")
    t=ledger.execute(create)["tasks"][0]
    assert ledger.execute(create)["tasks"]==[t]
    with pytest.raises(ValueError):
        ledger.execute(create.model_copy(update={"title":"different"}))
    with pytest.raises(ValueError):
        send(ledger,"finish",t,value="bad")
    old=t
    for step in ("pause","resume","interrupt","resume","submit","revise","submit","finish"):
        t=send(ledger,step,t,value="测试记录")["tasks"][0]
    assert t["state"]=="done" and len(t["events"])==9 and len(t["outcomes"])==2
    assert all(o["kind"]=="self_report" for o in t["outcomes"])
    with pytest.raises(ValueError):
        send(ledger,"pause",old)
    send(ledger,"disable")
    assert not send(ledger,"view")["tasks"]
    reopened=Ledger(ledger.path,ledger.scope)
    assert send(reopened,"enable")["tasks"]==[t]
    assert not send(reopened,"erase",value="erase-growth")["enabled"]
    assert not send(reopened,"enable")["tasks"]


@pytest.mark.parametrize("scope",[("B","W","P"),("A","Z","P"),("A","W","Q")])
def test_scopes(ledger,scope):
    other=Ledger(ledger.path,scoped(*scope))
    send(ledger,"enable")
    t=send(ledger,"create",title="isolated",criterion="ok")["tasks"][0]
    assert not send(other,"enable")["tasks"]
    with pytest.raises(ValueError):
        send(other,"cancel",t)
    send(other,"erase",value="erase-growth")
    assert send(ledger,"cancel",t)["tasks"][0]["state"]=="cancelled"


def test_fail_closed_and_rollback(ledger):
    send(ledger,"enable")
    with pytest.raises(RuntimeError):
        with ledger.tx() as db:
            db.execute("DELETE FROM permissions")
            raise RuntimeError
    assert send(ledger,"view")["enabled"]
    with sqlite3.connect(ledger.path) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError):
        send(ledger,"view")


def test_workspace_pair_requires_consent_and_excludes_quotes(tmp_path,ledger,monkeypatch):
    import main
    pair=tmp_path/"pair"
    pair.touch()
    monkeypatch.setattr(main,"ROOT",tmp_path)
    monkeypatch.setattr(main.unified,"PAIR",pair)
    monkeypatch.setattr(main.coach,"local_store",lambda root:ledger)
    reads=[]
    def joint(engine):
        reads.append(True)
        return {"joint":{"overall":{"score":73.5},"confidence":{"level":"中"}},
                "behavior":{"cases":[{"quote":"private-quote"}],"scales":[]}}
    monkeypatch.setattr(main.unified,"read_joint",joint)
    secret=b"w"*32
    file=tmp_path/"secret"
    file.write_bytes(secret)
    app=create_app()
    app.state.view_proof=ViewProof(file)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        def request(action):
            data=command(action).model_dump_json().encode()
            result=client.post("/api/v1/local/coach",headers=proof_headers(secret,data),content=data)
            assert result.status_code==200 and "private-quote" not in result.text
            return result.json()
        assert "portraitSummary" not in request("view")
        assert not reads and not ledger.path.exists()
        assert request("enable")["portraitSummary"]=={"score":73.5,"confidence":"中"}
        weekly=request("weekly")
        assert weekly["version"]=="weekly-v1" and "portraitSummary" not in weekly
        assert "tasks" not in weekly
        assert len(reads)==1
        assert "portraitSummary" not in request("disable")
        assert "portraitSummary" not in request("view")
        assert len(reads)==1
        def stale(engine):
            raise ValueError("stale pair")
        monkeypatch.setattr(main.unified,"read_joint",stale)
        fallback=request("enable")
        assert "portraitSummary" not in fallback and fallback["plans"][0]["refs"]==[]


def proof_headers(secret,data,action="coach"):
    payload=str(int(time.time()))+"."+uuid4().hex
    message=action+":"+sha256(data).hexdigest()+":"+payload
    proof=payload+"."+hmac.digest(secret,message.encode(),"sha256").hex()
    return {"Origin":EXTENSION_ORIGIN,"x-ahp":action,"x-ahp-proof":proof}


def test_bound_body(tmp_path,ledger):
    secret=b"k"*32
    file=tmp_path/"secret"
    file.write_bytes(secret)
    app=create_app("sqlite://",coach_store=ledger)
    app.state.view_proof=ViewProof(file)
    def headers(data):
        return proof_headers(secret,data)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        path="/api/v1/local/coach"
        data=b'{"action":"enable"}'
        h=headers(data)
        assert client.post(path,headers=h,content=b'{}').status_code==403
        assert client.post(path,headers={**h,"Origin":"https://example.org"},content=data).status_code==403
        assert client.post(path,headers=h,content=data).json()["enabled"]
        assert client.post(path,headers=h,content=data).status_code==403
        bad=b'{"action":"enable","scope":"another"}'
        assert client.post(path,headers=headers(bad),content=bad).status_code==422
