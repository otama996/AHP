"""Synthetic exports and review decisions only. No model or real chat history."""
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import ai_scores as ai
import sample_review as review
import coach
import codex_report as cli
import codex_sync as sync
from main import create_app
from report_view import ViewProof
from test_coach import ledger,send,proof_headers
from test_codex_sync import Source,text
from test_global_access import action


def at(day):
    return int(datetime.fromisoformat(day+"T12:00").timestamp()*1000)


def view(store):
    return ai.execute(store,ai.Request(action="view"))


def export_file(path,day,n,*,undated=False):
    def node(role,body,i,hidden=False):
        return dict(message=dict(id=role+str(i), author=dict(role=role),
              create_time=None if undated and i==0 else at(day)/1000,
              metadata=dict(is_visually_hidden_from_conversation=hidden),
              content=dict(content_type="text",parts=[body])))
    chats=[dict(id=day+str(i),mapping={
        "a":node("assistant","助手回复和网址等敏感内容不应该出现在用户样本中",i),
        "b":node("user",f"我总结出两类错误，我先列出条件，再验证结果。样本 {day} 第 {i} 项",i),
        "c":node("user","隐藏的上下文和内部记录也不应该出现在样本中",i+99,True),
        "d":node("user","我的私人联系方式邮箱是someone@example.org",i+199)}) for i in range(n)]
    path.write_text(json.dumps(chats,ensure_ascii=False),encoding="utf-8")
    return [path]


def file_decision(store,files):
    batch=review.preview(store,files)
    assert all("我总结出" in row[-1] for row in batch["items"])
    votes=[[i,k,"支持"] for i,_,_ in batch["items"] for k in ("抽象思维","问题解决")]
    return dict(snapshot=batch["snapshot"],total=batch["total"],votes=votes)


def import_file(store,files):
    decision=file_decision(store,files)
    if not decision["total"]:
        before=store.path.read_bytes()
        with pytest.raises(ValueError):
            review.publish(store,decision,coach.now(),files)
        assert store.path.read_bytes()==before
        return view(store)["current"]
    return review.publish(store,decision,coach.now(),files)


def test_file_requires_explicit_review_and_current_explicit_export(ledger,tmp_path):
    files=export_file(tmp_path/"conversations.json","2025-12-23",3)
    with pytest.raises(PermissionError):
        review.preview(ledger,files)
    assert not ledger.path.exists()
    send(ledger,"enable")
    data=file_decision(ledger,files)
    assert data["total"]==3 and not view(ledger)["history"]
    export_file(files[0],"2025-12-23",4)
    with pytest.raises(ValueError):
        review.publish(ledger,data,coach.now(),files)
    send(ledger,"disable")
    with pytest.raises(PermissionError):
        review.publish(ledger,data,coach.now(),files)
    send(ledger,"enable")
    assert not view(ledger)["history"]


def test_import_scoped_history_calendar_and_cli(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"ROOT",tmp_path)
    monkeypatch.setattr(coach,"now",lambda:"2026-01-01T12:00:00+00:00")
    store=coach.local_store(tmp_path)
    assert not view(store)["enabled"] and not store.path.exists()
    send(store,"enable")
    for day,n in [("2025-11-15",3),("2025-12-16",3),("2025-12-23",4),("2025-12-23",4)]:
        monkeypatch.setattr(coach,"now",lambda:day+"T09:00:00+00:00")
        import_file(store,export_file(tmp_path/"conversations.json",day,n))
    monkeypatch.setattr(coach,"now",lambda:"2026-01-01T12:00:00+00:00")
    result=view(store)
    assert [item["score"] for item in result["history"]["chatgpt"]["items"]]==[83.3,75,60]
    assert "列出条件" not in str(result)
    assert "列出条件".encode() not in store.path.read_bytes()
    before=store.path.read_bytes()
    for kind,baseline,delta in (("weekly",75,8.3),("monthly",60,23.3)):
        report=send(store,kind)["ai"]
        assert report["delta"]==delta and report["score"]==83.3
        assert report["changes"]=={"认知行为":delta}
        assert report["growth"]==20 and report["growthDelta"]==(8 if kind=="weekly" else 14)
        assert report["credibility"]==9.1
        assert report["previous"]==baseline and report["basis"]=="期初" and "下次" in report["analysis"]
        carried=send(store,kind,plan="current")["ai"]
        assert carried["score"]==83.3 and carried["delta"] is None and carried["updates"]==0
        assert "沿用期初" in carried["progress"]
        output=cli.periods(kind,"previous",False,tmp_path)
        assert f"+{delta}" in output and "Codex 累计评分" in output and "ChatGPT 文件" in output
        assert "成长积分 20" in output and "证据可信度 9.1%" in output
        assert "列出条件" not in output
    assert "83.3 / 100" in cli.profile("joint")
    assert "83.3 / 75 / 60" in cli.profile("chatgpt")
    assert store.path.read_bytes()==before
    assert not view(coach.Ledger(store.path,coach.scoped("other","A","B")))["enabled"]
    send(store,"disable")
    assert view(store)=={"enabled":False}
    send(store,"enable")
    assert view(store)["current"]["score"]==83.3
    send(store,"erase",value="erase-growth")
    send(store,"enable")
    assert not view(store)["history"]


def test_current_reports_share_score_but_use_separate_baselines(ledger,tmp_path,monkeypatch):
    send(ledger,"enable")
    def publish_on(day,dated,n):
        monkeypatch.setattr(coach,"now",lambda:day+"T09:00:00+00:00")
        import_file(ledger,export_file(tmp_path/"c.json",dated,n))
    publish_on("2025-11-15","2025-11-15",3)
    publish_on("2025-12-12","2025-12-12",3)
    publish_on("2025-12-24","2025-12-24",4)
    monkeypatch.setattr(coach,"now",lambda:"2025-12-26T09:00:00+00:00")
    for kind,base,delta in (("weekly",75,8.3),("monthly",60,23.3)):
        result=send(ledger,kind,plan="current")["ai"]
        assert result["score"]==view(ledger)["current"]["score"]==83.3
        assert result["previous"]==base and result["delta"]==delta
        assert result["basis"]=="期初" and "当前 83.3" in result["progress"]
    # Late review of old messages must not rewrite either closed report.
    publish_on("2026-01-02","2025-12-25",3)
    assert view(ledger)["current"]["score"]>83.3
    for kind in ("weekly","monthly"):
        closed=send(ledger,kind)["ai"]
        assert closed["score"]==83.3 and "期末 83.3" in closed["progress"]


def test_undated_and_insufficient_samples_are_not_backdated(ledger,tmp_path):
    send(ledger,"enable")
    state=import_file(ledger,export_file(tmp_path/"c.json","2025-11-15",3,undated=True))
    assert state["score"]==60
    report=send(ledger,"monthly",plan="2025-11-01")["ai"]
    assert report["score"] is None and report["sample"]==0
    assert "尚无累计评分" in report["progress"]
    assert send(ledger,"monthly",plan="current")["ai"]["score"]==60


class Chats(Source):
    count=3
    def items(self,tid):
        # Make deliberately independent chats distinct, preserving within-chat copies.
        for iid,role,stamp,parts in super().items(tid):
            if role=="userMessage":
                parts=text(parts[0]["text"]+" · "+tid)
            yield iid,role,stamp,parts

    def threads(self):
        for i in range(self.count):
            yield str(i),str(self.root),self.modified,False,"index",self.owner


def test_legacy_scores_are_read_only_and_never_counted(ledger,tmp_path):
    send(ledger,"enable")
    with ledger.tx() as db:
        ai.init(db)
        db.execute("CREATE TABLE ai_auto(scope TEXT PRIMARY KEY)")
        db.execute("INSERT INTO ai_auto VALUES(?)",(ledger.scope,))
        db.execute("""INSERT INTO ai_history(scope,source,created,projects,digest,scores)
                    VALUES(?,?,?,?,?,?)""",(ledger.scope,"chatgpt",coach.now(),"[]","fixture",
                    json.dumps(dict(score=99,dimensions={}))))
    tag=send(ledger,"view")["hub"]["tag"]
    with pytest.raises(ValueError):
        send(ledger,"global_sync",plan=tag,criterion="local-ai",value="on")
    action(ledger,"once")
    sync.synchronize(ledger,[Chats(tmp_path)])
    state=view(ledger)
    assert state["archived"][0]["score"]==99 and not state["history"] and state["current"] is None
    assert "ai" not in send(ledger,"weekly")
    import_file(ledger,export_file(tmp_path/"c.json","2025-11-15",3))
    assert view(ledger)["current"]["score"]==60
    action(ledger,"purge","delete-sync")
    assert view(ledger)["current"]["score"]==60 and view(ledger)["archived"][0]["score"]==99
    send(ledger,"erase",value="erase-growth")
    send(ledger,"enable")
    assert not view(ledger)["archived"]


def test_api_binds_body_origin_and_purpose(ledger,tmp_path):
    key=tmp_path/"material"
    key.write_bytes(b"x"*32)
    app=create_app("sqlite://",coach_store=ledger)
    app.state.view_proof=ViewProof(key)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        path="/api/v1/local/score"
        for payload in (dict(action="codex"),dict(action="chatgpt",chats=[]),dict(action="view",chats=[])):
            data=json.dumps(payload).encode()
            headers=proof_headers(key.read_bytes(),data,"score")
            assert client.post(path,headers=headers,content=data).status_code==422
        data=b'{"action":"view"}'
        assert client.post(path,headers=proof_headers(key.read_bytes(),data),content=data).status_code==403
        headers=proof_headers(key.read_bytes(),data,"score")
        assert client.post(path,headers=headers,content=b"{}").status_code==403
        assert client.post(path,headers={**headers,"Origin":"https://example.org"},content=data).status_code==403
        assert client.post(path,headers=headers,content=data).json()=={"enabled":False}
        send(ledger,"enable")
        headers=proof_headers(key.read_bytes(),data,"score")
        r=client.post(path,headers=headers,content=data)
        assert r.status_code==200 and r.json()["current"] is None
        assert r.headers["Cache-Control"]=="no-store"
        assert client.post(path,headers=headers,content=data).status_code==403


def test_performance_ignores_single_indicator_volume_and_unlabelled_chats():
    votes = [("问题解决","支持"),("抽象思维","支持")]
    rows = {("review",i):("",{"d":[votes]}) for i in range(3)}
    rows.update({("review",i):("",{"d":[[("沟通方式","支持")]]}) for i in range(3,30)})
    rows.update({("review",i):("",{"d":[[]]}) for i in range(30,55)})
    result = ai.summarize(rows)
    assert result["score"]==60 and result["labelled"]==30 and result["reviewed"]==55
    assert result["growth"]==33 and result["covered"]==12 and result["credibility"]==9.1
    assert not result["dimensions"]["情绪与沟通"]["included"]
    assert result["dimensions"]["情绪与沟通"]["growth"]==27
    assert sum(d["growth"] for d in result["dimensions"].values())==result["growth"]


def test_bounded_performance_and_coverage_unbounded_growth():
    group = [(k,"支持") for k in review.INDICATORS]
    rows = {("review",i):("",{"day1":[group,group],"day2":[group]}) for i in range(100)}
    result = ai.summarize(rows)
    assert result["growth"]==2200 and result["credibility"]==100
    assert result["score"]==98 and result["covered"]==result["capacity"]==132
    assert ai.summarize({})["score"] is None and ai.summarize({})["growth"]==0


def test_bonus_tiers_exclude_duplicate_credits_and_do_not_inflate_performance():
    group = [(k,"支持") for k in ("问题解决","知识迁移","批判性思维")]
    awards = [(k,"支持") for k in review.GROWTH_TAGS]
    def summary(extras):
        return ai.summarize({("review",i):("",{"d":[group+extras,group+extras]}) for i in range(3)})
    high,regular = summary(awards),summary([])
    assert high["growth"]==3*(20+8+10) and regular["growth"]==9
    assert summary([("独立解决复杂问题","支持")])["growth"]==3*(5+1+1)
    assert high["score"]==regular["score"]==60
    assert high["credibility"]==regular["credibility"]
    mixed = summary(awards+[("问题解决","反例"),("同理行为","反例")])
    assert mixed["growth"]==3*(8+10-1) and mixed["score"]==45
    assert mixed["covered"]==9


def test_bonus_requires_same_excerpt_and_is_replay_safe(ledger,tmp_path):
    send(ledger,"enable")
    files = export_file(tmp_path/"data.json","2025-12-23",3)
    initial = file_decision(ledger,files)
    bad = [[1,"经验证的原创方案","支持"],[2,"问题解决","支持"]]
    for votes in (bad,[[1,"问题解决","支持"],[1,"独立解决复杂问题","反例"]]):
        with pytest.raises(ValueError):
            review.publish(ledger,dict(initial,votes=votes),coach.now(),files)
    assert not view(ledger)["current"]
    initial["votes"].append([1,"经验证的原创方案","支持"])
    assert review.publish(ledger,initial,coach.now(),files)["growth"]==25
    with pytest.raises(ValueError):
        review.publish(ledger,initial,coach.now(),files)
    assert view(ledger)["current"]["growth"]==25


def test_legacy_performance_is_not_compared_or_overwritten(ledger,tmp_path):
    send(ledger,"enable")
    import_file(ledger,export_file(tmp_path/"data.json","2025-12-23",3))
    with ledger.tx() as db:
        old = json.loads(db.execute("SELECT scores FROM ai_history").fetchone()[0])
        for field in ("growth","covered","capacity","credibility","labelled"):
            old.pop(field)
        old.update(score=93.8,formula="chat-support-1")
        db.execute("UPDATE ai_history SET scores=?",(json.dumps(old),))
    before = ledger.path.read_bytes()
    current,prior = view(ledger)["history"]["chatgpt"]["items"]
    assert current["score"]==60 and current["growth"]==6 and prior["score"]==93.8
    assert "growth" not in prior
    comparison = ai.describe({k:v for k,v in current.items() if k!="created"},prior)
    assert comparison["delta"] is None and comparison["growthDelta"] is None
    assert ledger.path.read_bytes()==before
