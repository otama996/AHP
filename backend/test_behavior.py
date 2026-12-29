from copy import deepcopy
from itertools import product

import pytest
from pydantic import ValidationError

from analysis_engine import Result, Source, prepare, validate
from behavior import assess, collection_id, cross_cases, key, levels, Mark
from scoring import score


def ref(chat, quote, facts=(), context="游戏设计", action="提出检验"):
    return dict(chat=chat,item=chat,revision=1,start=0,end=len(quote),quote=quote,
                mark=dict(facts=list(facts),context=context,action=action))


def report(*refs):
    return dict(dimensions={"认知行为":{"evidence":list(refs)}})


def evaluate(*refs):
    return assess(report(*refs))["behavior"]


def test_no_stitching_or_credit_for_delegation():
    rows=[ref(1,"建议比较两个条件", ["提出方案","条件","检验"]),
          ref(1,"我本人执行过",["亲自执行"]),
          ref(1,"我检查了实际输出",["本人复核"])]
    b=evaluate(*rows)
    assert b["scales"][1]["bins"] == [[0],[],[]]
    assert b["scales"][0]["bins"] == [[0],[],[]]
    assert levels(["检验","本人复核","亲自执行"]) == (0,0,0)
    assert levels(["提出方案","亲自执行","本人复核"]) == (0,3,0)


def test_complexity_argument_and_no_free_numbers():
    assert levels(["条件","边界"]) == (1,0,0)
    assert levels(["条件","机制","检验"]) == (3,0,0)
    assert levels(["主张","适用限制"]) == (0,0,1)
    assert levels(["主张","依据","推理连接","适用限制"]) == (0,0,4)
    base=ref(1,"示例")["mark"]
    for extra in (dict(score=99),dict(facts=["推理连接"]),dict(facts=["主张","主张"]),dict(context="人名")):
        with pytest.raises(ValidationError):
            Mark.model_validate({**base,**extra})


def test_duplicates_missing_and_ambiguous():
    first=ref(1,"同一原句",["主张","依据"])
    b=evaluate(first,first,ref(1,"另一句",["主张"]))
    assert len(b["cases"])==2 and b["scales"][2]["bins"]==[[],[0],[],[]]
    other=ref(2,"同一原句")
    for duplicate in (other,dict(other,mark=None),ref(1,"同一原句",["条件"])):
        v=evaluate(first,duplicate)
        assert v["ambiguous"]==1 and not v["cases"]
    assert not evaluate(dict(first,mark=None))["cases"]
    assert not evaluate(first,ref(1,"问题",context="数据分析"))["cross"]


def test_cross_context_threshold_and_fragility():
    rows=[ref(1,"甲",["条件"]),ref(2,"乙",["条件"]),ref(3,"丙",["条件"],"产品设计")]
    b=evaluate(*rows)
    assert not b["cross"][0]["repeatable"]
    assert b["cross"][0]["lost"]==1
    assert b["scales"][0]["repeated"]==[1,1,None]
    rows.append(ref(4,"丁",["条件","机制"],"产品设计"))
    stable=evaluate(*rows)
    assert stable["cross"][0]["repeatable"]
    assert stable["scales"][0]["cumulative"]==[4,1,0]
    assert stable["checks"][0]==dict(minimum=2,candidates=1,fragile=0)


def test_leave_one_out_against_brute_force():
    for labels in product(["产品设计","游戏设计","视觉设计"],repeat=5):
        cases=[dict(action="提出检验",chat=i//2,context=v) for i,v in enumerate(labels)]
        out=cross_cases(cases)
        if len(set(labels))<2:
            assert not out
            continue
        assert out[0]["lost"]==sum(
            len({c["context"] for c in cases if c["chat"]!=skip})<2 for skip in (0,1,2))


def test_annotations_bound_to_collection():
    e=ref(1,"测试")
    mark=e.pop("mark")
    rows=report(e)
    ann={collection_id(rows):{key("测试"):mark}}
    assert len(assess(rows,ann)["behavior"]["cases"])==1
    assert not assess(report(e,dict(e,quote="另一条")),ann)["behavior"]["cases"]


def test_roundtrip_and_tamper_rejection():
    sources=[Source("a","one",1,"先做最小样例")]
    lookup,groups=prepare(sources)
    mark=ref(1,"原句",["提出方案"])["mark"]
    result=Result.model_validate(dict(findings=[dict(dimension="认知行为",indicator="问题解决",
        observation="建议先试做",direction="支持",evidence=[dict(id="m0_0",quote=sources[0].text,mark=mark)])]))
    findings=validate("conversation",groups[0],result).model_dump()["findings"]
    assert score(findings,lookup)["认知行为"]["evidence"][0]["mark"]==mark
    for stage in ["aggregate","profile"]:
        validate(stage, findings, result)
        changed=deepcopy(result)
        changed.findings[0].evidence[0].mark.facts.append("亲自执行")
        with pytest.raises(ValueError):
            validate(stage,findings,changed)

