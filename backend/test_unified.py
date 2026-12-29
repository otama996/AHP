"""Synthetic source identities and quotations only."""
import hmac
import time
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from analysis_engine import Result, validate
from behavior import assess
from main import create_app, EXTENSION_ORIGIN
from preferences import preferences, questions, PERSONAL_SCENES
from report_view import ViewProof
from test_portrait import make
from dimensions import DIMENSIONS
from export_review import quiz_view
from unified import analysis_confidence, balanced, combine, fingerprint, overall


def test_quiz_excludes_evidence():
    data=preferences([entry("ChatGPT",1,side="E")],{})
    quiz=quiz_view(dict(preferences=data,questions=[],duplicates=["private"]))
    assert set(quiz)=={"source","questions","preferences"}
    assert set(quiz["preferences"])=={"axes","pattern"}
    assert all(set(a)=={"pair","lead","name","terms"} for a in quiz["preferences"]["axes"])
    assert "合成" not in str(quiz)


def test_analysis_confidence_uses_coverage_not_points():
    def grades(levels, points):
        return {k:dict(strength=dict(index=None if v=="不足" else points,level=v))
                for k,v in zip(DIMENSIONS, levels, strict=True)}
    mixed = ["中"]*3+["低"]*2+["不足"]
    low = grades(mixed, 95)
    assert analysis_confidence(low)==dict(level="低", supported=3, majority=4,
                                         counts={"高":0,"中":3,"低":2,"不足":1})
    assert analysis_confidence(low)==analysis_confidence(grades(mixed,0))
    medium = grades(["高"]*3+["中","低","不足"],95)
    assert overall(medium)==overall(low)
    assert analysis_confidence(medium)["level"]=="中"
    assert analysis_confidence(grades(["高"]*4+["低"]*2,0))["level"]=="高"
    assert analysis_confidence(grades(["不足"]*6,0))["level"]=="不足"


def test_overall_ignores_missing_but_counts_zero():
    def summary(*values):
        return overall({i:dict(strength=dict(index=v)) for i,v in enumerate(values)})
    assert summary(0, None, 80)==dict(score=40, count=2)
    assert summary(None,None)==dict(score=None,count=0)
    assert summary(41.1,52.7,None,60.3)==dict(score=51.4,count=3)


def test_personality_questions_follow_gaps_and_conflicts():
    prefs=preferences([],{})
    rows={k:dict(n=4,yes=4,no=0,mixed=0) for k in PERSONAL_SCENES}
    items=questions(prefs,rows)
    assert len(items)==8
    for pair in ("EI","SN","TF","JP"):
        assert [q["sides"] for q in items if q["pair"]==pair]==[pair,pair[::-1]]
    rows["行为模式"].update(n=2,yes=2)
    rows["决策风格"].update(yes=3,no=1)
    rows["开放性相关行为"].update(yes=3,mixed=1)
    extra=questions(prefs,rows)[8:]
    assert {q["id"] for q in extra}=={"行为模式","决策风格","开放性相关行为"}
    assert len(questions(prefs,{k:dict(n=0) for k in PERSONAL_SCENES}))==15


def entry(source,i,negative=False,side=None):
    row = dict(make(i,"软件开发"), source=source,quote=f"{source}合成{i}",
               indicator="知识深度" if i%2 else "知识广度",
               direction="反例" if negative else "支持")
    if side:
        row["preference"] = {"side":side,"reason":"合成测试理由"}
    return row


def test_source_balance_and_missing():
    left=[entry("ChatGPT",i) for i in range(1,4)]
    right=[entry("Codex",i,True) for i in range(4,40)]
    def metric(records):
        return balanced("知识结构",records)["strength"]
    assert metric(left+right)["index"]==round(metric(left)["index"]/2,1)
    assert metric(left+right)["sensitivity"]["lost"]==3
    assert metric(left[:2]+right[:2])["index"] is None
    assert metric(left+right[:2])["index"]==metric(left)["index"]
    assert metric([])["level"]=="不足"


def test_dedupe_sources_and_preserve_originals():
    def review(records):
        return assess(dict(created="2026-01-01",rubric="test",
                           dimensions={"知识结构":dict(evidence=records)}))
    g=review([entry("ChatGPT",i) for i in range(1,4)])
    c=review([entry("Codex",i) for i in range(1,5)])
    c["dimensions"]["知识结构"]["evidence"][1]["quote"]="  ＣＨＡＴＧＰＴ合成２ "
    originals=deepcopy([g,c])
    bodies={prefix+str(i):fingerprint(prefix+str(i)) for prefix in "GC" for i in range(1,5)}
    bodies["C1"]=bodies["G1"]
    result=combine([g,c],bodies,{}, {})
    assert originals==[g,c]
    assert len(result["joint"]["duplicates"])==2
    assert {e["chat"] for e in result["dimensions"]["知识结构"]["evidence"]}=={"G1","G2","G3","C3","C4"}
    assert result["joint"]["patterns"][0]["shared"]
    assert result["joint"]["preferences"]["pattern"]=="????"
    c["rubric"]="other"
    with pytest.raises(ValueError):
        combine([g,c],bodies,{},{})


def test_preference_mixed_opposite_and_sparse():
    rows=[entry(s,i,side="N") for s in ("ChatGPT","Codex") for i in range(4)]
    assert preferences(rows[:4],{})["pattern"]=="????"
    rows+=[entry("Codex",1,side="S")]*10
    data=preferences(rows,{})
    assert data["pattern"]=="?N??" and data["ask"]==["EI","TF","JP"]
    assert len(data["alternatives"])==8
    assert data["axes"][1]["percent"]==6.2
    assert len(data["axes"][1]["refs"][0])==1
    rows+=[entry("Codex",i,side="S") for i in range(5,10)]
    assert preferences(rows,{})["axes"][1]["status"]=="两端方向不同"


def test_preference_cannot_be_changed_by_summary():
    rows=[dict(dimension="知识结构",indicator="知识深度",direction="支持",observation="观察",
               evidence=[dict(id="m",quote="摘录",preference={"side":"T","reason":"规则一致性"})])]
    result=Result.model_validate(dict(findings=rows))
    validate("aggregate",rows,result)
    result.findings[0].evidence[0].preference.side="F"
    with pytest.raises(ValueError,match="changed"):
        validate("profile",rows,result)


def test_joint_requires_separate_signature_and_local_pair(tmp_path):
    app=create_app("sqlite:///"+(tmp_path/"isolated.db").as_posix())
    secret=b"x"*32
    path=tmp_path/"key"
    path.write_bytes(secret)
    app.state.view_proof=ViewProof(path)
    payload=str(int(time.time()))+"."+"a"*32
    def submit(purpose):
        signature=hmac.digest(secret,(purpose+":"+payload).encode(),"sha256").hex()
        return client.post("/api/v1/local/reports",headers={"Origin":EXTENSION_ORIGIN,
                           "X-AHP":"unified-reports","X-AHP-Proof":payload+"."+signature})
    with TestClient(app,base_url="http://127.0.0.1") as client:
        assert submit("reports").status_code==403
        assert submit("unified-reports").status_code==404
        assert submit("unified-reports").status_code==403
