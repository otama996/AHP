import hmac
import json
import time
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from analysis_engine import Result, validate
from dimensions import DIMENSIONS
from local_review import codex_report
from main import create_app, EXTENSION_ORIGIN
from report_view import ViewProof
from scoring import RUBRIC
from strength import evaluate

NAME = "逻辑表现"
A, B, C = DIMENSIONS[NAME].indicators


def vote(chat, key=A, direction="支持"):
    return dict(chat=chat, indicator=key, direction=direction)


def test_recurrence_and_minimum():
    small = [vote(0), vote(1), vote(2, B)]
    a = evaluate(NAME, small)
    b = evaluate(NAME, [vote(i, A if i%2 else B) for i in range(12)])
    assert a["index"] == 41.7 and b["index"] == 75
    assert a == evaluate(NAME, small*10)
    assert a["rows"][C]["points"] is None
    assert a["sensitivity"] == dict(low=None,high=None,lost=3)
    for rows in [[], small[:2], [vote(i) for i in range(15)]]:
        assert evaluate(NAME, rows)["index"] is None


def test_conflicting_and_negative():
    base = [vote(0), vote(1), vote(2, B), vote(3, B)]
    x = evaluate(NAME, base + [vote(0,A,"反例")])
    assert x["rows"][A] == dict(n=2,yes=1,no=0,mixed=1,points=37.5)
    assert x["index"] == 43.8 and x["sensitivity"]["lost"] == 0
    assert evaluate(NAME,[dict(v,direction="反例") for v in base])["index"] == 0
    with pytest.raises(ValueError):
        evaluate(NAME,[vote(0,A,"unsupported")])


def test_confidence_requires_breadth_and_stability():
    weak = [vote(i) for i in range(12)] + [vote(12,B)]
    assert evaluate(NAME,weak)["level"] == "低"
    assert evaluate(NAME,weak+[vote(13,C)])["level"] == "中"
    assert evaluate(NAME,[vote(i,[A,B,C][i%3]) for i in range(12)])["level"] == "高"


def test_no_new_domains_in_summary():
    rows = [dict(id="m0",text="样本")]
    f = dict(dimension="知识结构",indicator="知识深度",direction="支持",observation="合成",
             evidence=[dict(id="m0",quote="样本",domains=["数学","音乐"])])
    ok = Result.model_validate(dict(findings=[f]))
    validate("conversation",rows,ok)
    inputs = ok.model_dump()["findings"]
    validate("aggregate", inputs, ok)
    ok.findings[0].evidence[0].domains = ["不存在"]
    with pytest.raises(ValueError):
        validate("aggregate", inputs, ok)
    ok.findings[0].evidence[0].domains = ["<script>"]
    with pytest.raises(ValueError):
        validate("conversation",rows,ok)


def test_archive_rejects_mismatch():
    digest = sha256("示例".encode()).hexdigest()
    dims = {name:dict(score=None,confidence="不足",conversations=0,covered=0,
                     indicators=len(d.indicators),conflicts=0,evidence=[]) for name,d in DIMENSIONS.items()}
    ref = dict(conversation="C01",message="M0001",revision=1,digest=digest,
               indicator=A,direction="支持",quote="示例",start=0,end=2)
    dims[NAME]["evidence"] = [ref]
    archive = dict(source="Codex",rubric=RUBRIC,stats=dict(n=1),dimensions=dims,
                   sampleSize=1,sampleIndex=[dict(thread="C01",message="M0001",revision=1,digest=digest)])
    with create_engine("sqlite://").begin() as conn:
        from codex_local import DDL
        conn.exec_driver_sql(DDL)
        conn.exec_driver_sql("INSERT INTO codex_user_revision VALUES(?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                             ("hidden-thread","hidden-id",1,1700000000000,digest,"示例","text",1,"vscode"))
        report = codex_report(conn,archive,{})
        assert list(report["periods"].values()) == [1]
        assert "hidden-" not in json.dumps(report)
        for field,bad in [("quote","伪造"),("revision",2),("conversation","C02"),("digest","x")]:
            saved=ref[field]
            ref[field]=bad
            with pytest.raises(ValueError):
                codex_report(conn,archive,{})
            ref[field]=saved


def test_purpose_bound_source_switch(tmp_path):
    app=create_app("sqlite:///"+(tmp_path/"test.db").as_posix())
    key=tmp_path/"secret"
    key.write_bytes(b"P"*32)
    app.state.view_proof=ViewProof(key)
    def headers(action):
        nonce=f"{int(time.time())}.{uuid4().hex}"
        sig=hmac.digest(key.read_bytes(),f"{action}:{nonce}".encode(),"sha256").hex()
        return {"Origin":EXTENSION_ORIGIN,"X-AHP":"codex-reports","X-AHP-Proof":nonce+"."+sig}
    url="/api/v1/local/reports"
    with TestClient(app,base_url="http://127.0.0.1") as c:
        assert c.post(url,headers=headers("codex-reports")).status_code == 404
        path=tmp_path/"local.json"
        path.write_text('{"source":"Codex"}')
        app.state.codex_path=path
        assert c.post(url,headers=headers("reports")).status_code == 403
        good=headers("codex-reports")
        r=c.post(url,headers=good)
        assert r.headers["cache-control"]=="no-store" and r.json()==[dict(source="Codex")]
        assert c.post(url,headers=good).status_code==403

