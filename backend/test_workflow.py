import hmac
import sys
import time
from pathlib import Path
from threading import Event
from uuid import uuid4

import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select

from analysis_engine import Result, Source
from analysis_queue import jobs, reports
from history import Message, Page, Scope, metadata, revisions, scan
from main import EXTENSION_ORIGIN, create_app
from report_view import ViewProof

scope = Scope("fixture", "test")
sources = tuple(Source(str(i), "item", 1, f"合成验证文本{i}") for i in range(3))
key = b"w"*32


def model(stage, rows, allowed):
    time.sleep(.25)
    if stage == "conversation":
        ref = rows[0]
        rows = [dict(dimension="认知行为", indicator="抽象思维", direction="支持",
                     observation="仅供流程自动化测试",
                     evidence=[dict(id=ref["id"], quote=ref["text"])])]
    return Result.model_validate(dict(findings=rows))


def isolated(path, invoke=model):
    with path.open("xb"):
        pass
    url = f"sqlite:///{path.as_posix()}"
    engine = create_engine(url)
    metadata.create_all(engine)
    messages = tuple(Message(s.conversation, s.message, "user", s.text) for s in sources)
    scan(engine, scope, lambda _: True, lambda _: [Page(scope, "1", messages)])
    engine.dispose()
    return create_app(url, test_fixture=((scope, sources), invoke))


def post(client, action, signed=None):
    nonce = f"{int(time.time())}.{uuid4().hex}"
    mac = hmac.digest(key, f"analysis/{signed or action}:{nonce}".encode(), "sha256").hex()
    return client.post("/api/v1/local/analysis/"+action, headers={
        "Origin": EXTENSION_ORIGIN, "X-AHP": "analysis/"+action, "X-AHP-Proof": nonce+"."+mac})


def connect(app, tmp_path):
    f = tmp_path/"key"
    f.write_bytes(key)
    app.state.view_proof = ViewProof(f)
    return TestClient(app, base_url="http://127.0.0.1")


def test_disabled(tmp_path):
    app = create_app(f"sqlite:///{tmp_path.as_posix()}/empty.db")
    with connect(app, tmp_path) as client:
        assert post(client, "status").json()["status"] == "disabled"
        assert post(client, "start").status_code == 403
        with app.state.engine.connect() as conn:
            assert conn.scalar(select(jobs.c.id)) is None


def test_cancel_and_integrity(tmp_path):
    entered, release = Event(), Event()

    def wait(stage, rows, allowed):
        entered.set()
        release.wait(3)
        return Result(findings=[])

    app = isolated(tmp_path/"isolated.db", wait)
    with connect(app, tmp_path) as client:
        assert post(client, "start", "status").status_code == 403
        job = post(client, "start").json()["job"]
        assert entered.wait(2)
        assert post(client, "start").json()["job"] == job
        assert post(client, "cancel/old").status_code == 409
        assert post(client, "cancel/"+job).json()["status"] == "cancelling"
        release.set()
        for _ in range(100):
            if post(client, "status").json()["status"] == "revoked":
                break
            time.sleep(.01)
        with app.state.engine.begin() as conn:
            assert conn.scalar(select(reports.c.job)) is None
            assert conn.scalars(select(jobs.c.status)).all() == ["revoked"]
            conn.execute(revisions.update().values(body="changed"))
        assert post(client, "start").status_code == 409


def test_reject_changed_scope_or_revision(tmp_path):
    app = isolated(tmp_path/"scope.db")
    with connect(app, tmp_path) as client:
        engine = app.state.engine
        message = Message("0", "item", "user", "修订后的合成文本")
        scan(engine, scope, lambda _: True, lambda _: [Page(scope, "2", (message,))])
        assert post(client, "start").status_code == 409
        other = Scope("other", "test")
        scan(engine, other, lambda _: True, lambda _: [Page(other, "1", (message,))])
        assert post(client, "start").status_code == 409
        with engine.connect() as conn:
            assert conn.scalar(select(jobs.c.id)) is None


if __name__ == "__main__":
    uvicorn.run(isolated(Path(sys.argv[1])), host="127.0.0.1", port=0)

