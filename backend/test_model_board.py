"""Only generated labels and a disposable database. No remote writes."""
import json

from fastapi.testclient import TestClient

import leaderboard
import leaderboard_server as remote
import model_board
import model_review
from test_coach import ledger,send
from test_model_stats import history,decision


def test_model_opt_in_and_withdrawal(history,monkeypatch):
    store,_ = history
    model_review.publish(store,decision(store))
    with store.tx() as db:
        db.execute("UPDATE model_turns SET model='gpt-5.4' WHERE model='A'")
    calls=[]
    def exchange(*args,**kwargs):
        calls.append((args,kwargs))
        return {"rows":[]}
    monkeypatch.setattr(leaderboard,"exchange",exchange)
    def call(action="status", server="", expected=None):
        cmd=leaderboard.parse(json.dumps(dict(kind="models",action=action,server=server,expected=expected)))
        return leaderboard.execute(store,cmd)
    server="https://example.org"
    original=call()
    assert original["skipped"]==1 and original["preview"]==[
        dict(model="gpt-5.4",first=3,solved=1,checked=2,errors=1,timed=2,ms=3000)]
    assert not calls
    assert call("publish",server,"a"*64)["error"]=="changed" and not calls
    call("view",server)
    assert calls[-1][0][2] is None
    data=call("publish",server,original["expected"])
    assert data["server"]==server
    args,options=calls[-1]
    assert args[3]==original["preview"] and args[2] not in str(data) and options=={"models":True}
    assert not leaderboard.execute(store,leaderboard.Request(action="status"))["server"]
    assert call("leave","https://other.example")["error"]=="changed" and len(calls)==2
    send(store,"disable")
    assert not call()["preview"]
    assert not call("leave",server)["server"] and calls[-1][0][2]==args[2]
    send(store,"enable")
    call("publish",server,original["expected"])
    send(store,"erase",value="erase-growth")
    assert not call()["server"]


def test_public_model_aggregates_and_limits(tmp_path):
    db=tmp_path/"public.db"
    a,b=({"Authorization":"Bearer "+key*64} for key in "ab")
    path=remote.MODEL_PATH
    row=dict(model="gpt-6",first=20,solved=18,checked=21,errors=2,timed=21,ms=567000)
    with TestClient(remote.create_app(db)) as client:
        assert client.put(path,json={"rows":[row]}).status_code==401
        assert client.put(path,headers=a,content=b"{}").status_code==415
        assert client.put(path,headers=a,content=b" "*4097).status_code==413
        for bad in [dict(first=True),dict(extra="private"),dict(solved=21),dict(errors=4),
                    dict(checked=10001),dict(timed=0),dict(model="private-alias")]:
            assert client.put(path,headers=a,json={"rows":[row|bad]}).status_code==422
        for h in (a,a,b):
            assert client.put(path,headers=h,json={"rows":[row]}).status_code==200
        data=model_board.Board.model_validate_json(client.get(path).content)
        assert data.rows[0].contributors==2 and data.rows[0].solved==36
        assert client.delete(path,headers=a).status_code==200
        assert client.get(path).json()=={"rows":[dict(row,contributors=1)]}
        assert client.delete(path,headers=b).status_code==200
        assert client.get(path).json()=={"rows":[]}
        for _ in range(30):
            limited=client.delete(path,headers=b)
        assert limited.status_code==429 and limited.headers["retry-after"]=="60"
        assert client.get(path).status_code==200

def test_untrusted_totals_and_rate_window(tmp_path, monkeypatch):
    import pytest
    row = dict(model="gpt-6", first=1, solved=1, checked=1, errors=0, timed=0, ms=0, contributors=1)
    for rows in [[row, row], [row | {"contributors": 3}], [row | {"first": 10001}],
                 [row | {"text": "excluded"}], [row | {"timed": -1}]]:
        with pytest.raises(ValueError):
            model_board.Board(rows=rows)

    from types import SimpleNamespace
    ticks = [4]
    monkeypatch.setattr(remote, "time", SimpleNamespace(monotonic=lambda: ticks[0]))
    with TestClient(remote.create_app(tmp_path/"limits.db")) as client:
        for i in range(120):
            assert client.get(remote.MODEL_PATH, headers={"X-Forwarded-For": f"192.0.2.{i}"}).status_code == 200
        blocked = client.get(remote.MODEL_PATH)
        assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"
        assert blocked.headers["Cache-Control"] == "no-store"
        assert client.delete(remote.MODEL_PATH).status_code == 401
        ticks[0] += 60
        assert client.get(remote.MODEL_PATH).status_code == 200
        auth = {"Authorization":"Bearer "+"b"*64}
        assert client.put(remote.MODEL_PATH, headers=auth | {"Content-Encoding":"gzip"},json={}).status_code == 415
        assert client.put(remote.MODEL_PATH, headers=auth | {"Content-Length":"2"},json={"rows":[]}).status_code == 400
        assert client.request("DELETE",remote.MODEL_PATH,headers=auth,content=b"x").status_code == 400
        assert client.get(remote.MODEL_PATH+"?unexpected=1").status_code == 400


def test_model_uncertain_delivery_retains_one_credential(history,monkeypatch):
    store,_ = history
    model_review.publish(store,decision(store))
    with store.tx() as db:
        db.execute("UPDATE model_turns SET model='gpt-5.4' WHERE model='A'")
    tokens = []
    def limited(server,action,token,rows,**options):
        tokens.append(token)
        raise leaderboard.RateLimited()
    monkeypatch.setattr(leaderboard,"exchange",limited)
    def call(action,**kwargs):
        return leaderboard.execute(store,model_board.Request(kind="models",action=action,**kwargs))
    server = "https://example.org"
    expected = call("status")["expected"]
    for _ in range(2):
        assert call("publish",server=server,expected=expected)["error"] == "limited"
    assert call("view",server=server)["error"] == "limited"
    assert call("leave",server=server)["error"] == "limited"
    assert tokens[0] and tokens == [tokens[0],tokens[0],None,tokens[0]]
    assert call("status")["server"] == server
    assert not call("forget",server=server)["server"] and len(tokens)==4
