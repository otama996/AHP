from copy import deepcopy

from behavior import assess
from portrait import knowledge, synthesize, scene_check


def make(chat,context,action="明确约束",direction="支持",facts=None):
    return dict(chat=chat,item=chat,quote=f"合成{chat}-{action}",revision=1,start=0,end=3,
                indicator="知识深度",direction=direction,domains=["自动化","交互设计"],
                mark=dict(action=action,context=context,facts=facts or ["条件"]))


def profile(refs,source="ChatGPT"):
    return synthesize(assess(dict(source=source,created="2026-01-01",version="test",rubric="test",
                         dimensions={"知识结构":dict(evidence=refs)})))["portrait"]


def test_empty_and_fragile():
    assert profile([])["weeks"] == []
    assert not profile([make(1,"软件开发"),make(2,"数据分析")])["recurring"]
    rows=[make(i,context) for i,context in enumerate(["视觉设计","软件开发","数据分析"],1)]
    result=profile(rows)
    assert len(result["recurring"])==1
    assert all(not c["repeatable"] for c in result["recurring"][0]["checks"])
    assert len(result["recurring"][0]["checks"])==3
    assert not profile(rows+[make(1,"视觉设计",direction="反例")])["recurring"]


def test_remove_context_keeps_other_actions_in_same_chat():
    cases=[dict(context=s,chat=i,action="修正方案") for i,s in [
        (1,"游戏设计"), (2,"游戏设计"),(3,"游戏设计"),(1,"软件开发"),
        (2,"产品设计"),(3,"工程设计"),(4,"软件开发")]]
    assert scene_check(dict(refs=list(range(len(cases)))),cases)==[
        dict(context="游戏设计",peak=3,remaining=4,repeatable=True)]


def test_plan_and_boundaries():
    rows=[make(i,s,a,facts=["条件","机制","主张","依据","提出方案"]) for i,s in enumerate(
          ["游戏设计","产品设计","工程设计","视觉设计"]) for a in ("明确约束","修正方案")]
    result=profile(rows)
    assert len(result["pairs"])==4
    assert len(result["weeks"])==4 and all(w["trigger"] and w["check"] for w in result["weeks"])
    assert len(result["gaps"])==2
    assert result["planId"]==profile(deepcopy(rows))["planId"]
    assert result["planId"]!=profile(rows,"Codex")["planId"]
    for e in rows:
        e["mark"]["facts"]+=["亲自执行","本人复核","推理连接"]
    assert profile(rows)["gaps"]==[]


def test_matrix_dedup_and_legacy_domains():
    one=dict(domains=["美术","生成式","AI"],indicator="知识深度",chat=1)
    topics=knowledge([one,deepcopy(one),dict(one,indicator="跨领域关联",chat=2)])
    assert len(topics)==2 and "生成式 AI" in [t["name"] for t in topics]
    assert all(t["chats"]==2 and t["counts"]["知识深度"]==1 for t in topics)
    assert one["domains"]==["美术","生成式 AI"]

