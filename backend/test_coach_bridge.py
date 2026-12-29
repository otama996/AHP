import json
import sys
import tomllib
from pathlib import Path

import pytest

from coach import LESSON, Command, local_store
from coach_bridge import invoke, rpc, session_start
from register_coach import register
from test_coach import send


@pytest.fixture
def active(tmp_path):
    db=local_store(tmp_path)
    send(db,"enable")
    send(db,"create",title="PRIVATE",criterion="SECRET")
    send(db,"accept",title="CUSTOM",plan=LESSON)
    return db


def status(db):
    return invoke(db,"coach_status",{})


def test_default_off_no_database(tmp_path):
    db=local_store(tmp_path)
    assert not send(db,"view")["enabled"]
    with pytest.raises(PermissionError):
        status(db)
    assert not db.path.exists()
    send(db,"enable")
    with pytest.raises(PermissionError):
        status(db)


def test_minimal_scope_and_revocation(active):
    send(active,"bridge",value="read")
    first=status(active)
    assert not first["canAnswer"]
    assert not any(x in str(first) for x in ("PRIVATE","SECRET","CUSTOM","refs","revision","events"))
    args=dict(task=first["task"],rev=1,choice="B")
    with pytest.raises(PermissionError):
        invoke(active,"coach_respond",args)
    send(active,"bridge",value="answer")
    for bad in [dict(args,rev=True),dict(args,choice="text"),dict(args,action="enable")]:
        with pytest.raises((PermissionError,ValueError,KeyError)):
            invoke(active,"coach_respond",bad)
    invoke(active,"coach_respond",dict(args,choice="hint"))
    with pytest.raises(PermissionError):
        invoke(active,"coach_respond",args)
    after=invoke(active,"coach_respond",dict(args,rev=2))
    assert after["lesson"]["index"]==1 and after["lesson"]["first"]==0
    task=send(active,"view")["tasks"][0]
    assert task["events"][-1]["origin"]=="codex"
    send(active,"pause",task)
    assert "lesson" not in status(active)
    send(active,"disable")
    send(active,"enable")
    with pytest.raises(PermissionError):
        status(active)


def test_finish_via_mcp(active):
    send(active,"bridge",value="answer")
    cur=status(active)
    for choice in "BACBA":
        cur=invoke(active,"coach_respond",dict(task=cur["task"],rev=cur["rev"],choice=choice))
    assert cur["state"]=="done" and cur["completed"]==1
    assert cur["lesson"]["first"]==5 and cur["lesson"]["transfer"]
    assert "task" not in cur
    send(active,"erase",value="erase-growth")
    with pytest.raises(PermissionError):
        status(active)


def test_no_escalation_or_leaking_error(active):
    send(active,"bridge",value="answer")
    for action in ("create","erase","preference","bridge","hook","view"):
        with pytest.raises(PermissionError), active.tx() as db:
            active.apply(db,Command(action=action),"codex",())
    def call(method,**args):
        return rpc(dict(jsonrpc="2.0",id=1,method=method,params=args),active)
    names=[t["name"] for t in call("tools/list")["result"]["tools"]]
    assert names==["partner_guide","coach_status","coach_respond","work_guide","work_ready","work_start","work_step","work_observe"]
    result=call("tools/call",name="read_file",arguments={"text":"PRIVATE"})
    assert result["result"]["isError"] and "PRIVATE" not in str(result)
    assert "error" in call("resources/read")
    assert rpc(dict(jsonrpc="2.0",method="notifications/initialized"),active) is None


def test_hook_is_scoped_and_correctable(active,tmp_path):
    event=dict(hook_event_name="SessionStart",cwd=str(tmp_path),transcript_path="PRIVATE")
    def run(**fields):
        return session_start(local_store(tmp_path),dict(event,**fields),tmp_path)
    send(active,"bridge",value="read")
    send(active,"hook",value="on")
    assert run()=={}
    send(active,"preference",value="counter")
    assert "替代解释" in str(run()) and "PRIVATE" not in str(run())
    assert not run(cwd=str(tmp_path.parent)) and not run(hook_event_name="Stop")
    send(active,"preference",value="check")
    assert "检验预测" in str(run()) and "替代解释" not in str(run())
    send(active,"bridge",value="off")
    send(active,"bridge",value="read")
    assert not run()


def test_only_install_once_in_project(tmp_path):
    root=tmp_path/"测试 项目"
    (root/"backend").mkdir(parents=True)
    (root/"backend"/"coach_bridge.py").touch()
    register(root,Path(sys.executable))
    config=root/".codex"/"config.toml"
    assert tomllib.loads(config.read_text("utf8"))["mcp_servers"]["ahp"]["cwd"]==str(root)
    assert "SessionStart" in json.loads(config.with_name("hooks.json").read_text("utf8"))["hooks"]
    assert (root/".agents"/"skills"/"ahp-coach"/"SKILL.md").is_file()
    config.write_text("# preserve",encoding="utf8")
    with pytest.raises(FileExistsError):
        register(root,Path(sys.executable))
    assert config.read_text("utf8")=="# preserve"
