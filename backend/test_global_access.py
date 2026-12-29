import json
import re
import sys
from pathlib import Path
import tomllib

import pytest
import coach
import global_access as hub
import register_global
from coach_bridge import invoke
from test_coach import ledger,send
from test_fieldwork import user,clock,change
from test_companion import enabled,edit,view
from global_bridge import dispatch,PUBLIC


def test_repair_legacy_windows_hook_only(tmp_path,monkeypatch):
    home=tmp_path/"用户 目录"
    home.mkdir()
    config,hooks,skill,manifest=register_global.targets(home,tmp_path)
    other={"matcher":"resume","hooks":[dict(type="command",command="echo other")]}
    hooks.write_text(json.dumps({"hooks":{"SessionStart":[other]}}))
    register_global.apply(home,tmp_path)
    before={p:p.read_bytes() for p in (config,skill)}
    record=json.loads(manifest.read_bytes())
    data=json.loads(hooks.read_bytes())
    handler=record["entry"]["hooks"][0]
    assert handler.pop("commandWindows")=="& "+handler["command"]
    data["hooks"]["SessionStart"][1]=record["entry"]
    hooks.write_bytes(json.dumps(data).encode())
    manifest.write_bytes(json.dumps(record).encode())
    old={p:p.read_bytes() for p in (manifest,hooks)}
    real=register_global.write
    def fail(path,body):
        if path==manifest:
            raise OSError
        real(path,body)
    with monkeypatch.context() as patch:
        patch.setattr(register_global,"write",fail)
        with pytest.raises(OSError):
            register_global.apply(home,tmp_path,repair=True)
    assert all(p.read_bytes()==raw for p,raw in old.items())
    handler["command"]="echo modified"
    hooks.write_bytes(json.dumps(data).encode())
    with pytest.raises(ValueError):
        register_global.apply(home,tmp_path,repair=True)
    assert json.loads(hooks.read_bytes())==data
    hooks.write_bytes(old[hooks])
    register_global.apply(home,tmp_path,repair=True)
    updated=json.loads(manifest.read_bytes())
    expected=register_global.startup_entry(Path(sys.executable),register_global.ROOT/"backend"/"global_bridge.py",
                                           manifest,record["version"])
    assert updated==dict(json.loads(old[manifest]),entry=expected)
    assert json.loads(hooks.read_bytes())["hooks"]["SessionStart"]==[other,expected]
    assert all(p.read_bytes()==raw for p,raw in before.items())
    register_global.apply(home,tmp_path,repair=True)
    register_global.apply(home,tmp_path,remove=True)
    assert json.loads(hooks.read_bytes())["hooks"]["SessionStart"]==[other]


def action(db,op,value="",task=""):
    tag=send(db,"view")["hub"]["tag"]
    return db.execute(coach.Command(action="global_"+op,value=value,task=task,plan=tag,nonce=hub.uid()))["hub"]


def launch(db,path,session="one",**kw):
    event=dict(cwd=str(path),session_id=session,source="startup",hook_event_name="SessionStart")
    return hub.launch(db,dict(event,**kw),db.path.parent/"ahp",coach.now())


def grant(db,path,session="one"):
    output=str(launch(db,path,session))
    assert str(path) not in output
    return re.search("session=([a-f0-9]{32})",output)[1]


def ready(db,token):
    return dispatch(db,"work_ready",dict(session=token))["ticket"]


def test_review_in_fresh_session_and_resume_without_trial(enabled,tmp_path):
    db=enabled
    root=tmp_path/"private project"
    action(db,"live","on")
    assert not launch(db,root,agent_id="child")
    def start(source):
        info=launch(db,root,source=source)["hookSpecificOutput"]["additionalContext"]
        assert "只读核验" in info and "kind=review" in info and "禁止记录时跳过" in info
        assert ("恢复的会话" in info)==(source=="resume")
        assert str(root) not in info and info.count("session=")==1
        return re.search("session=([a-f0-9]{32})",info)[1]
    token=start("startup")
    assert not view(db)["drafts"]
    d=dispatch(db,"work_start",dict(session=token,kind="review",ticket=ready(db,token)))
    result=dispatch(db,"work_step",dict(session=token,handle=d["handle"],rev=d["rev"],event="tested"))
    resumed=start("resume")
    with pytest.raises(PermissionError):
        ready(db,token)
    dispatch(db,"work_step",dict(session=resumed,handle=d["handle"],rev=result["rev"],event="deliver"))
    draft,=view(db)["drafts"]
    assert draft["state"]=="review" and draft["progress"]["marks"]=={"tested":2,"deliver":3}
    assert [x["event"] for x in draft["events"]]==["request","tested","deliver"]


def test_explicit_combined_review_is_atomic_and_session_scoped(enabled,tmp_path,monkeypatch):
    db=enabled
    action(db,"live","on")
    session=grant(db,tmp_path,"main")
    other=grant(db,tmp_path,"other")
    d=dispatch(db,"work_start",dict(session=session,kind="review",ticket=ready(db,session)))
    args=dict(session=session,handle=d["handle"],rev=d["rev"],event="tested_and_deliver")
    with pytest.raises(PermissionError):
        dispatch(db,"work_step",dict(args,session=other))
    with pytest.raises(ValueError):
        dispatch(db,"work_step",dict(args,body="unwanted"))
    original=hub.companion.invoke
    def fail_delivery(conn,scope,name,data,*rest,**kw):
        if data["event"]=="deliver":
            raise ValueError("second step failed")
        return original(conn,scope,name,data,*rest,**kw)
    with monkeypatch.context() as patch:
        patch.setattr(hub.companion,"invoke",fail_delivery)
        with pytest.raises(ValueError,match="second step failed"):
            dispatch(db,"work_step",args)
    assert view(db)["drafts"][0]["rev"]==1
    result=dispatch(db,"work_step",args)
    assert result["rev"]==3 and result["state"]=="review"
    with pytest.raises(PermissionError):
        dispatch(db,"work_step",args)
    assert [s["event"] for s in view(db)["drafts"][0]["events"]]==["request","tested","deliver"]


def test_two_projects_do_not_share_tickets_handles_or_content(enabled,tmp_path):
    db=enabled
    with pytest.raises(PermissionError):
        launch(db,tmp_path)
    action(db,"live","on")
    a,b=[grant(db,tmp_path/x) for x in ("p1","p2")]
    ta,tb=ready(db,a),ready(db,b)
    assert ta!=tb
    with pytest.raises(ValueError):
        dispatch(db,"work_start",dict(session=b,ticket=ta,kind="fix"))
    d=dispatch(db,"work_start",dict(session=a,ticket=ta,kind="fix"))
    dispatch(db,"work_start",dict(session=b,ticket=tb,kind="review"))
    params=dict(handle=d["handle"],rev=1,event="deliver")
    with pytest.raises(PermissionError):
        dispatch(db,"work_step",dict(session=b,**params))
    with pytest.raises(PermissionError):
        invoke(db,"work_step",params)
    assert dispatch(db,"work_step",dict(session=a,**params))["state"]=="review"
    assert [x["project"].split()[0] for x in view(db)["drafts"]]==["p2","p1"]
    assert {t["name"] for t in PUBLIC}=={"work_ready","work_start","work_step"}
    for name in ("coach_status","coach_respond","work_observe","companion_confirm"):
        with pytest.raises(PermissionError):
            dispatch(db,name,dict(session=a))
    state=edit(db,"confirm",view(db)["drafts"][1],"confirm")
    assert state["fieldwork"]["weeks"][-1]["tasks"]==1
    assert len(view(db)["drafts"])==1


def test_hook_filter_expiry_and_project_root(enabled,tmp_path,clock):
    root=tmp_path/"外部项目"
    (root/".git").mkdir(parents=True)
    db=enabled
    action(db,"live","on")
    assert not launch(db,tmp_path/"ahp")
    assert not launch(db,root,agent_id="child")
    assert not launch(db,root,source="compact")
    t=grant(db,root/"sub")
    clock(1)
    with pytest.raises(PermissionError):
        ready(db,t)
    cfg=action(db,"exclude",str(root))
    assert not launch(db,root/"other")
    assert len(cfg["projects"])==1
    action(db,"include",task=cfg["projects"][0]["project"])
    token=grant(db,root)
    action(db,"paused","on")
    action(db,"paused","off")
    with pytest.raises(PermissionError):
        ready(db,token)


def test_consent_loss_does_not_reenable_old_global_sessions(enabled,tmp_path):
    action(enabled,"live","on")
    t=grant(enabled,tmp_path)
    change(enabled,value="off")
    change(enabled)
    edit(enabled,"enable")
    with pytest.raises(PermissionError):
        ready(enabled,t)
    assert not send(enabled,"view")["hub"]["live"]
    send(enabled,"erase",value="erase-growth")
    assert not send(enabled,"enable")["hub"]["projects"]


def test_install_remove_preserves_other_components(tmp_path):
    home=tmp_path/"home"
    home.mkdir()
    config,hooks,skill,manifest=register_global.targets(home,tmp_path)
    original=b'# comment\r\n[hooks.state]\r\n[mcp_servers.other]\r\ncommand="sample"\r\n'
    config.write_bytes(original)
    other={"hooks":{"Stop":[{"hooks":[]}],"SessionStart":[{"matcher":"existing","hooks":[]}]}}
    hooks.write_text(json.dumps(other))
    register_global.apply(home,tmp_path)
    assert "ahp_global" in tomllib.loads(config.read_text("utf8"))["mcp_servers"]
    assert skill.exists()
    with pytest.raises(ValueError):
        register_global.apply(home,tmp_path)
    with config.open("ab") as out:
        out.write(b"\n# later edit\n")
    register_global.apply(home,tmp_path,remove=True)
    assert not skill.exists() and not manifest.exists()
    assert config.read_bytes()==original+b"\n# later edit\n" and json.loads(hooks.read_bytes())==other


def test_install_rolls_back_and_refuses_to_overwrite(tmp_path,monkeypatch):
    home=tmp_path/"home"
    home.mkdir()
    config,hooks,skill,manifest=register_global.targets(home,tmp_path)
    original=b'# preserved'
    config.write_bytes(original)
    real=register_global.write
    def fail(path,data):
        if path==skill:
            raise OSError("interrupted")
        real(path,data)
    monkeypatch.setattr(register_global,"write",fail)
    with pytest.raises(OSError):
        register_global.apply(home,tmp_path)
    assert config.read_bytes()==original and not hooks.exists() and not manifest.exists()
