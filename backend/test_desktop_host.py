"""Pipe and HTTP regression checks, using only disposable storage."""
import json
from uuid import uuid4

from fastapi.testclient import TestClient

import desktop_host
import main
from test_coach import ledger


def call(app, endpoint, **fields):
    body = json.dumps(fields) if fields else None
    line = json.dumps(dict(action=endpoint, body=body)).encode()
    return json.loads(desktop_host.reply(app.state, line))


def command(app, action, **fields):
    return call(app, "coach", action=action, nonce=uuid4().hex, **fields)


def test_private_pipe_does_not_weaken_extension_access(tmp_path, ledger):
    app = main.create_app("sqlite:///" + (tmp_path / "app.db").as_posix(), coach_store=ledger)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert call(app, "score", action="view")["data"] == {"enabled": False}
        assert call(app, "models", action="view")["data"]["status"] == "disabled"
        assert call(app, "leaderboard", action="status")["status"] == 200
        assert len(call(app, "summary")["data"]["chatgpt"]["dimensions"]) == 6
        assert call(app, "reports")["data"] == []
        assert json.loads(call(app, "check")["data"])["done"]
        assert command(app, "weekly", plan="current")["status"] == 403
        assert not ledger.path.exists()
        assert command(app, "enable")["data"]["enabled"]
        for period in ("weekly", "monthly"):
            report = command(app, period, plan="current")["data"]
            assert report["version"] == period + "-v1"
        for origin in ("https://tauri.localhost", "null", main.EXTENSION_ORIGIN):
            response = client.post("/api/v1/local/score", json={"action": "view"},
                                   headers={"origin": origin, "x-ahp": "score"})
            assert response.status_code == 403
        assert command(app, "disable")["data"]["enabled"] == 0


def test_desktop_rejects_hidden_actions_and_extra_fields(tmp_path, ledger):
    app = main.create_app("sqlite:///" + (tmp_path / "app.db").as_posix(), coach_store=ledger)
    for action in ("create", "dot_start", "first_quick", "runtime_probe", "global_live", "bridge"):
        assert command(app, action, value="on") == {"status": 422}
    assert call(app, "score", action="publish") == {"status": 422}
    assert call(app, "models", action="view", path="private") == {"status": 422}
    assert call(app, "analysis/start") == {"status": 422}
    assert call(app, "coach", action="view", title="x"*4096) == {"status": 422}
    assert not ledger.path.exists()


def test_packaged_source_imports_without_working_tree_or_private_data(tmp_path):
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    import sys
    spec = spec_from_file_location("prepare", Path(__file__).resolve().parents[1]/"desktop"/"prepare.py")
    prepare = module_from_spec(spec)
    spec.loader.exec_module(prepare)
    (tmp_path/"backend").mkdir()
    prepare.sources(tmp_path, smoke_python=sys.executable)
    assert (tmp_path/"backend/model_board.py").is_file()
    assert (tmp_path/"backend/context_mcp.py").is_file()
    assert not (tmp_path/"data").exists()
    assert not list(tmp_path.rglob("test_*.py"))
    assert not list(tmp_path.rglob("*.bin"))


def test_pipe_rejects_duplicate_action_before_dispatch(ledger):
    app=main.create_app("sqlite://",coach_store=ledger)
    line=b'{"action":"check","action":"summary"}'
    assert json.loads(desktop_host.reply(app.state,line))=={"status":422}
    payload=dict(action="desktop-review",body='{"action":"begin","action":"status"}')
    assert json.loads(desktop_host.reply(app.state,json.dumps(payload).encode()))=={"status":422}
    assert not ledger.path.exists()


def test_clean_install_real_pipe_and_readonly_cli(tmp_path):
    """Use the actual packaged entry points and a generated final item, never a real profile."""
    from importlib.util import module_from_spec, spec_from_file_location
    import os
    from pathlib import Path
    import re
    import subprocess
    import sys
    import time
    from types import SimpleNamespace
    from test_desktop_review import seed, response
    from test_review_regressions import file, BODY

    root=tmp_path/"AHP 测试 'one'"
    backend=root/"backend"
    backend.mkdir(parents=True)
    spec=spec_from_file_location("prepare",Path(__file__).resolve().parents[1]/"desktop"/"prepare.py")
    prepare=module_from_spec(spec)
    spec.loader.exec_module(prepare)
    prepare.sources(root,smoke_python=sys.executable)
    home=tmp_path/"empty"
    home.mkdir()
    env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(home))
    env.pop("AHP_DATABASE_URL",None)
    exe=[sys.executable,"-E","-s","-B","-u","-X","utf8"]
    demo=subprocess.run([*exe,"codex_report.py","--demo"],cwd=backend,env=env,
                        check=True,capture_output=True,timeout=20)
    assert "虚构示例" in demo.stdout.decode("utf8") and not (root/"data").exists()
    path=file(tmp_path/"sample 'data'.json",[BODY+str(i) for i in range(97)])[0]
    proc=subprocess.Popen([*exe,"desktop_host.py"],cwd=backend,env=env,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    from threading import Timer
    guard=Timer(60,proc.kill)
    guard.start()
    def exchange(endpoint,**fields):
        line=dict(action=endpoint,body=json.dumps(fields))
        proc.stdin.write(json.dumps(line).encode()+b"\n")
        proc.stdin.flush()
        result=json.loads(proc.stdout.readline())
        assert result["status"]==200
        return result["data"]
    try:
        exchange("coach",action="enable",nonce=uuid4().hex)
        job=exchange("desktop-review",action="begin",files=[str(path)],english=True)
        assert job["status"]=="waiting" and job["more"]
        prompt=job["prompt"]
        token=re.search(r"--desktop-snapshot ([0-9a-f]{64})",prompt)[1]
        assert BODY not in prompt and "''data''" in prompt
        cmd=[*exe,"sample_review.py","sample","--desktop-snapshot",token,"--chatgpt",str(path)]
        preview=subprocess.run(cmd,cwd=backend,env=env,check=True,capture_output=True,timeout=15)
        assert json.loads(preview.stdout)["total"]==96
        req=SimpleNamespace(prompt=prompt,key=prompt.split()[1],total=96,started=int(time.time()))
        seed(home,req,json.dumps(response(req)))
        for _ in range(60):
            status=exchange("desktop-review",action="status")
            if status["status"] not in ("reading","waiting"):
                break
            time.sleep(.2)
        assert status=={"status":"saved","more":True}
        assert exchange("score",action="view")["current"]["sample"]==96
        replay=subprocess.run(cmd,cwd=backend,env=env,capture_output=True,timeout=15)
        assert replay.returncode and not replay.stdout and BODY.encode() not in replay.stderr
        assert exchange("score",action="view")["current"]["sample"]==96
    finally:
        guard.cancel()
        proc.stdin.close()
        try:
            proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        proc.stdout.close()
    assert proc.returncode==0
