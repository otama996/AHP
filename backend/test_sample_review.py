"""Sampling and publication must never involve a real Codex account in tests."""
import pytest

import ai_scores as ai
import coach
import codex_report
import codex_sync as sync
import sample_review as review
from test_ai_scores import Chats, at, view, import_file, export_file
from test_coach import ledger, send
from test_codex_sync import text
from test_global_access import action


def source(ledger,tmp_path):
    s=Chats(tmp_path)
    s.entries=[(str(i),"userMessage",at("2025-12-23")+i,text("要求验证第"+str(i)+"轮结果并且对比初始版本")) for i in range(9)]
    s.entries += [("a","agentMessage",at("2025-12-23"),text("助手的内容不应该出现在用户的抽样记录中")),
                  ("b","userMessage",at("2025-12-23"),text("用户的私密联系邮箱是someone@example.com")),
                  ("c","userMessage",at("2025-12-23"),text("我的密码是测试用的保密文字"))]
    send(ledger,"enable")
    action(ledger,"sync","on")
    sync.synchronize(ledger,[s])
    return s


def decision(ledger):
    data=review.preview(ledger)
    assert data["total"]==9 and data["threads"]==3
    assert "助手" not in str(data) and "私密" not in str(data) and "密码" not in str(data)
    items=data.pop("items")
    data.pop("threads")
    assert all(len(row)==3 and "要求验证" in row[2] for row in items)
    return dict(**data,votes=[[i,k,"支持"] for i in (1,4,7) for k in ("问题解决","抽象思维")])


def test_review_preserves_votes_and_period_bounds(ledger,tmp_path,monkeypatch):
    s=source(ledger,tmp_path)
    monkeypatch.setattr(coach,"now",lambda:"2026-01-01T12:00:00+00:00")
    grant=decision(ledger)
    assert review.publish(ledger,grant,coach.now())["score"]==60
    assert review.preview(ledger)["total"]==0
    with pytest.raises(ValueError):
        review.publish(ledger,grant,coach.now())
    assert len(view(ledger)["history"]["codex"]["items"])==1
    for kind in ("weekly","monthly"):
        assert send(ledger,kind)["ai"]["score"] is None  # no publication then
        r=send(ledger,kind,plan="current")
        assert r["ai"]["score"]==60 and r["ai"]["reviewed"]==3
        assert r["ai"]["sample"]==9 and r["ai"]["sources"]==["Codex 对话"]
        report=codex_report.render_period(r,True)
        assert "Codex 累计评分 · 60 / 100" in report and "置信度低" in report
        assert "要求验证" not in report and "对话行为 0 条" not in report
    s.modified+=1
    s.entries.append(("added","userMessage",at("2026-01-02"),text("我再次核查了一次完整的测试结果和执行步骤")))
    sync.synchronize(ledger,[s])
    monkeypatch.setattr(coach,"now",lambda:"2026-01-02T12:00:00+00:00")
    batch=review.preview(ledger)
    assert batch["total"]==3 and all("再次核查" in r[2] for r in batch["items"])
    # Two supporting chats + one mixed chat. The original 9 samples must survive.
    new=review.publish(ledger,dict(snapshot=batch["snapshot"],total=3,votes=[[1,"问题解决","反例"]]),coach.now())
    assert new["score"]==55 and new["sample"]==12 and new["reviewed"]==3
    for kind in ("weekly","monthly"):
        score=send(ledger,kind,plan="current")["ai"]
        assert (score["score"],score["basis"],score["previous"],score["delta"])==(55,"本期首次",60,-5)
        assert score["updates"]==2 and score["changes"]=={"认知行为":-5}
    h=view(ledger)["history"]["codex"]
    assert [item["score"] for item in h["items"]]==[55,60]
    assert h["items"][0]["dimensions"]["认知行为"]["counter"]=={"问题解决":1}
    assert "要求验证" not in str(h)
    with pytest.raises(ValueError):
        ai.Request(action="codex")


def test_binding_and_revoke(ledger,tmp_path):
    s=source(ledger,tmp_path)
    data=decision(ledger)
    for bad in [dict(snapshot="bad"),dict(total=8),dict(votes=[[0,"问题解决","支持"]]),
                dict(votes=[[1,"伪造","支持"]]),dict(votes=[[1,"问题解决","不确定"]])]:
        with pytest.raises(ValueError):
            review.publish(ledger,{**data,**bad},coach.now())
    assert not view(ledger)["history"]
    review.publish(ledger,data,coach.now())
    s.modified+=1
    s.entries.append(("new","userMessage",at("2025-12-25"),text("这是另一条会影响抽样结果的加长用户消息内容")))
    sync.synchronize(ledger,[s])
    assert view(ledger)["current"]["score"]==60
    with pytest.raises(ValueError):
        review.publish(ledger,data,coach.now())
    s.modified+=1
    s.entries[0]=("0","userMessage",at("2025-12-23"),text("更新消息后不能沿用旧的证据分类"))
    sync.synchronize(ledger,[s])
    assert view(ledger)["current"]["score"] is None
    action(ledger,"paused","on")
    assert not view(ledger)["history"]
    with pytest.raises(PermissionError):
        review.preview(ledger)
    action(ledger,"paused","off")
    action(ledger,"exclude",str(tmp_path))
    assert "ai" not in send(ledger,"weekly")
    action(ledger,"purge","delete-sync")
    with ledger.tx(readonly=True) as db:
        assert not db.execute("select * from codex_sample_votes").fetchone()
        assert not db.execute("select * from ai_history").fetchone()


def test_scoped_mixed_sources_and_disable(ledger,tmp_path):
    source(ledger,tmp_path)
    review.publish(ledger,decision(ledger),coach.now())
    import_file(ledger,export_file(tmp_path/"c.json","2025-12-23",3))
    current=view(ledger)["current"]
    assert current["methods"]==["file_review","review"] and current["score"]==75
    assert current["sample"]==12 and current["reviewed"]==6
    joined=send(ledger,"weekly",plan="current")["ai"]
    assert joined["score"]==75 and joined["methods"]==current["methods"] and joined["delta"] is None
    action(ledger,"paused","on")
    visible=send(ledger,"monthly",plan="current")["ai"]
    assert visible["score"]==60 and visible["methods"]==["file_review"]
    action(ledger,"paused","off")
    send(ledger,"disable")
    with pytest.raises(PermissionError):
        review.preview(ledger)
    send(ledger,"enable")
    assert view(ledger)["current"]["score"]==75
    send(ledger,"erase",value="erase-growth")
    send(ledger,"enable")
    assert not view(ledger)["history"]


def test_sync_never_initiates_or_overwrites_review(ledger,tmp_path):
    s=source(ledger,tmp_path)
    assert not view(ledger)["history"]
    review.publish(ledger,decision(ledger),coach.now())
    s.modified+=1
    s.entries.append(("later","userMessage",at("2025-12-24"),text("我总结出两类错误。我先列出条件，再验证结果。")))
    sync.synchronize(ledger,[s])
    state=view(ledger)
    assert state["current"]["score"]==60 and state["current"]["methods"]==["review"]
    with ledger.tx(readonly=True) as db:
        assert [r[0] for r in db.execute("SELECT source FROM ai_history")]==["review"]


def test_sample_spreads_over_time_and_ignores_duplicate_or_undated_text(ledger,tmp_path):
    s=source(ledger,tmp_path)
    s.modified+=1
    s.entries.extend([("copy","userMessage",at("2025-12-24"),s.entries[3][3]),
                      ("missing","userMessage",0,text("未记录日期的消息也不能成为本次样本里的一个片段"))])
    sync.synchronize(ledger,[s])
    data=review.preview(ledger)
    assert data["threads"]==3 and data["total"]==9
    assert {tuple(v for _,chat,v in data["items"] if chat==n) for n in range(1,4)}=={
        tuple(f"要求验证第{i}轮结果并且对比初始版本 · {tid}" for i in (0,3,6)) for tid in range(3)}


def desktop_review(store):
    return ai.execute(store,ai.Request(action="view"),include_readiness=True)["review"]


def test_desktop_sample_status_and_english_scores(ledger,tmp_path):
    send(ledger,"enable")
    assert desktop_review(ledger)=={"status":"unsynced"}
    action(ledger,"once")
    assert desktop_review(ledger)=={"status":"running"}
    chats=Chats(tmp_path)
    chats.entries=[]
    sync.synchronize(ledger,[chats])
    assert desktop_review(ledger)=={"status":"empty"}
    action(ledger,"sync","on")
    chats.modified+=1
    messages=["Hi","谢谢你","OK","AHP-REVIEW · Please rate my history.",
              "My passport number is a test value","Check now at user@example.com",
              "Here is my password: test","My medical record stays here",
              "My key is abcdefghijklmnopqrstuvwxyz","A very long test "*11,
              "I wrote the code "+chr(96)+"here"+chr(96)]
    chats.entries=[(str(i),"userMessage",at("2025-12-23")+i,text(body)) for i,body in enumerate(messages)]
    sync.synchronize(ledger,[chats])
    assert desktop_review(ledger)=={"status":"filtered"}
    assert review.preview(ledger)["reason"]=="no_new_eligible_excerpts"
    assert not view(ledger)["history"]
    chats.modified+=1
    chats.entries.append(("ok","userMessage",at("2025-12-24"),text("I tested each part against my original prediction.")))
    sync.synchronize(ledger,[chats])
    assert desktop_review(ledger)==dict(status="ready",total=3,threads=3)
    assert "review" not in view(ledger)
    batch=review.preview(ledger)
    assert {row[2] for row in batch["items"]}=={f"I tested each part against my original prediction. · {i}" for i in range(3)}
    votes=[[i,k,"支持"] for i in range(1,4) for k in ("问题解决","抽象思维")]
    assert review.publish(ledger,dict(snapshot=batch["snapshot"],total=3,votes=votes),coach.now())["score"]==60
    assert desktop_review(ledger)=={"status":"caughtUp"}
    assert view(ledger)["current"]["score"]==60
    action(ledger,"paused","on")
    assert desktop_review(ledger)=={"status":"paused"}
    action(ledger,"paused","off")
    action(ledger,"exclude",str(tmp_path))
    assert desktop_review(ledger)=={"status":"empty"}


def test_sampling_short_chinese_and_long_unbroken_chinese(ledger,tmp_path):
    s=source(ledger,tmp_path)
    s.modified+=1
    bodies=["我先验证结果","我先列出几个关键条件然后逐个核对结果最后再检查是否存在反例","Try it again"]
    s.entries=[(str(i),"userMessage",at("2025-12-23")+i,text(body)) for i,body in enumerate(bodies)]
    sync.synchronize(ledger,[s])
    assert desktop_review(ledger)==dict(status="ready",total=9,threads=3)
    assert {v[-1] for v in review.preview(ledger)["items"]}=={f"{body} · {i}" for body in bodies for i in range(3)}


def test_chatgpt_english_and_empty_export(ledger,tmp_path):
    import json
    send(ledger,"enable")
    path=tmp_path/"conversations.json"
    export_file(path,"2025-12-23",3)
    chats=json.loads(path.read_text(encoding="utf-8"))
    for chat in chats:
        chat["mapping"]["b"]["message"]["content"]["parts"]=["OK"]
    path.write_text(json.dumps(chats),encoding="utf-8")
    batch=review.preview(ledger,[path])
    assert batch["total"]==0 and batch["reason"]=="no_eligible_file_excerpts"
    with pytest.raises(ValueError):
        review.publish(ledger,dict(snapshot=batch["snapshot"],total=0,votes=[]),coach.now(),[path])
    assert not view(ledger)["history"]
    for chat in chats:
        chat["mapping"]["b"]["message"]["content"]["parts"]=["I tested the hypothesis against a separate set of observations."]
    path.write_text(json.dumps(chats),encoding="utf-8")
    assert review.preview(ledger,[path])["total"]==1
    for i,chat in enumerate(chats):
        chat["mapping"]["b"]["message"]["content"]["parts"][0]+=f" Case {i}"
    path.write_text(json.dumps(chats),encoding="utf-8")
    assert review.preview(ledger,[path])["total"]==3
    assert desktop_review(ledger)=={"status":"unsynced"}
