"""Only synthetic D73 data. Test the local control and separate external transports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import shutil
import subprocess
import sys
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import dot_demo
import dot_mcp
from main import create_app
from report_view import ViewProof
from coach import Command
from test_coach import ledger, proof_headers

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)


def command(action, **fields):
    return Command(action=action, nonce=uuid4().hex, **fields)


@pytest.fixture
def trial(tmp_path):
    def run(op, code="", value="", at=0):
        return dot_demo.control(tmp_path/"dot-demo.db",
            command("dot_"+op, task=code, value=value), lambda: (NOW+timedelta(seconds=at)).isoformat())
    return run


def message(code):
    return dict(jsonrpc="2.0", id=1, method="tools/call",
                params=dict(name="ahp_demo_summary", arguments=dict(code=code)))


@pytest.mark.parametrize("sample,reason", [("A","sparse"), ("B","high"), ("C","high"), ("D","stable")])
def test_threshold_and_exact_deadline(trial, sample, reason):
    item = trial("start", value=sample)
    assert item["reason"] == reason
    assert not trial("status", at=119)["fallback"]
    due = trial("status", at=120)
    assert bool(due["fallback"]) == (reason == "high")
    assert due["seconds"] == 0
    assert trial("status", at=121)["fallback"] == due["fallback"]
    assert trial("status", at=600)["state"] == "expired"
    with pytest.raises(ValueError):
        trial("simulate", item["code"], at=600)


@pytest.mark.parametrize("at", [119,120,145])
def test_lookup_does_not_suppress_fallback_and_match_closes_trial(trial, at):
    code = trial("start", value="C")["code"]
    receipt = trial("simulate", code, at=5)["simulatedReceipt"]
    pending = trial("status", at=at)
    assert receipt not in json.dumps(pending)
    assert bool(pending["fallback"]) == (at >= 120)
    with pytest.raises(ValueError):
        trial("match", code, "bad", at=at)
    final = trial("match", code, receipt, at=at)
    assert final["state"] == "matched" and final["source"] == "simulation"
    assert bool(trial("status", at=600)["fallback"]) == (at >= 120)
    with pytest.raises(ValueError):
        trial("match", code, receipt, at=at)
    with pytest.raises(ValueError):
        trial("simulate", code, at=at)


def test_single_slot_revoke_and_replay(trial):
    code = trial("start", value="A")["code"]
    receipt = trial("simulate", code)["simulatedReceipt"]
    with pytest.raises(ValueError):
        trial("start", value="B")
    assert trial("clear", code) == {"state":"idle"}
    other = trial("start", value="B")["code"]
    for args in [("clear",code),("simulate",code),("match",other,receipt)]:
        with pytest.raises(ValueError):
            trial(*args)
    assert not trial("status")["calls"]


def test_concurrent_attempts_bounded_and_unique(trial):
    code = trial("start", value="B")["code"]
    def call(_):
        try:
            return trial("simulate",code)["simulatedReceipt"]
        except ValueError:
            return None
    with ThreadPoolExecutor(5) as group:
        receipts = list(group.map(call, range(dot_demo.MAX_CALLS+3)))
    assert receipts.count(None)==3
    assert len(set(receipts)-{None})==len(trial("status")["calls"])==dot_demo.MAX_CALLS


def test_signed_control_and_http_client(tmp_path,ledger):
    db = tmp_path/"dot-demo.db"
    secret = b"x"*32
    (tmp_path/"secret").write_bytes(secret)
    app = create_app("sqlite://",coach_store=ledger)
    app.state.view_proof = ViewProof(tmp_path/"secret")
    with TestClient(app,base_url="http://127.0.0.1") as local, TestClient(
            dot_mcp.create_server(db),base_url="http://127.0.0.1") as remote:
        route="/api/v1/local/coach"
        def ui(op, status=200, **fields):
            data=command("dot_"+op,**fields).model_dump_json().encode()
            r=local.post(route,headers=proof_headers(secret,data),content=data)
            assert r.status_code==status
            return r.json()
        assert local.post(route,json={"action":"dot_start","value":"A"}).status_code==403
        assert ui("status")=={"state":"idle"} and not db.exists()
        ui("start",409,value="private")
        assert not db.exists()
        code=ui("start",value="B")["code"]
        assert remote.post(route).status_code==404
        assert local.post("/mcp").status_code==404
        assert remote.get("/mcp").status_code==405
        def post(payload,**headers):
            return remote.post("/mcp",json=payload,headers=headers)
        assert post(message(code),origin="https://example.org").status_code==403
        assert post(message(code),host="invalid").status_code==400
        assert post(message(code),**{"MCP-Protocol-Version":"invalid"}).status_code==400
        assert post("x"*9000).status_code==413
        assert post(dict(jsonrpc="2.0",method="notifications/initialized")).status_code==202
        assert post(message("0"*32)).json()["result"]["isError"]
        bad=message(code)
        bad["params"]["arguments"]["text"]="private"
        assert post(bad).json()["error"]["code"]==-32602
        bad["params"]=dict(name="work_start",arguments=dict(code=code))
        assert post(bad).json()["error"]["code"]==-32602
        assert not ui("status")["calls"]
        result=post(message(code))
        assert result.headers["cache-control"]=="no-store"
        assert code not in result.text
        data=json.loads(result.json()["result"]["content"][0]["text"])
        assert set(data)=={"case","samples","reworked","synthetic","reason","intervention","receipt","queriedAt"}
        assert data["case"]=="B" and data["intervention"]
        assert data["receipt"] not in json.dumps(ui("status"))
        assert ui("match",task=code,value=data["receipt"])["source"]=="mcp"
        assert post(message(code)).json()["result"]["isError"]
        ui("clear",task=code)
        assert post(message(code)).json()["result"]["isError"]
        assert not ledger.path.exists()


def test_stdio_in_disposable_copy(tmp_path):
    backend=tmp_path/"backend"
    backend.mkdir()
    for script in (dot_mcp, dot_demo):
        shutil.copy(script.__file__,backend)
    path=tmp_path/"data"/"dot-demo.db"
    code=dot_demo.control(path,command("dot_start",value="C"),lambda:datetime.now(timezone.utc).isoformat())["code"]
    packets=[dict(jsonrpc="2.0",id=1,method="initialize"),
             dict(jsonrpc="2.0",method="notifications/initialized"),
             dict(jsonrpc="2.0",id=2,method="tools/list"), message(code)]
    output=subprocess.run([sys.executable,"dot_mcp.py"],cwd=backend,check=True,timeout=20,
        text=True,capture_output=True,input="".join(json.dumps(m)+"\n" for m in packets))
    init,listing,reply=[json.loads(line)["result"] for line in output.stdout.splitlines()]
    assert init["serverInfo"]["name"]=="ahp-demo"
    assert [t["name"] for t in listing["tools"]]==["ahp_demo_summary"]
    assert json.loads(reply["content"][0]["text"])["samples"]==6
