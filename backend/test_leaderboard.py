"""Only synthetic participants and in-process or simulated HTTP."""
from hashlib import sha256
import json

from fastapi.testclient import TestClient
import pytest

import coach
import leaderboard as local
import leaderboard_server as remote
from main import create_app
from report_view import ViewProof
from test_ai_scores import export_file,import_file
from test_coach import ledger,send,proof_headers


def ranks(buckets,points):
    counts = [buckets.get(i,0) for i in range(1001)]
    return local.ranking(local.Histogram(counts=counts,mine=points))


def test_ties_percentages_and_outside_top_ten():
    assert ranks({},None)==dict(total=0,rows=[],mine=None)
    assert ranks({0:1},0)["mine"]==dict(rank=1,score=0,tied=1,top=None)
    assert ranks({1000:1,817:2,0:1},817)["mine"]==dict(rank=2,score=81.7,tied=2,top=50)
    assert ranks({0:2,1000:1},1000)["mine"]["top"]==33.34
    assert ranks({0:50000,1000:1},1000)["mine"]["top"]==0.01
    result=ranks({1000:9,800:4,700:3,0:1},0)
    assert result["total"]==17 and result["mine"]["top"]==100
    assert [r["rank"] for r in result["rows"]]==[1,10,17]
    assert ranks({0:2},None)["mine"] is None
    with pytest.raises(ValueError):
        ranks({0:1},1)


def test_shared_service_only_exposes_counts_and_own_score(tmp_path):
    db=tmp_path/"shared.db"
    a,b="a"*64,"b"*64
    headers={"Authorization":"Bearer "+a}
    other={"Authorization":"Bearer "+b}
    path=remote.PATH
    with TestClient(remote.create_app(db)) as client:
        assert client.get("/api/v1/local/score").status_code==404
        assert client.put(path,json={"points":900}).status_code==401
        assert client.delete(path).status_code==401
        for points in [-1,1001,0.5,True,None,"500"]:
            assert client.put(path,headers=headers,json=dict(points=points)).status_code==422
        assert client.put(path,headers=headers,json=dict(points=10,text="private")).status_code==422
        assert client.put(path,headers=headers,content=b" "*129).status_code==413
        assert sum(client.get(path).json()["counts"])==0
        for h,p in [(headers,900),(other,800),(headers,800)]:
            r=client.put(path,headers=h,json=dict(points=p))
            assert r.json()["mine"]==p and r.headers["Cache-Control"]=="no-store"
        assert sum(r.json()["counts"])==r.json()["counts"][800]==2
        result=client.get(path)
        assert result.json()["mine"] is None and set(result.json())=={"counts","mine"}
        assert a not in result.text and sha256(a.encode()).hexdigest() not in result.text
    assert a.encode() not in db.read_bytes()
    with TestClient(remote.create_app(db)) as client:
        for _ in range(2):
            assert client.delete(path,headers=headers).json()=={"removed":True}
        assert client.get(path,headers=headers).json()["mine"] is None
        assert client.get(path,headers=other).json()["mine"]==800
        assert sum(client.get(path).json()["counts"])==1


@pytest.mark.parametrize("server",["http://example.org","http://localhost","https://a:65536",
    "https://user@example.org","https://a/other","https://a?x=2","https://a#x","https://a\n"])
def test_only_https_origins_or_explicit_loopback(server):
    with pytest.raises(ValueError):
        local.origin(server)


def test_local_opt_in_current_score_only_and_retry(ledger,tmp_path,monkeypatch):
    calls=[]
    def exchange(*args):
        calls.append(args)
        if len(calls) in (2,5):
            raise TimeoutError()
        return None
    monkeypatch.setattr(local,"exchange",exchange)
    def run(action="status",server="",expected=None):
        return local.execute(ledger,local.Request(action=action,server=server,expected=expected))
    url="https://board.example"
    assert run()==dict(enabled=False,score=None,server="")
    assert run("publish",url,0)["error"]=="changed" and not ledger.path.exists()
    send(ledger,"enable")
    assert run("publish",url,0)["error"]=="changed"
    import_file(ledger,export_file(tmp_path/"file.json","2026-01-02",3))
    before=ledger.path.read_bytes()
    assert run()["score"]==60 and not calls
    run("view",url)
    assert calls==[(url,"view",None,None)] and ledger.path.read_bytes()==before
    assert run("publish",url,91)["error"]=="changed" and len(calls)==1
    lost=run("publish",url+"/",60)
    assert lost["error"]=="unavailable" and run()["server"]==url
    token=calls[-1][2]
    assert len(token)==64 and token not in str(lost)
    assert run("view","https://other.example")["error"]=="changed" and len(calls)==2
    run("publish",url,60)
    assert calls[1]==calls[2]==(url,"publish",token,600)
    other=coach.Ledger(ledger.path,coach.scoped("other","W","P"))
    assert not local.execute(other,local.Request(action="status"))["server"]
    send(ledger,"disable")
    assert run()["score"] is None and len(calls)==3
    run("view",url)
    assert calls[-1]==(url,"view",None,None)
    assert run("leave",url)["error"]=="unavailable" and run()["server"]==url
    assert not run("leave",url)["server"]
    assert calls[-1]==calls[-2]==(url,"leave",token,None)
    send(ledger,"enable")
    run("publish",url,60)
    assert calls[-1][2]!=token
    send(ledger,"erase",value="erase-growth")
    assert not run()["server"] and len(calls)==7


def test_signed_local_api_rejects_replay_and_injected_score(tmp_path,ledger):
    key=tmp_path/"key"
    key.write_bytes(b"x"*32)
    app=create_app("sqlite://",coach_store=ledger)
    app.state.view_proof=ViewProof(key)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        path="/api/v1/local/leaderboard"
        raw=b'{"action":"status"}'
        def headers(body):
            return proof_headers(key.read_bytes(),body,"leaderboard")
        proof=headers(raw)
        assert client.post(path,headers=proof,content=b"{}").status_code==403
        assert client.post(path,headers=proof_headers(key.read_bytes(),raw,"score"),content=raw).status_code==403
        assert client.post(path,headers={**proof,"Origin":"https://example.org"},content=raw).status_code==403
        assert client.post(path,headers=proof,content=raw).headers["Cache-Control"]=="no-store"
        assert client.post(path,headers=proof,content=raw).status_code==403
        for cmd in [dict(action="publish",score=99),dict(action="publish",server="https://a"),
                    dict(action="view",expected=80),dict(action="status",token="test")]:
            body=json.dumps(cmd).encode()
            assert client.post(path,headers=headers(body),content=body).status_code==422


def test_forget_unreachable_board_is_local_and_keeps_reviews(tmp_path,ledger,monkeypatch):
    send(ledger,"enable")
    import_file(ledger,export_file(tmp_path/"file.json","2026-01-02",3))
    server="https://unavailable.example"
    calls=[]
    def offline(*args):
        calls.append(args)
        raise OSError()
    monkeypatch.setattr(local,"exchange",offline)
    failed=local.execute(ledger,local.Request(action="publish",server=server,expected=60))
    assert failed["error"]=="unavailable" and failed["server"]==server
    result=local.execute(ledger,local.Request(action="forget",server=server))
    assert len(calls)==1 and not result["server"] and result["score"]==60
    assert not local.execute(ledger,local.Request(action="status"))["server"]
