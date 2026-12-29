"""Only synthetic records in new temporary databases."""
import hmac
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from analysis_engine import Result, Source
from analysis_queue import enqueue, metadata, run
from dimensions import DIMENSIONS
from history import Scope
from main import create_app, EXTENSION_ORIGIN
from report_view import ViewProof, read_reports


def seed(path):
    with path.open("xb"):
        pass
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    metadata.create_all(engine)
    sources = [Source("private-thread"+str(i),"private-id",1,"合成样本"+str(i)) for i in range(3)]
    for index in (-1,0,1):
        def model(stage, rows, allowed):
            if stage=="conversation":
                ref=rows[0]
                i=int(ref["text"][-1])
                findings=[dict(dimension=d.name,indicator=list(d.indicators)[i%2],
                               observation=f"合成测试报告 {index}",
                               direction="反例" if i>=index else "支持",
                               evidence=[dict(id=ref["id"],quote=ref["text"],
                                              mark=dict(context=["产品设计","数据分析","游戏设计"][i],
                                                        action="提出检验",facts=["条件","检验","提出方案"]))])
                          for d in DIMENSIONS.values() if d.name!="金融素养"]
            else:
                findings=rows[:5]
            return Result.model_validate({"findings":findings})
        job=enqueue(engine,sources,scope=Scope("sample" if index>=0 else "other","local"))
        run(engine,job,sources,lambda _:True,invoke=model)
    engine.dispose()


def test_reports(tmp_path):
    path=tmp_path/"test.db"
    seed(path)
    app=create_app(f"sqlite:///{path.as_posix()}")
    key=b"z"*32
    f=tmp_path/"proof.bin"
    f.write_bytes(key)
    app.state.view_proof=ViewProof(f)
    endpoint="/api/v1/local/reports"
    def headers(timestamp):
        payload=str(timestamp)+"."+"a"*32
        mac=hmac.digest(key,("reports:"+payload).encode(),"sha256").hex()
        return {"Origin":EXTENSION_ORIGIN,"X-AHP":"reports","X-AHP-Proof":payload+"."+mac}
    now=int(time.time())
    with TestClient(app,base_url="http://127.0.0.1") as client:
        for bad in ({}, headers(now-60), {**headers(now),"Origin":"https://example.org"},
                    {**headers(now),"X-AHP-Proof":"invalid"}):
            assert client.post(endpoint,headers=bad).status_code==403
        res=client.post(endpoint,headers=headers(now))
        assert res.status_code==200 and res.headers["cache-control"]=="no-store"
        assert res.json()[0]["profile"][0]["observation"]=="合成测试报告 1"
        assert len(res.json())==2 and "private-" not in res.text
        assert {r["dimensions"]["认知行为"]["score"] for r in res.json()}=={0,33.3}
        assert client.post(endpoint,headers=headers(now)).status_code==403
        f.unlink()
        assert client.post(endpoint,headers=headers(now+1)).status_code==403


if __name__=="__main__":
    seed(Path(sys.argv[1]))

