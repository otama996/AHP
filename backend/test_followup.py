from copy import deepcopy

from followup import clarifications
from test_portrait import profile,make
from portrait import synthesize
from behavior import assess


def example(chat,facts):
    return dict(chat=chat,item=chat,quote=str(chat),facts=facts,context="游戏设计")


def test_prioritize_distinct_and_no_empty_prompts():
    assert not clarifications("a",[],set(),[])["questions"]
    cases=[example(1,["提出方案"]),example(2,["提出方案"]),example(3,["主张","依据"]),example(4,[])]
    recurring=[dict(action="提出检验",refs=[3],checks=[dict(context="游戏设计",repeatable=False)])]
    before=deepcopy(cases)
    pack=clarifications("a",cases,{"1"},recurring)
    assert [q["kind"] for q in pack["questions"]]==["meaning","agency","context"]
    assert [q["ref"] for q in pack["questions"]]==[0,1,3]
    assert pack["key"]!=clarifications("b",cases,{"1"},recurring)["key"]
    assert cases==before
    cases[1]["facts"]+=["亲自执行","本人复核"]
    assert [q["kind"] for q in clarifications("a",cases,{"1"},[])["questions"]]==["meaning","reason"]


def test_no_repeat_and_no_change_to_scores():
    rows=[make(1,"软件开发",facts=["提出方案","主张","依据"])]
    report=assess(dict(created="2026",version="demo",rubric="test",
        dimensions={"知识结构":dict(score=30.0,evidence=rows)}))
    old=deepcopy(report["dimensions"])
    result=synthesize(report)
    assert result["dimensions"]==old
    assert len(result["followup"]["questions"])==1
    assert profile([])["recurring"]==[]

