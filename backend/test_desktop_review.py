"""Isolated one-shot desktop imports. No real Codex data or network."""
from dataclasses import replace
from html import escape
import json
import sqlite3

import pytest

import desktop_review as review
from test_ai_scores import view, export_file
from test_coach import ledger, send
from test_global_access import action
from test_sample_review import source


def seed(home, req, answer, *, delegation=False, prompt=None, status="completed"):
    with sqlite3.connect(home/"state_5.sqlite") as db:
        db.execute("CREATE TABLE threads(id,updated_at,attached_thread_parent_id)")
        db.execute("INSERT INTO threads VALUES ('test',?,NULL)",(req.started,))
        db.execute("ATTACH DATABASE ? AS hist",(str(home/"thread_history_1.sqlite"),))
        db.execute("""CREATE TABLE hist.thread_turns(thread_id,turn_id,started_at,status,
                   first_user_item_id,final_agent_item_id)""")
        db.execute("INSERT INTO hist.thread_turns VALUES('test','turn',?,?,'u','a')",(req.started,status))
        db.execute("CREATE TABLE hist.thread_items(thread_id,turn_id,item_id,item_type,item_json)")
        body = prompt or req.prompt
        item = (dict(type="functionCallOutput",kind="delegation",name="create_thread",namespace="codex_app",
                     output="<codex_delegation>\n<input>"+escape(body,quote=False)+"</input>\n</codex_delegation>")
                if delegation else dict(type="userMessage",content=[dict(type="text",text=body)]))
        db.execute("INSERT INTO hist.thread_items VALUES('test','turn','u',?,?)",(item["type"],json.dumps(item)))
        db.execute("INSERT INTO hist.thread_items VALUES('test','turn','a','agentMessage',?)",
                   (json.dumps(dict(text=answer)),))


def response(req):
    return dict(review=req.key,total=req.total,skipped=[],
                votes=[[i,k,"支持"] for i in range(1,req.total+1) for k in ("问题解决","抽象思维")])


def pending(req):
    inbox=review.Inbox()
    inbox.active=req
    inbox.status="waiting"
    return inbox


@pytest.mark.parametrize("delegation",[False,True])
def test_bound_final_only_once(ledger,tmp_path,delegation):
    source(ledger,tmp_path)
    req=review.prepare(ledger,tmp_path,(),False)
    assert "要求验证" not in req.prompt and "--desktop-snapshot" in req.prompt
    inbox=pending(req)
    seed(tmp_path,req,json.dumps(response(req)),delegation=delegation)
    status,answer=review.find_answer(tmp_path,req)
    assert status=="answered"
    inbox.finish(ledger,req,status,answer)
    assert inbox.status=="saved"
    inbox.finish(ledger,req,status,answer)
    state=view(ledger)
    assert state["current"]["score"]==60 and len(state["history"]["codex"]["items"])==1
    assert review.prepare(ledger,tmp_path,(),False) is None


@pytest.mark.parametrize("altered,state,expected",[(True,"completed",None),(False,"failed","interrupted"),
                                                  (False,"inProgress","reading")])
def test_matching_requires_exact_message_and_complete_turn(ledger,tmp_path,altered,state,expected):
    source(ledger,tmp_path)
    req=review.prepare(ledger,tmp_path,(),False)
    seed(tmp_path,req,json.dumps(response(req)),prompt=req.prompt+"!" if altered else req.prompt,status=state)
    match=review.find_answer(tmp_path,req)
    assert match==((expected,None) if expected else None)


@pytest.mark.parametrize("case",["expired","cancel","revoked","missing","foreign","bad","double","extra"])
def test_reject_without_writes(ledger,tmp_path,case):
    source(ledger,tmp_path)
    req=review.prepare(ledger,tmp_path,(),False)
    if case=="expired":
        req=replace(req,started=req.started-review.TTL)
    inbox=pending(req)
    data=response(req)
    if case=="cancel":
        inbox.cancel()
    if case=="revoked":
        action(ledger,"paused","on")
    if case=="missing":
        data["votes"]=data["votes"][2:]
    if case=="foreign":
        data["review"]="another"
    if case=="bad":
        data["votes"][0][1]="imaginary"
    if case=="double":
        data["skipped"]=[1]
    if case=="extra":
        data["score"]=99
    inbox.finish(ledger,req,"answered",json.dumps(data))
    assert inbox.status in ("rejected","expired","idle") and not view(ledger)["history"]


def test_export_changed_after_copy(ledger,tmp_path):
    send(ledger,"enable")
    path=tmp_path/"user's file.json"
    files=export_file(path,"2026-01-20",3)
    req=review.prepare(ledger,tmp_path,files,True)
    assert "user''s file.json" in req.prompt
    inbox=pending(req)
    export_file(path,"2026-01-20",4)
    inbox.finish(ledger,req,"answered",json.dumps(response(req)))
    assert inbox.status=="rejected" and not view(ledger)["history"]


@pytest.mark.parametrize("size,status",[(review.MAX_REPLY,"answered"),(review.MAX_REPLY+1,"oversized")])
def test_reply_budget_counts_utf8_not_json_escape_bytes(ledger,tmp_path,size,status):
    source(ledger,tmp_path)
    req=review.prepare(ledger,tmp_path,(),False)
    text="界"*(size//3)+"x"*(size%3)
    seed(tmp_path,req,text)
    phase,body=review.find_answer(tmp_path,req)
    assert phase==status and body==(text if status=="answered" else None)
    inbox=pending(req)
    inbox.finish(ledger,req,phase,body)
    assert inbox.active is None and inbox.status in ("rejected","oversized")
    assert not view(ledger)["history"]


@pytest.mark.parametrize("raw",['{"votes":[],"votes":[]}', '{"total":NaN}', '{"total":Infinity}'])
def test_ambiguous_reply_rejected(raw):
    with pytest.raises(ValueError):
        review.json_reply(raw)


def test_duplicate_final_records_are_ambiguous(ledger,tmp_path):
    send(ledger,"enable")
    files=export_file(tmp_path/"fixture.json","2026-01-20",3)
    req=review.prepare(ledger,tmp_path,files,True)
    seed(tmp_path,req,json.dumps(response(req)))
    with sqlite3.connect(tmp_path/"thread_history_1.sqlite") as db:
        db.execute("INSERT INTO thread_items SELECT * FROM thread_items WHERE item_type='agentMessage'")
    assert review.find_answer(tmp_path,req)==("rejected",None)
    assert not view(ledger)["history"]


def test_late_item_versus_oversize_envelope(ledger,tmp_path):
    send(ledger,"enable")
    files=export_file(tmp_path/"fixture.json","2026-01-20",3)
    req=review.prepare(ledger,tmp_path,files,True)
    seed(tmp_path,req,"")
    with sqlite3.connect(tmp_path/"thread_history_1.sqlite") as db:
        db.execute("DELETE FROM thread_items WHERE item_type='agentMessage'")
        db.commit()
        assert review.find_answer(tmp_path,req)==("reading",None)
        db.execute("INSERT INTO thread_items VALUES('test','turn','a','agentMessage',?)",
                   (json.dumps(dict(text="",extra="x"*review.MAX_ENVELOPE)),))
    assert review.find_answer(tmp_path,req)==("oversized",None)
