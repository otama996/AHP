from fastapi.testclient import TestClient
from main import create_app, schema

PATH = "/api/v1/health"


def test_workbench_portrait_whitelist():
    from main import portrait_summary
    joint={"overall":{"score":0,"count":1},"confidence":{"level":"低"},"quote":"private"}
    report={"joint":joint, "messages":["private"]}
    assert portrait_summary(report)=={"score":0,"confidence":"低"}
    joint["overall"]["score"]=None
    assert portrait_summary(report)=={"score":None,"confidence":"低"}
    for invalid in (True,-1,101,float("nan"),"private"):
        joint["overall"]["score"]=invalid
        assert portrait_summary(report) is None
    joint["overall"]["score"]=80.5
    joint["confidence"]["level"]="private"
    assert portrait_summary(report) is None
    assert portrait_summary({}) is None


def test_restart_and_host(tmp_path):
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    for _ in range(2):
        with TestClient(create_app(url), base_url="http://127.0.0.1") as client:
            r = client.get(PATH, headers={"Origin": "https://example.org"})
            assert r.json() == {"service": "ahp", "status": "ok", "apiVersion": "v1"}
            assert "access-control-allow-origin" not in r.headers
            assert client.get(PATH, headers={"Host": "example.org"}).status_code == 400


def test_database_failure(tmp_path):
    app = create_app(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        with app.state.engine.begin() as conn:
            conn.execute(schema.update().values(version=2))
        assert client.get(PATH).status_code == 503
        schema.drop(app.state.engine)
        assert client.get(PATH).status_code == 503


def test_history_tables_are_private_and_empty(tmp_path):
    from sqlalchemy import select
    from history import checkpoints, revisions

    app = create_app(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert set(client.get("/openapi.json").json()["paths"]) == {PATH, '/api/v1/local/summary', '/api/v1/local/check', '/api/v1/local/reports', '/api/v1/local/analysis/{action}', '/api/v1/local/coach', '/api/v1/local/score', '/api/v1/local/leaderboard', '/api/v1/local/models', '/api/v1/local/context'}
        with app.state.engine.connect() as conn:
            assert conn.scalar(select(revisions.c.body)) is None
            assert conn.scalar(select(checkpoints.c.cursor)) is None



def test_summary_restrict_origin_and_count_latest_only(tmp_path):
    from main import EXTENSION_ORIGIN
    from codex_local import DDL

    app = create_app(f"sqlite:///{(tmp_path / 'counts.db').as_posix()}")
    path = "/api/v1/local/summary"
    headers = {"Origin": EXTENSION_ORIGIN, "X-AHP": "summary"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        for origin in ("null", "https://chatgpt.com", "chrome-extension://" + "a"*32):
            assert client.post(path, headers={**headers, "Origin": origin}).status_code == 403
        assert client.post(path, headers={"X-AHP":"summary"}).status_code == 403
        assert client.post(path, headers={"Origin":EXTENSION_ORIGIN}).status_code == 403
        assert client.get(path).status_code == 405
        with app.state.engine.begin() as conn:
            conn.exec_driver_sql(DDL)
            for item, revision, origin in [("a",1,"unknown"),("a",2,"vscode"),("b",1,"unknown")]:
                conn.exec_driver_sql("INSERT INTO codex_user_revision VALUES "
                    "('t',?,?,1,'d','private','text',1,?,CURRENT_TIMESTAMP)", (item,revision,origin))
        response = client.post(path, headers=headers)
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"messages":2, "threads":1, "unknown":1,
                                   "chatgpt":{"messages":0, "threads":0}}


def test_chatgpt_summary_separates_accounts_and_revisions(tmp_path):
    from main import EXTENSION_ORIGIN
    from history import revisions
    app = create_app(f"sqlite:///{(tmp_path / 'export.db').as_posix()}")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        with app.state.engine.begin() as conn:
            for account, rev in [("a",1),("a",2),("b",1)]:
                conn.execute(revisions.insert().values(account=account,workspace="w",
                    conversation="c",message="m",revision=rev,body="private",digest="d"))
        response = client.post("/api/v1/local/summary", headers={
            "Origin":EXTENSION_ORIGIN, "X-AHP":"summary"})
        assert response.json() == {"messages":0,"threads":0,"unknown":0,
                                   "chatgpt":{"messages":2,"threads":2}}



def test_integrity_stream(tmp_path):
    from hashlib import sha256
    from main import EXTENSION_ORIGIN
    from history import revisions
    import json
    app = create_app(f"sqlite:///{(tmp_path / 'check.db').as_posix()}")
    headers = {"Origin":EXTENSION_ORIGIN, "X-AHP":"check"}
    path = "/api/v1/local/check"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post(path).status_code == 403
        assert client.post(path,headers=headers).json()["total"] == 0
        with app.state.engine.begin() as conn:
            for i in range(33):
                conn.execute(revisions.insert().values(account="a",workspace="w",
                    conversation="c",message=str(i),revision=1,body="secret",
                    digest=sha256(b"secret").hexdigest() if i else "incorrect"))
        r=client.post(path,headers=headers)
        assert "secret" not in r.text
        events=[json.loads(line) for line in r.text.splitlines()]
        assert events[0]["checked"]==32 and not events[0]["done"]
        assert events[-1]==dict(checked=33,total=33,invalid=1,done=True)

