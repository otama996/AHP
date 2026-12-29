"""Regression tests for copied text, scoring, safe paging and sync recovery."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import ai_scores as ai
import coach
import codex_sync as sync
import desktop_review as desk
import leaderboard
import sample_review as review
from test_ai_scores import view
from test_coach import ledger, send
from test_codex_sync import Source, text
from test_desktop_review import pending, seed
from test_global_access import action

BODY = "我把问题按共同原因分组，再逐项验证结论"


class Batch(Source):
    def __init__(self, root, lines):
        super().__init__(root)
        self.lines = lines

    def threads(self):
        for i in range(len(self.lines)):
            yield str(i), str(self.root), self.modified, False, "index", self.owner

    def items(self, tid):
        yield "first", "userMessage", 1750000000000 + int(tid), text(self.lines[int(tid)])


def file(path, lines, prefix=""):
    chats = [dict(id=prefix+str(i), mapping={"q":dict(message=dict(id=str(i),
             author=dict(role="user"), create_time=1750000000+i,
             content=dict(content_type="text", parts=[body])))}) for i,body in enumerate(lines)]
    path.write_text(json.dumps(chats,ensure_ascii=False),encoding="utf8")
    return [path]


def submit(store, batch, files=()):
    votes = [[i,k,"支持"] for i,_,_ in batch["items"] for k in ("问题解决","抽象思维")]
    return review.publish(store,dict(total=batch["total"],snapshot=batch["snapshot"],votes=votes),
                          coach.now(),files)


@pytest.mark.parametrize("use_file",[False,True])
def test_copies_cannot_score_or_join(ledger,tmp_path,use_file):
    send(ledger,"enable")
    lines = [BODY, BODY+"。", "我把问题 按共同原因分组，再逐项验证结论"]*34
    if use_file:
        files = file(tmp_path/"c.json",lines)
    else:
        action(ledger,"sync","on")
        sync.synchronize(ledger,[Batch(tmp_path,lines)])
        files = ()
    batch = review.preview(ledger,files)
    assert batch["total"]==1
    assert submit(ledger,batch,files)["score"] is None
    copied = file(tmp_path/"copy.json",[BODY]*5,"other")
    assert review.preview(ledger,copied)["total"]==0
    assert leaderboard.execute(ledger,leaderboard.Request(action="status"))["score"] is None
    assert BODY.encode() not in ledger.path.read_bytes() or not use_file


def test_positive_evidence_across_gate():
    base = {("review",i):("",{"d":[[("问题解决","支持"),("抽象思维","支持")]]}) for i in range(8)}
    groups = [base["review",i][1]["d"][0] for i in range(3)]
    for g in groups[:2]:
        g.append(("决策风格","支持"))
    before = ai.summarize(base)
    groups[2].append(("尽责性相关行为","支持"))
    after = ai.summarize(base)
    assert before["dimensions"]["人格与心理"]["score"] is None
    assert after["dimensions"]["人格与心理"]["score"] is not None
    assert after["score"]==before["score"]==80
    assert ai.describe(after,before)["delta"] is None


@pytest.mark.parametrize("use_file",[False,True])
def test_paging_and_atomic_retry(ledger,tmp_path,use_file):
    send(ledger,"enable")
    lines = [BODY+str(i) for i in range(231)]
    files = file(tmp_path/"cases.json",lines) if use_file else ()
    if not files:
        action(ledger,"sync","on")
        sync.synchronize(ledger,[Batch(tmp_path,lines)])
    seen = []
    for _ in range(8):
        b = review.preview(ledger,files)
        if not b["total"]:
            break
        assert b["total"]<=96
        assert b.get("more",False)==(len(seen)+b["total"]<len(lines))
        req = desk.prepare(ledger,tmp_path,files,False)
        worst = [[i,k,d] for i,_,_ in b["items"] for k in review.INDICATORS for d in ("支持","反例")]
        worst.extend([i,k,"支持"] for i,_,_ in b["items"] for k in review.GROWTH_TAGS)
        assert len(json.dumps(dict(review=req.key,total=req.total,votes=worst,skipped=[])).encode()) < desk.MAX_REPLY
        inbox = pending(req)
        inbox.finish(ledger,req,"answered","{}")
        assert inbox.status=="rejected" and review.preview(ledger,files)==b
        submit(ledger,b,files)
        with pytest.raises(ValueError):
            submit(ledger,b,files)
        seen.extend(t for _,_,t in b["items"])
    assert sorted(seen)==sorted(lines)
    assert view(ledger)["current"]["sample"]==len(lines)
    assert review.preview(ledger,files)["total"]==0


def test_oversize_ends_wait(ledger,tmp_path):
    send(ledger,"enable")
    files = file(tmp_path/"c.json",[BODY])
    req = desk.prepare(ledger,tmp_path,files,False)
    seed(tmp_path,req,"x"*(desk.MAX_REPLY+1))
    assert desk.find_answer(tmp_path,req)==("oversized",None)
    assert not view(ledger)["history"]


def test_sync_lock_lives_only_with_owner(ledger,tmp_path):
    send(ledger,"enable")
    action(ledger,"sync","on")
    src = Source(tmp_path)
    sync.synchronize(ledger,[src])
    code = """
import os,sys
from pathlib import Path
import coach,codex_sync as sync
from test_codex_sync import Source
s=coach.Ledger(Path(sys.argv[1]),sys.argv[2])
src=Source(s.path.parent)
src.modified=2
src.entries=[]
commit=sync.commit
def die(*args):
    commit(*args)
    os._exit(71)
sync.commit=die
sync.synchronize(s,[src])
"""
    assert subprocess.run([sys.executable,"-c",code,str(ledger.path),ledger.scope],
                          cwd=Path(__file__).parent,timeout=20).returncode==71
    assert sync.due(ledger)
    def progress(*args):
        if args[2]=="listing":
            assert not sync.due(ledger)
            with pytest.raises(RuntimeError,match="Already running"):
                sync.synchronize(ledger,[src])
    assert sync.synchronize(ledger,[src],progress=progress)["messages"]==1
    assert not sync.due(ledger)


def test_full_chat_copies_do_not_rotate_unselected_messages(ledger,tmp_path):
    class Copies(Batch):
        def items(self,tid):
            for i in reversed(range(9)):
                yield str(i),"userMessage",1750000000000+i,text(BODY+str(i))

    send(ledger,"enable")
    action(ledger,"sync","on")
    sync.synchronize(ledger,[Copies(tmp_path,[BODY]*100)])
    batch=review.preview(ledger)
    assert [t for _,_,t in batch["items"]]==[BODY+str(i) for i in (0,3,6)]
    assert batch["threads"]==1 and batch==review.preview(ledger)
    submit(ledger,batch)
    assert not review.preview(ledger)["items"]


def test_fixed_labels_order_and_duplicate_invariance():
    groups=[[(k,side) for k in ("问题解决","抽象思维") for side in sides]
            for sides in (["支持"],["反例"],["支持","反例"])]
    def summary(order):
        return ai.summarize({("review",i):("",{"d":[order(groups[i%3])]}) for i in order(list(range(31)))})
    expected=summary(list)
    assert expected==summary(lambda entries:list(reversed(entries)))
    assert expected==summary(lambda entries:entries+entries)


def test_desktop_pipe_retries_exact_page_then_advances(ledger,tmp_path,monkeypatch):
    import main
    from test_desktop_host import call
    from test_desktop_review import response

    send(ledger,"enable")
    monkeypatch.setattr(desk.Inbox,"watch",lambda *args:None)
    app=main.create_app("sqlite://",coach_store=ledger)
    files=file(tmp_path/"fixture.json",[BODY+str(i) for i in range(97)])
    def invoke(action,**kw):
        reply=call(app,"desktop-review",action=action,**kw)
        assert reply["status"]==200
        return reply["data"]
    def begin():
        result=invoke("begin",files=list(map(str,files)),english=True)
        assert result["status"]=="waiting"
        return app.state.review_inbox.active
    first=begin()
    inbox=app.state.review_inbox
    assert first.total==96 and invoke("status")["more"]
    seed(tmp_path,first,"x"*(desk.MAX_REPLY+1))
    inbox.finish(ledger,first,*desk.find_answer(tmp_path,first))
    assert invoke("status")["status"]=="oversized"
    assert not view(ledger)["history"]
    again=begin()
    assert again.snapshot==first.snapshot and again.key!=first.key
    inbox.finish(ledger,again,"answered",json.dumps(response(again)))
    assert invoke("status")==dict(status="saved",more=True)
    last=begin()
    assert last.total==1 and last.snapshot!=first.snapshot
    inbox.finish(ledger,last,"answered",json.dumps(response(last)))
    assert invoke("status")==dict(status="saved")
    assert view(ledger)["current"]["sample"]==97
    assert invoke("begin",files=list(map(str,files)),english=False)==dict(status="empty")


@pytest.mark.parametrize("use_file",[False,True])
def test_mid_page_storage_failure_rolls_back_and_retries(ledger,tmp_path,use_file):
    import sqlite3
    send(ledger,"enable")
    lines=[BODY+str(i) for i in range(101)]
    files=file(tmp_path/"fixture.json",lines) if use_file else ()
    if not files:
        action(ledger,"sync","on")
        sync.synchronize(ledger,[Batch(tmp_path,lines)])
    submit(ledger,review.preview(ledger,files),files)
    b=review.preview(ledger,files)
    assert b["total"]==5
    before=view(ledger)
    with ledger.tx() as db:
        db.execute("""CREATE TRIGGER reject_save BEFORE INSERT ON ai_history
                      BEGIN SELECT RAISE(ABORT,'fixture write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError,match="fixture write failure"):
        submit(ledger,b,files)
    assert before==view(ledger) and b==review.preview(ledger,files)
    with ledger.tx() as db:
        db.execute("DROP TRIGGER reject_save")
    submit(ledger,b,files)
    assert view(ledger)["current"]["sample"]==101
    assert not review.preview(ledger,files)["total"]


def test_live_owner_excludes_second_process_and_pause_blocks_recovery(ledger,tmp_path):
    send(ledger,"enable")
    action(ledger,"sync","on")
    src=Source(tmp_path)
    code="""
from pathlib import Path
import coach,codex_sync,sys
s=coach.Ledger(Path(sys.argv[1]),sys.argv[2])
assert not codex_sync.due(s)
try:
    codex_sync.synchronize(s,[])
except RuntimeError as exc:
    assert 'Already running' in str(exc)
else:
    raise AssertionError("simultaneous writer")
"""
    def probe(_,run,phase,*progress):
        if phase=="listing":
            subprocess.run([sys.executable,"-c",code,str(ledger.path),ledger.scope],
                           cwd=Path(__file__).parent,check=True,timeout=20)
    sync.synchronize(ledger,[src],progress=probe)
    with ledger.tx() as db:
        db.execute("UPDATE hub_runs SET status='running',finished=NULL WHERE scope=?",(ledger.scope,))
    assert sync.due(ledger)
    action(ledger,"paused","on")
    assert not sync.due(ledger)
    with pytest.raises(PermissionError):
        sync.synchronize(ledger,[src],full=True)
    assert src.reads==1


def test_file_fingerprint_privacy_cross_source_and_erase(ledger,tmp_path):
    send(ledger,"enable")
    files=file(tmp_path/"fixture.json",[BODY])
    submit(ledger,review.preview(ledger,files),files)
    assert BODY.encode() not in ledger.path.read_bytes()
    assert str(files[0]).encode() not in ledger.path.read_bytes()
    action(ledger,"sync","on")
    sync.synchronize(ledger,[Batch(tmp_path,[BODY+"！"]*100)])
    assert not review.preview(ledger)["total"]
    send(ledger,"erase",value="erase-growth")
    with ledger.tx(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM file_sample_keys").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM file_sample_votes").fetchone()[0]==0


@pytest.mark.parametrize("raw",['[{"id":"X","id":"Y","mapping":{}}]','[{"id":"X","mapping":{},"flag":NaN}]'])
def test_ambiguous_export_rejected_without_writes(ledger,tmp_path,raw):
    send(ledger,"enable")
    path=tmp_path/"bad.json"
    path.write_text(raw,encoding="utf8")
    before=ledger.path.read_bytes()
    with pytest.raises(ValueError):
        review.preview(ledger,[path])
    assert ledger.path.read_bytes()==before


def test_ambiguous_final_item_is_not_trusted(ledger,tmp_path):
    import sqlite3
    from test_desktop_review import response
    send(ledger,"enable")
    files=file(tmp_path/"fixture.json",[BODY])
    req=desk.prepare(ledger,tmp_path,files,False)
    seed(tmp_path,req,"")
    raw='{"text":"discarded","text":'+json.dumps(json.dumps(response(req)))+'}'
    with sqlite3.connect(tmp_path/"thread_history_1.sqlite") as db:
        db.execute("UPDATE thread_items SET item_json=? WHERE item_type='agentMessage'",(raw,))
    assert desk.find_answer(tmp_path,req)==("rejected",None)
    assert not view(ledger)["history"]
