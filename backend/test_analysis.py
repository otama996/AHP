import json

import pytest
from sqlalchemy import create_engine, select

import analysis_engine as api
from analysis_engine import Source, Result
from analysis_queue import enqueue, jobs, metadata, run, steps

SAMPLES = [Source("a", "one", 1, "比较两个方案"), Source("b", "two", 2, "比较两种假设")]


def result(key, quote="比较", dimension="逻辑表现"):
    return Result.model_validate({"findings":[dict(dimension=dimension, indicator="批判性思维" if dimension=="逻辑表现" else "知识深度", direction="支持",
        observation="合成测试观察", evidence=[{"id":key, "quote":quote}])]})


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path/'queue.db').as_posix()}")
    metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_resume_and_evidence(db):
    job = enqueue(db, SAMPLES)
    calls = []
    def model(stage, rows, allowed):
        calls.append(stage)
        if len(calls) == 2:
            raise RuntimeError("interruption")
        if stage == "conversation":
            return result(rows[0]["id"])
        return Result.model_validate({"findings":rows})
    with pytest.raises(RuntimeError):
        run(db,job,SAMPLES,lambda _:True,invoke=model)
    db.dispose()
    with pytest.raises(ValueError):
        run(db,job,SAMPLES[::-1],lambda _:True,invoke=model)
    final = run(db,job,SAMPLES,lambda _:True,invoke=model)
    assert calls == ["conversation"]*3 + ["aggregate","profile"]
    assert len(final.findings) == 2
    with db.connect() as conn:
        record = conn.execute(select(jobs)).one()
        assert record.status == "completed"
        assert json.loads(record.evidence)[1] == dict(finding=1,conversation="b",
            message="two",revision=2,start=0,end=2)
        assert len(conn.execute(select(steps)).all()) == 4


def test_revocation_blocks_save(db):
    enabled = True
    def model(stage, rows, allowed):
        nonlocal enabled
        enabled = False
        return result("m0_0")
    job = enqueue(db,SAMPLES)
    with pytest.raises(PermissionError):
        run(db,job,SAMPLES,lambda _:enabled,invoke=model)
    with db.connect() as conn:
        assert conn.scalar(select(jobs.c.status)) == "revoked"
        assert not conn.execute(select(steps)).first()


def test_insufficient(db):
    job = enqueue(db,SAMPLES)
    assert not run(db,job,SAMPLES,lambda _:True,
                   invoke=lambda *_:Result(findings=[])).findings
    with db.connect() as conn:
        assert conn.scalar(select(jobs.c.status)) == "insufficient"


def test_reject_claims():
    for key, quote in [("unknown","比较"),("m0_0","伪造"),("m0_0","█")]:
        with pytest.raises(ValueError):
            api.validate("conversation",[dict(id="m0_0",text="比较█")],result(key,quote))
    for stage in ("aggregate","profile"):
        with pytest.raises(ValueError):
            api.validate(stage,result("m0_0").model_dump()["findings"],
                         result("m0_0",dimension="知识结构"))


def test_private_and_budget():
    lookup, groups = api.prepare([Source("private","id",1,
        "a@example.org https://example.org/test 13800000000 sk-demo "+"字"*18000)])
    assert len(groups)>1 and len(lookup)>1
    for group in groups:
        assert api.size(group)<=api.BUDGET
        assert not any(x in api.encode(group) for x in ["private","example.org","13800","sk-demo"])


def test_legacy_queue_has_no_model_client_or_default_provider(db):
    assert not hasattr(api, "request") and not hasattr(api, "OpenAI")
    job = enqueue(db,SAMPLES)
    with pytest.raises(TypeError,match="invoke"):
        run(db,job,SAMPLES,lambda _:True)


def test_recover_requires_new_check(db):
    from analysis_queue import recover_interrupted
    job = enqueue(db, iter(SAMPLES))
    with db.begin() as conn:
        conn.execute(jobs.update().values(status="running"))
    assert recover_interrupted(db) == 1
    assert recover_interrupted(db) == 0
    with pytest.raises(PermissionError):
        run(db,job,SAMPLES,lambda _:False,invoke=lambda *_:pytest.fail("unexpected"))
    with db.connect() as conn:
        assert conn.scalar(select(jobs.c.status)) == "failed"

