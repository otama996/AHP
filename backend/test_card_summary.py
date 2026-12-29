"""Profile card tests use temporary ledgers and fictional Codex conversations."""
import json
from dataclasses import replace

import pytest

import card_summary
import context_access
import desktop_review
import main
from test_coach import ledger
from test_context import approved, ref, request
from test_context_mcp import grant, read
from test_desktop_host import call
from test_desktop_review import seed


def test_card_patch_is_atomic_and_preserves_old_records(ledger):
    legacy=approved(ledger,kind="stack",project="",text="Python")
    scoped=approved(ledger,kind="stack",project="Other",text="Rust")
    token=grant(ledger,legacy)["token"]
    changes=[dict(kind=kind,text="New "+kind) for kind in ("profile","preference","collaboration","stack")]
    assert request(ledger,"card",changes=changes)=={"error":"stale"}
    assert len(request(ledger,"view")["items"])==2
    changes[-1]["previous"]=ref(legacy)
    items=request(ledger,"card",changes=changes)["items"]
    assert len(items)==5 and scoped in items and sum(i["approved"] for i in items)==1
    assert not read(ledger,token,"stack")["entries"]
    changed=next(i for i in items if i["id"]==legacy["id"])
    versions=request(ledger,"history",**ref(changed))["versions"]
    assert versions[:2]==[changed,legacy] and versions[2]["rev"]==1 and not versions[2]["approved"]
    assert request(ledger,"card",changes=changes)=={"error":"stale"}
    with pytest.raises(ValueError):
        request(ledger,"card",changes=[dict(kind="memory",text="Test")])


def test_pending_github_import_never_displaces_manual_profile(ledger):
    original=approved(ledger,kind="profile",project="",text="Local")
    imported=request(ledger,"add",note=dict(kind="profile",source="GitHub · abc",text="Other"))["items"][0]
    assert not imported["approved"]
    changes=[dict(kind="profile",text="Updated",previous=ref(original))]
    items=request(ledger,"card",changes=changes)["items"]
    assert imported in items and len(items)==2 and items[0]["note"]["text"]=="Updated"


def answer(key):
    return dict(card=key,memory=["Reuse the base assets"],habits=[dict(project="Garden",text="Test each seed")])


def test_manual_import_and_mcp(ledger):
    prompt=request(ledger,"summary_prompt",english=True)["prompt"]
    assert not ledger.path.exists()
    payload=answer(prompt.split()[1])
    def save(**kwargs):
        return request(ledger,"summary",reply=json.dumps(payload|kwargs))
    for invalid in (dict(profile="fake"),dict(memory=["one\ntwo"]),dict(memory=["x"]*4),
                    dict(habits=[dict(project=" ",text="x")]),dict(habits=[dict(project="X",text="x",approved=True)])):
        assert save(**invalid)=={"error":"invalid"}
    assert save(memory=[],habits=[])=={"status":"empty"}
    assert request(ledger,"view")=={"items":[]}
    assert save()=={"status":"saved"}
    assert save()=={"status":"duplicate"}
    items=request(ledger,"view")["items"]
    assert len(items)==2 and not any(i["approved"] for i in items)
    assert grant(ledger,*items)=={"error":"stale"}
    for i in items:
        request(ledger,"approve",**ref(i))
    token=grant(ledger,*request(ledger,"view")["items"],propose=True)["token"]
    assert read(ledger,token,"habit")["entries"]==[dict(kind="habit",**payload["habits"][0])]
    assert read(ledger,token,"memory")["entries"][0]["project"]==""
    for kind in ("profile","collaboration","preference","stack","habit"):
        assert context_access.call(ledger,token,"propose",dict(kind=kind,text="x")) is None
    assert context_access.call(ledger,token,"propose",dict(kind="habit",project="Demo",text="test"))["received"]


@pytest.mark.parametrize("case",["ok","mismatch","expired","cancel","clear"])
def test_desktop_match_and_cancel(tmp_path,ledger,case,monkeypatch):
    app=main.create_app("sqlite://",coach_store=ledger)
    monkeypatch.setattr(card_summary.Inbox,"watch",lambda *args:None)
    start=call(app,"card-summary",action="begin",english=False)["data"]
    inbox=app.state.card_inbox
    req=inbox.active
    assert start["prompt"]==req.prompt and "AHP-CARD" in req.prompt
    if case=="expired":
        req=inbox.active=replace(req,started=req.started-desktop_review.TTL)
    if case=="cancel":
        call(app,"card-summary",action="cancel")
    if case=="clear":
        call(app,"context",action="clear",confirm="clear-context")
    payload=answer("a"*32 if case=="mismatch" else req.key)
    seed(tmp_path,req,"\x60\x60\x60json\n"+json.dumps(payload)+"\n\x60\x60\x60")
    inbox.finish(ledger,req,*desktop_review.find_answer(tmp_path,req))
    items=request(ledger,"view")["items"]
    if case=="ok":
        assert inbox.status=="saved" and len(items)==2
        assert all(not i["approved"] and i["note"]["source"]=="AI · Codex" for i in items)
    else:
        assert not items and inbox.status in ("invalid","expired","idle")
