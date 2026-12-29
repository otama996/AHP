import json

import pytest
from sqlalchemy import create_engine, select

from analysis_engine import Result, Source, prepare
from analysis_queue import enqueue, metadata, reports, run
from scoring import RUBRIC, score

NAME = "逻辑表现"
INDICATORS = ["因果推理", "论证结构", "批判性思维"]


def source(i):
    return Source(str(i), str(i), 1, f"样本{i}")


def finding(i, direction="支持", indicator=None):
    return dict(dimension=NAME, indicator=indicator or INDICATORS[i%3],
                direction=direction,observation="合成数据",
                evidence=[dict(id=f"m{i}_0",quote=f"样本{i}")])


def assess(rows):
    lookup, _ = prepare([source(i) for i in range(12)])
    return score(rows,lookup)[NAME]


@pytest.mark.parametrize("n,confidence", [(0,"不足"),(2,"不足"),(3,"低"),(6,"中"),(12,"高")])
def test_thresholds(n,confidence):
    result = assess([finding(i) for i in range(n)])
    assert result["score"] == (None if n<3 else 100)
    assert result["confidence"] == confidence


def test_conflict_and_repetition():
    rows = [finding(0),finding(1),finding(2,"反例"),finding(0,"反例")]
    value = assess(rows)
    assert value["score"] == 50 and value["conflicts"] == 1
    assert assess(rows*4)==value
    assert assess([finding(i,indicator=INDICATORS[0]) for i in range(12)])["score"] is None
    assert assess([finding(i,"反例") for i in range(3)])["score"] == 0
    assert assess([finding(0),finding(0,indicator=INDICATORS[1]),finding(1),
                   finding(2,"反例")])["score"] == 66.7


def test_versions_survive_summary_omissions(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path/'reports.db').as_posix()}")
    metadata.create_all(engine)
    sources = [source(i) for i in range(3)]
    def model(stage, rows, allowed):
        if stage == "conversation":
            i = int(rows[0]["id"][1])
            data = [finding(i,"反例" if i==2 else "支持")]
        else:
            data = rows[:1]
        return Result.model_validate({"findings":data})
    for _ in range(2):
        job = enqueue(engine,sources)
        run(engine,job,sources,lambda _:True,invoke=model)
    with engine.connect() as conn:
        saved = conn.execute(select(reports)).all()
        assert len(saved)==2 and saved[0].job!=saved[1].job
        for row in saved:
            assert row.rubric==RUBRIC and row.created
            result = json.loads(row.dimensions)
            assert len(result)==6 and result[NAME]["score"]==66.7
            assert result["金融素养"]["score"] is None
            for e in result[NAME]["evidence"]:
                assert sources[int(e["message"])].text[e["start"]:e["end"]]==e["quote"]
    engine.dispose()
