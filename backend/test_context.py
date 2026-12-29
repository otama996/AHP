"""Synthetic context only. Nothing reads machine accounts or chat history."""
import json

from fastapi.testclient import TestClient
import pytest

import coach
import context_store as context
import main
from report_view import ViewProof
from test_coach import ledger, proof_headers, send
from test_desktop_host import call


def request(store, action, **fields):
    return context.execute(store, json.dumps(dict(action=action, **fields)))


def ref(item):
    return dict(id=item["id"],rev=item["rev"])


NOTE = dict(kind="decision",project="Demo",text="Use a paper prototype",source="Test",evidence="Example ticket")


def approved(store, **fields):
    item=request(store,"add",note=NOTE|fields)["items"][0]
    return request(store,"approve",**ref(item))["items"][0]


def test_versions_approval_dedup_scope_and_delete(ledger):
    assert request(ledger,"view")=={"items":[]} and not ledger.path.exists()
    item=approved(ledger)
    assert item["approved"] and item["rev"]==2 and not ledger.enabled()
    assert request(ledger,"add",note=NOTE|{"text":"  USE a  paper prototype "})=={"error":"duplicate"}
    other=coach.Ledger(ledger.path,"other")
    assert request(other,"view")=={"items":[]}
    assert request(other,"delete",**ref(item))=={"error":"stale"}
    next_item=request(ledger,"edit",**ref(item),note=NOTE|{"text":"Use a card"})["items"][0]
    assert not next_item["approved"] and next_item["rev"]==3
    assert request(ledger,"approve",**ref(item))=={"error":"stale"}
    versions=request(ledger,"history",**ref(next_item))["versions"]
    assert [v["rev"] for v in versions]==[3,2,1]
    assert versions[1]["note"]==NOTE
    assert request(ledger,"delete",**ref(next_item))=={"items":[]}
    with ledger.tx(readonly=True) as db:
        assert not db.execute("SELECT * FROM context_history_v1").fetchall()


def test_additive_migration_and_erase(ledger):
    send(ledger,"enable")
    with ledger.tx(readonly=True) as db:
        assert not context.exists(db,"context_items_v1")
    assert not request(ledger,"view")["items"]
    item=approved(ledger)
    assert not request(ledger,"unapprove",**ref(item))["items"][0]["approved"]
    other=coach.Ledger(ledger.path,"other")
    approved(other)
    send(ledger,"erase",value="erase-growth")
    assert not request(ledger,"view")["items"]
    assert len(request(other,"view")["items"])==1
    assert request(other,"clear",confirm="clear-context")=={"items":[]}
    with ledger.tx(readonly=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0]==1


@pytest.mark.parametrize("change",[dict(text=" "), dict(text="x\ny"), dict(text="x"*501),
                                    dict(score=25),dict(kind="personality"),dict(approved=True),dict(source="")])
def test_invalid_notes_never_open_database(ledger,change):
    with pytest.raises(ValueError):
        request(ledger,"add",note=NOTE|change)
    assert not ledger.path.exists()


def test_signed_api_and_private_pipe(tmp_path,ledger):
    app=main.create_app("sqlite://",coach_store=ledger)
    key=tmp_path/"key"
    key.write_bytes(b"t"*32)
    app.state.view_proof=ViewProof(key)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        raw=json.dumps(dict(action="add",note=NOTE)).encode()
        path="/api/v1/local/context"
        headers=proof_headers(key.read_bytes(),raw,"context")
        assert client.post(path,content=raw).status_code==403
        assert client.get(path).status_code==405
        assert client.post(path,headers=headers|{"Origin":"https://example.org"},content=raw).status_code==403
        assert client.post(path,headers=headers,content=b"x"*4097).status_code==413
        assert not ledger.path.exists()
        response=client.post(path,headers=headers,content=raw)
        assert response.headers["cache-control"]=="no-store" and response.json()["items"][0]["note"]==NOTE
        assert client.post(path,headers=headers,content=raw).status_code==403
        assert call(app,"context",action="view")["data"]==response.json()
        assert call(app,"context",action="clear",confirm="wrong")=={"status":422}


@pytest.mark.parametrize("mode,name",[("json","AHP-identity.json"),("markdown","AHP-identity.md"),
                                      ("chatgpt","AHP-ChatGPT.md"),*((f,f) for f in ("AGENTS.md","CLAUDE.md","GEMINI.md"))])
def test_preview_release_and_reject_retired_simulation(ledger, mode, name):
    text="Fixture <button> ```"
    item=approved(ledger,kind="profile",text=text)
    pending=request(ledger,"add",note=NOTE)["items"][0]
    assert request(ledger,"preview",format=mode,selected=[ref(pending)])=={"error":"stale"}
    fields=dict(format=mode,selected=[ref(item)])
    data=request(ledger,"preview",**fields)
    assert data["name"]==name and "Fixture" in data["text"]
    for private in [NOTE["evidence"],NOTE["source"],item["id"],"source","evidence",NOTE["text"]]:
        assert private not in data["text"]
    if mode=="json":
        assert json.loads(data["text"])=={"schema":"ahp.identity.v1","entries":[dict(kind="profile",text=text,project="Demo")]}
    else:
        assert "<button>" not in data["text"] and data["text"].count("```")==2
    assert request(ledger,"export",reviewed="0"*64,**fields)=={"error":"stale"}
    fields["reviewed"]=data["digest"]
    assert request(ledger,"export",**fields)==data
    with pytest.raises(ValueError):
        request(ledger,"simulate",**fields)
    with pytest.raises(ValueError):
        request(ledger,"preview",format=mode,selected=[ref(item)]*2)
    request(ledger,"unapprove",**ref(item))
    assert request(ledger,"export",**fields)=={"error":"stale"}


def test_concurrent_writers_cannot_replace_a_reviewed_version(ledger):
    from concurrent.futures import ThreadPoolExecutor
    item=approved(ledger)
    def edit(n):
        return request(ledger,"edit",**ref(item),note=NOTE|{"text":f"Version {n}"})
    with ThreadPoolExecutor(max_workers=2) as workers:
        results=list(workers.map(edit,[1,2]))
    assert sum("items" in result for result in results)==1
    assert {"error":"stale"} in results
    current=request(ledger,"view")["items"][0]
    assert current["rev"]==3 and not current["approved"]


def test_reviewed_export_is_invalidated_by_delete_or_scope_change(ledger):
    first=approved(ledger,kind="goal",text="Test project")
    second=approved(ledger,kind="stack",text="TypeScript")
    params=dict(selected=[ref(first),ref(second)],format="markdown")
    params["reviewed"]=request(ledger,"preview",**params)["digest"]
    assert request(coach.Ledger(ledger.path,"elsewhere"),"export",**params)=={"error":"stale"}
    request(ledger,"delete",**ref(first))
    assert request(ledger,"export",**params)=={"error":"stale"}
