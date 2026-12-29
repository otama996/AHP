import json
import sqlite3
import pytest

import codex_sync as sync
from test_coach import ledger,send
from test_global_access import action
from test_fieldwork import user,clock


def text(body):
    return [dict(type="text",text=body)]


class Source:
    def __init__(self,root):
        self.root=root
        self.modified=1
        self.entries=[("x","userMessage",10,text("normal first")),("a","agentMessage",12,None)]
        self.owner="account"
        self.reads=0

    def threads(self):
        yield "t",str(self.root),self.modified,True,"index",self.owner

    def items(self,tid):
        self.reads+=1
        yield from self.entries


def poll(db):
    return send(db,"view")["hub"]["history"]


@pytest.mark.parametrize("body",["password: secret","Bearer abcde","sk-proj-F123456789","验证码是136000",
          "<codex_internal_context>abc","<send_user_message_question_reply>[]</send_user_message_question_reply>",
          "测试\n"+chr(96)*3+"py","-----BEGIN PRIVATE KEY-----","gh"+"p_"+"Z"*23,"银行卡号为 123456789","a"*6001])
def test_skip(body):
    assert sync.filtered(text(body)) is None


def test_mask_email_phone_path_url_and_attachments():
    line=sync.filtered(text("hello name@example.com 13812345678 https://host.tld/xyz C:\\Users\\foo\\bar"))
    assert line=="hello "+" ".join(["[已隐藏]"]*4)
    assert sync.filtered(text("test")+[dict(type="image")]) is None


def test_direct_does_not_enable_coach_or_automatic_sync(ledger,tmp_path):
    src=Source(tmp_path)
    sync.synchronize(ledger,[src],direct=True)
    state=send(ledger,"view")
    assert not state["enabled"] and not sync.due(ledger)
    assert state["hub"]["history"]["messages"]==1 and "normal first" not in str(state)
    send(ledger,"global_purge",value="delete-sync",plan=state["hub"]["tag"])
    assert "hub" not in send(ledger,"view")


def test_incremental_overlap_edit_delete_and_exclusion(user,tmp_path):
    s=Source(tmp_path)
    duplicate=Source(tmp_path)
    with pytest.raises(PermissionError):
        sync.synchronize(user,[s])
    action(user,"sync","on")
    assert sync.due(user)
    state=sync.synchronize(user,[s,duplicate])
    assert state["last"]["overlap"]==1 and state["assistant"]==state["messages"]==state["archived"]==1
    assert not duplicate.reads and not sync.due(user)
    assert sync.synchronize(user,[s])["last"]["unchanged"]==1 and s.reads==1
    s.modified=2
    s.entries=[("x","userMessage",10,text("changed")),("y","userMessage",12,text("second"))]
    result=sync.synchronize(user,[s])
    assert result["last"]["edited"]==1 and result["last"]["new"]==1
    with user.tx(readonly=True) as db:
        assert db.execute("SELECT revision FROM hub_messages WHERE body='changed'").fetchone()[0]==2
    s.modified=3
    s.entries=[("x","userMessage",10,text("api_key=EXAMPLE"))]
    assert sync.synchronize(user,[s])["last"]["removed"]==2
    action(user,"exclude",str(tmp_path))
    before=s.reads
    result=sync.synchronize(user,[s],full=True)
    assert result["last"]["excluded"]==1 and s.reads==before
    action(user,"purge","delete-sync")
    assert poll(user) is None and not sync.due(user)


def test_mid_scan_revocation_and_conflict_rollback(user,tmp_path):
    action(user,"sync","on")
    source=Source(tmp_path)
    sync.synchronize(user,[source])
    source.entries.append(("x","userMessage",10,text("conflict")))
    with pytest.raises(ValueError):
        sync.synchronize(user,[source],full=True)
    assert poll(user)["messages"]==1 and poll(user)["status"]=="failed"
    def revoke(tid):
        yield ("z","userMessage",10,text("do not commit"))
        action(user,"sync","off")
    source.items=revoke
    with pytest.raises(PermissionError):
        sync.synchronize(user,[source],full=True)
    assert poll(user)["messages"]==1
    send(user,"erase",value="erase-growth")
    with user.tx(readonly=True) as db:
        for t in ("hub_threads","hub_messages","hub_runs","hub_projects"):
            assert db.execute("SELECT count(*) FROM "+t).fetchone()[0]==0


def test_source_account_cannot_change(user,tmp_path):
    source=Source(tmp_path)
    action(user,"once")
    sync.synchronize(user,[source])
    assert not sync.due(user)
    source.owner="second owner"
    action(user,"once")
    with pytest.raises(PermissionError):
        sync.synchronize(user,[source])
    assert not sync.due(user) and poll(user)["messages"]==1


def test_page_filtering_and_loop_detection():
    def ask(method,params):
        if method=="thread/list":
            assert params["currentAccountOnly"] and params["modelProviders"]==[]
            if params["archived"]:
                return dict(data=[])
            t=dict(id="a",cwd=".",source="cli",updatedAt=1)
            return dict(data=[t,dict(t,source="subAgent"),dict(t,ephemeral=True)])
        return dict(nextCursor="again",data=[dict(item=dict(type="userMessage",id="a",content=text("hi")))])
    src=sync.AppServer(ask)
    assert len(list(src.threads()))==1
    with pytest.raises(ValueError):
        list(src.items("a"))


def test_sql_adapter_readonly_realistic_roles_and_pause(user,tmp_path):
    with sqlite3.connect(tmp_path/"state_5.sqlite") as catalog:
        catalog.execute("CREATE TABLE threads(id,cwd,source,updated_at_ms,updated_at,archived,creator_account_id,creator_user_id,attached_thread_parent_id)")
        for i,src,who in ((1,"vscode","user"),(2,"exec","user"),(3,"cli",None)):
            catalog.execute("INSERT INTO threads VALUES(?,?,?,1,1,0,'account',?,NULL)",(str(i),str(tmp_path),src,who))
    with sqlite3.connect(tmp_path/"thread_history_1.sqlite") as db:
        db.execute("CREATE TABLE thread_items(thread_id,item_id,item_type,created_at_ms,item_json)")
        for i,role in enumerate(("userMessage","agentMessage","tool")):
            db.execute("INSERT INTO thread_items VALUES('1',?,?,1,?)",(str(i),role,json.dumps(dict(content=text("test")))))
    action(user,"once")
    assert sync.due(user)
    with sync.LocalIndex(tmp_path) as src:
        with pytest.raises(sqlite3.OperationalError):
            src.db.execute("DELETE FROM threads")
        result=sync.synchronize(user,[src])
        assert result["messages"]==result["assistant"]==result["threads"]==1
    assert not sync.due(user)
    action(user,"sync","on")
    action(user,"paused","on")
    with pytest.raises(PermissionError):
        sync.synchronize(user,[Source(tmp_path)])
    send(user,"disable")
    assert not sync.due(user)


def test_appserver_catalog_guard_and_cleanup(user,tmp_path):
    catalog=Source(tmp_path)
    server=Source(tmp_path)
    source=sync.VerifiedServer(catalog,server)
    action(user,"once")
    result=sync.synchronize(user,[source])
    assert result["messages"]==1 and server.reads==1 and catalog.reads==0
    server.root=tmp_path/"different"
    with pytest.raises(ValueError):
        list(source.threads())
    action(user,"exclude",str(tmp_path/"excluded"))
    cfg=action(user,"purge","delete-sync")
    assert len(cfg["projects"])==1 and cfg["projects"][0]["excluded"]


def test_automatic_tick_detection_and_source_failure(user,monkeypatch):
    monkeypatch.setattr(sync,"local_sources",lambda:[])
    action(user,"once")
    with pytest.raises(ValueError):
        sync.synchronize(user,None)
    assert poll(user)["status"]=="failed" and not sync.due(user)
def test_rescan_keeps_timestamp_edits_with_identical_body(user,tmp_path):
    s=Source(tmp_path)
    action(user,"sync","on")
    sync.synchronize(user,[s])
    s.modified+=1
    s.entries=[("x","userMessage",100,text("normal first"))]
    assert sync.synchronize(user,[s])["last"]["edited"]==1
    with user.tx(readonly=True) as db:
        assert tuple(db.execute("SELECT revision,created FROM hub_messages").fetchone())==(2,100)
