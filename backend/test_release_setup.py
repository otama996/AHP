import json
import sys
from pathlib import Path
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import coach
import main
import register_coach
import runtime_status
from test_coach import ledger, proof_headers
from test_fieldwork import user, clock
from test_first_work import begin, known, grant, ready, view
from test_onboarding import quick
from report_view import ViewProof


def test_instance_check_for_launcher_and_extension(tmp_path):
    app=main.create_app(f"sqlite:///{(tmp_path/'db').as_posix()}")
    with TestClient(app,base_url="http://127.0.0.1") as client:
        path="/api/v1/health"
        assert client.get(path,params={"instance":main.EXTENSION_ORIGIN.split("/")[-1]}).json()["matched"]
        assert client.get(path,params={"instance":"other"}).status_code==409
        assert client.get(path,headers={"Origin":"chrome-extension://other"}).status_code==409


def test_old_project_hook_fails_check_until_explicit_repair(tmp_path):
    root=tmp_path/"AHP 测试"
    script=root/"backend"/"coach_bridge.py"
    script.parent.mkdir(parents=True)
    script.touch()
    python=Path(sys.executable)
    register_coach.register(root,python)
    home=root/".codex"
    hooks=home/"hooks.json"
    item=json.loads(hooks.read_bytes())["hooks"]["SessionStart"][0]
    command=item["hooks"][0]
    assert command.pop("commandWindows")=="& "+command["command"]
    more={"Stop":[{"custom":1}]}
    hooks.write_text(json.dumps({"hooks":{"SessionStart":[item],**more}}))
    assert runtime_status.installation(root,home,False)["hook"]=="changed"
    assert register_coach.repair(root,python)
    assert not register_coach.repair(root,python)
    assert runtime_status.installation(root,home,False)["hook"]=="ok"
    assert json.loads(hooks.read_bytes())["hooks"]["Stop"]==more["Stop"]
    hooks.write_bytes(hooks.read_bytes().replace(b"startup",b"custom"))
    with pytest.raises(ValueError):
        register_coach.repair(root,python)


def test_no_grant_or_countdown_if_installation_missing(tmp_path,ledger,monkeypatch):
    monkeypatch.setattr(main,"ROOT",tmp_path)
    monkeypatch.setattr(runtime_status,"ROOT",tmp_path)
    monkeypatch.setenv("CODEX_HOME",str(tmp_path/"empty"))
    monkeypatch.setattr(coach,"local_store",lambda root:ledger)
    secret=b"t"*32
    key=tmp_path/"proof"
    key.write_bytes(secret)
    app=main.create_app()
    app.state.view_proof=ViewProof(key)
    with TestClient(app,base_url="http://127.0.0.1") as client:
        from test_onboarding import request
        for cmd in (quick(ledger),request(ledger,tmp_path)):
            body=cmd.model_dump_json().encode()
            result=client.post("/api/v1/local/coach",content=body,headers=proof_headers(secret,body))
            assert result.status_code==409
            assert "server" in result.json()["detail"]["issues"]
            assert not ledger.path.exists()


@pytest.mark.parametrize("external",[True,False])
def test_waiting_does_not_spend_or_extend_the_session(user,clock,tmp_path,external):
    path=tmp_path/"sample"
    state=begin(user,known(user,path) if external else "")["companion"]["first"]
    assert state["expires"] is None and state["waitUntil"]
    clock(0,3600)
    grant(user,path) if external else ready(user)
    end=(datetime.fromisoformat(coach.now())+timedelta(hours=24)).isoformat()
    assert view(user)["first"]["expires"]==end
    clock(1)
    grant(user,path) if external else ready(user)
    assert view(user)["first"]["expires"]==end
    clock(1,3600)
    assert view(user)["first"]["phase"]=="expired"
