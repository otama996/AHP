"""Only temporary local ledgers and synthetic grant tokens."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import coach
import context_access as access
from context_mcp import Session
from test_coach import ledger
from test_context import approved, ref, request


def grant(ledger,*items,propose=False):
    return request(ledger,"grant",label="Test client",hours=1,propose=propose,selected=list(map(ref,items)))


def read(store,token,kind="decision"):
    return access.call(store,token,"read",{"kind":kind})


def test_scope_minimization_version_revoke_and_audit(ledger):
    assert request(ledger,"connections")=={"grants":[],"audit":[]} and not ledger.path.exists()
    decision=approved(ledger)
    approved(ledger,text="Unselected")
    data=grant(ledger,decision)
    token=data["token"]
    assert token.encode() not in ledger.path.read_bytes()
    assert read(ledger,token)=={"entries":[dict(kind="decision",project="Demo",text="Use a paper prototype")]}
    assert not read(ledger,token,"profile")["entries"]
    assert read(ledger,"a"*64) is None
    assert read(coach.Ledger(ledger.path,"other"),token) is None
    assert access.call(ledger,token,"propose",{"kind":"lesson","text":"secret"}) is None
    assert access.call(ledger,token,"read",{"kind":"decision","scope":"other"}) is None
    request(ledger,"edit",**ref(decision),note=decision["note"]|{"text":"Edited"})
    assert not read(ledger,token)["entries"]
    info=request(ledger,"connections")
    assert token not in str(info) and "secret" not in str(info) and "Edited" not in str(info)
    assert any(row["result"]=="denied" for row in info["audit"])
    assert not request(ledger,"revoke",id=info["grants"][0]["id"])["grants"]
    assert read(ledger,token) is None
    assert not request(ledger,"clear",confirm="clear-context")["items"]
    assert request(ledger,"connections")=={"grants":[],"audit":[]}


def test_proposal_pending_quota_and_deletion(ledger):
    item=approved(ledger)
    token=grant(ledger,item,propose=True)["token"]
    def send(**kw):
        return access.call(ledger,token,"propose",kw)
    assert send(kind="profile",text="forbidden") is None
    assert send(kind="decision",text="no",approved=True) is None
    assert send(kind="decision",text="review me")=={"received":True,"approved":False}
    pending=request(ledger,"view")["items"][0]
    assert not pending["approved"] and pending["note"]["source"]=="MCP · Test client"
    assert grant(ledger,pending)=={"error":"stale"}
    assert "review me" not in str(read(ledger,token))
    request(ledger,"approve",**ref(pending))
    assert "review me" not in str(read(ledger,token))
    request(ledger,"delete",**ref(item))
    assert not read(ledger,token)["entries"]
    for i in range(7):
        assert send(kind="lesson",text=f"sample {i}")["received"]
    assert send(kind="lesson",text="over limit") is None


def test_expiry_and_bounded_history(ledger,monkeypatch):
    token=grant(ledger,approved(ledger))["token"]
    for _ in range(103):
        read(ledger,token)
    info=request(ledger,"connections")
    assert len(info["audit"])==100
    from types import SimpleNamespace
    monkeypatch.setattr(access,"time",SimpleNamespace(time=lambda:info["grants"][0]["expires"]))
    assert read(ledger,token) is None


def rpc(method,rid=1,**params):
    raw=dict(jsonrpc="2.0",method=method,params=params)
    if rid is not None:
        raw["id"]=rid
    return raw


def test_stdio_real_entry_handshake_and_live_revoke(tmp_path):
    backend=Path(__file__).resolve().parent
    entry=tmp_path/"backend/context_mcp.py"
    entry.parent.mkdir()
    shutil.copyfile(backend/"context_mcp.py",entry)
    store=coach.local_store(tmp_path)
    note=approved(store,kind="preference",text="Small sample")
    g=grant(store,note,propose=True)
    env=dict(os.environ,HOME=str(tmp_path),PYTHONPATH=str(backend),AHP_MCP_TOKEN=g["token"])
    lines=[
        rpc("tools/list"),rpc("initialize",protocolVersion="2025-11-25"),
        rpc("notifications/initialized",None),rpc("tools/list",2),
        rpc("tools/call",3,name="ahp_read",arguments={"kind":"preference"}),
        rpc("tools/call",4,name="ahp_propose",arguments={"kind":"lesson","text":"Fixture"}),
        rpc("tools/call",5,name="ahp_delete",arguments={}),
    ]
    p=subprocess.run([sys.executable,"-B",str(entry)],env=env,timeout=12,capture_output=True,
                     input=b"invalid\n"+b"".join(json.dumps(line).encode()+b"\n" for line in lines))
    assert p.returncode==0 and not p.stderr and g["token"].encode() not in p.stdout
    results=list(map(json.loads,p.stdout.splitlines()))
    assert len(results)==7 and results[0]["error"]["code"]==-32700 and "error" in results[1]
    assert results[2]["result"]["serverInfo"]["name"]=="ahp-local-context"
    assert [v["name"] for v in results[3]["result"]["tools"]]==["ahp_read","ahp_propose"]
    assert "Small sample" in str(results[4]) and "Example ticket" not in str(results[4])
    assert "received" in str(results[5]) and "error" in results[6]
    session=Session(store,g["token"])
    session.rpc(rpc("initialize"))
    session.rpc(rpc("notifications/initialized",None))
    request(store,"revoke",id=g["grants"][0]["id"])
    assert "error" in session.rpc(lines[4])


def test_read_only_discovery_and_invalid_grants(ledger):
    item=approved(ledger)
    token=grant(ledger,item)["token"]
    session=Session(ledger,token)
    session.rpc(rpc("initialize"))
    session.rpc(rpc("notifications/initialized",None))
    assert [t["name"] for t in session.rpc(rpc("tools/list"))["result"]["tools"]]==["ahp_read"]
    for change in [dict(hours=0),dict(hours=169),dict(label="x\ny"),dict(propose="yes"),dict(selected=[])]:
        with pytest.raises(ValueError):
            request(ledger,"grant",**(dict(label="Fixture",hours=1,selected=[ref(item)])|change))


def test_clearing_scope_does_not_recreate_audit_on_rejected_calls(ledger):
    token=grant(ledger,approved(ledger),propose=True)["token"]
    request(ledger,"clear",confirm="clear-context")
    assert read(ledger,token) is None
    assert access.call(ledger,token,"propose",{"kind":"lesson","text":"unwanted"}) is None
    assert request(ledger,"connections")=={"grants":[],"audit":[]}
    assert request(ledger,"view")=={"items":[]}
