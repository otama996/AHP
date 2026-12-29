"""M38 isolated server and receipt checks, no external requests."""
from concurrent.futures import ThreadPoolExecutor
import json
from time import monotonic

from fastapi.testclient import TestClient
import pytest

import dot_trial
from dot_trial import Trial, match


def packet(order):
    return dict(jsonrpc="2.0", id=1, method="tools/call",
                params={"name":"ahp_demo_summary","arguments":{"order":order}})


def call(t, order):
    return t.handle(json.dumps(packet(order)))


def test_catalog_and_matching(tmp_path):
    trial = Trial(tmp_path/"isolated")
    assert set(trial.orders.values()) == set("ABCD")
    with TestClient(trial.app(), base_url="http://127.0.0.1") as client:
        assert client.get("/docs").status_code==404
        assert client.post("/api/v1/local/coach").status_code==404
        def post(msg,**headers):
            return client.post("/mcp",json=msg,headers=headers)
        assert post({},host="invalid.example").status_code==400
        assert post({},origin="https://example.org").status_code==403
        init=post(dict(jsonrpc="2.0",method="initialize",id=1)).json()
        assert init["result"]["serverInfo"]["name"]=="ahp-demo"
        tool,=post(dict(jsonrpc="2.0",method="tools/list",id=2),host="demo.trycloudflare.com").json()["result"]["tools"]
        assert tool["name"]=="ahp_demo_summary" and tool["annotations"]["readOnlyHint"]
        for order,case in trial.orders.items():
            msg=packet(order)
            msg["params"]["_meta"]={"secret":"do not log"}
            response=post(msg)
            assert response.headers["cache-control"]=="no-store"
            data=json.loads(response.json()["result"]["content"][0]["text"])
            assert data["synthetic"] and data["case"]==case and data["intervention"]==(case in "BC")
            assert match(trial.log,order,data["receipt"],data["queriedAt"])
            assert not match(trial.log,order,data["receipt"],"wrong-time")
            assert not match(trial.log,order,"other",data["queriedAt"])
            assert not match(trial.log,"other",data["receipt"],data["queriedAt"])
        assert "do not log" not in trial.log.read_text()


def test_denied_and_expired(tmp_path):
    trial=Trial(tmp_path/"trial")
    order=next(iter(trial.orders))
    for msg in [packet("invalid"),packet([]),packet(None),
                dict(packet(order),params=dict(name="work_start",arguments={"order":order})),
                dict(packet(order),params=dict(name="ahp_demo_summary",arguments={"order":order,"text":"private"}))]:
        assert "error" in trial.handle(json.dumps(msg))
    no_id=packet(order)
    del no_id["id"]
    assert trial.handle(json.dumps(no_id)) is None
    trial.deadline=monotonic()
    assert "error" in call(trial,order)
    assert not trial.log.exists()


def test_bounded_distinct_and_disposable(tmp_path):
    trial=Trial(tmp_path/"one")
    order=next(iter(trial.orders))
    with ThreadPoolExecutor(5) as pool:
        replies=list(pool.map(lambda _: call(trial,order), range(dot_trial.MAX_READS+4)))
    rows=list(map(json.loads,trial.log.read_text().splitlines()))
    assert len({r["receipt"] for r in rows})==len(rows)==dot_trial.MAX_READS
    assert sum("error" in r for r in replies)==4
    with pytest.raises(FileExistsError):
        Trial(tmp_path/"one")
    assert "error" in call(Trial(tmp_path/"two"),order)


@pytest.mark.parametrize("seconds",[0,901])
def test_refuses_unbounded_lifetime(tmp_path,seconds):
    with pytest.raises(ValueError):
        Trial(tmp_path/"trial",seconds)
