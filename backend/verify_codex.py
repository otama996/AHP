"""Exercise the real CLI against a disposable local project without a model turn."""
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from uuid import uuid4

from coach import Command, LESSON, local_store
import coach
import runtime_status
from register_coach import register, ROOT


def seed(root):
    (root/"backend").mkdir(parents=True)
    (root/".git").mkdir()
    shutil.copy(ROOT/"backend"/"task_history.py", root/"backend")
    shutil.copy(ROOT/"backend"/"report_activity.py", root/"backend")
    for name in ("coach_bridge.py","coach.py","turn_check.py","work_check.py","delivery_cue.py","training.py","growth.py","assessment_bank.py","focus.py",
                 "partner.py","impact.py","drills.py","drill_bank.py","drill_extension.py","spacing.py","onboarding.py","work_signals.py","review_queue.py",
                 "transfer.py","routine.py","weekly.py","experiments.py","fieldwork.py","companion.py","global_access.py","global_bridge.py","codex_sync.py","codex_local.py","long_term.py","contextual.py","advice_review.py","first_work.py","work_review.py","strategy.py","guidance.py"):
        shutil.copy(ROOT/"backend"/name, root/"backend")
    register(root,Path(sys.executable))
    store=local_store(root)

    def send(action,value="",plan="",rev=0,task=""):
        return store.execute(Command(action=action,value=value,plan=plan,rev=rev,task=task,nonce=uuid4().hex))
    send("enable")
    send("accept",plan=LESSON)
    send("preference","counter")
    send("bridge","read")
    send("hook","on")
    return send


def prior_work(ahp, root, send, events=("deliver","change","deliver")):
    """Five approved, disposable examples for M17. No real history or model turns."""
    from datetime import datetime, timezone, timedelta
    from unittest.mock import patch
    import global_access
    import re
    store=local_store(ahp)
    for days in range(5,0,-1):
        stamp=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
        with patch("coach.now",return_value=stamp):
            grant=global_access.launch(store,dict(hook_event_name="SessionStart",cwd=str(root),
                                        session_id=uuid4().hex,source="startup"),ahp,stamp)
            token=re.search(r"session=([a-f0-9]{32})",grant["hookSpecificOutput"]["additionalContext"])[1]
            def work(name,**args):
                return global_access.invoke(store,name,dict(session=token,**args),stamp)
            d=work("work_start",kind="fix",ticket=work("work_ready")["ticket"])
            for event in events:
                d.update(work("work_step",handle=d["handle"],rev=d["rev"],event=event))
            cfg=send("view")["companion"]
            draft=cfg["drafts"][0]
            send("companion_confirm","confirm",cfg["tag"],draft["rev"],draft["id"])


def probe(directory,check_registration=False,work_smoke=False,global_probe=False,first=False,signals=False,delivery=False):
    home=directory/"home"
    root=ROOT if check_registration else directory/"示例 项目"
    home.mkdir()
    if not check_registration:
        send=seed(root)
    (home/"config.toml").write_text(
        'model_provider="fixture"\n[model_providers.fixture]\nname="fixture"\n'
        'base_url="http://127.0.0.1:1/v1"\nwire_api="responses"\n[analytics]\nenabled=false\n'
        f'[projects.{json.dumps(str(root),ensure_ascii=False)}]\ntrust_level="trusted"\n',
        encoding="utf8")
    if global_probe:
        import register_global
        ahp=root
        root=directory/"另一个项目"
        root.mkdir()
        (root/".git").mkdir()
        original=(home/"config.toml").read_bytes()
        register_global.apply(home,home,ahp)
        register_global.apply(home,home,ahp,checks=True)
        register_global.apply(home,home,ahp,activity=True)
        if not first:
            send("context_mode","track")
            send("companion_enable")
            send("global_live","on")
    env={k:v for k,v in os.environ.items() if k.upper() in
        ("PATH","SYSTEMROOT","COMSPEC","TEMP","TMP","WINDIR","PATHEXT","PROGRAMFILES","PROGRAMFILES(X86)")}
    env.update(CODEX_HOME=str(home),USERPROFILE=str(home),HOME=str(home),PYTHONUTF8="1")
    env.update(GIT_ALLOW_PROTOCOL="file",GIT_TERMINAL_PROMPT="0",NO_PROXY="127.0.0.1,localhost",
               HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1")
    proc=subprocess.Popen([shutil.which("codex.exe") or "codex","app-server","--listen","stdio://"],
        cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        encoding="utf8",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    queue=Queue()
    def reader():
        for line in proc.stdout:
            queue.put(json.loads(line))
        queue.put(None)
    threading.Thread(target=reader,daemon=True).start()

    def request(method,params,notify=False):
        key=uuid4().hex
        body={"method":method,"params":params}
        if not notify:
            body["id"]=key
        proc.stdin.write(json.dumps(body)+"\n")
        proc.stdin.flush()
        if notify:
            return
        end=time.monotonic()+15
        while True:
            result=queue.get(timeout=max(.01,end-time.monotonic()))
            if result is None:
                raise RuntimeError("Codex exited at "+method)
            if result.get("id")==key:
                if "error" in result:
                    raise RuntimeError((method,result["error"]))
                return result["result"]
    try:
        request("initialize",dict(clientInfo=dict(name="ahp_verify",title="AHP",version="1.0"),
                                  capabilities=dict(experimentalApi=True)))
        request("initialized",{},True)
        skills=request("skills/list",dict(cwds=[str(root)],forceReload=True))
        assert any(s["name"]==("ahp-global" if global_probe else "ahp-coach") for s in skills["data"][0]["skills"])
        hooks=request("hooks/list",dict(cwds=[str(root)]))["data"][0]["hooks"]
        hook=next(h for h in hooks if h["eventName"]=="sessionStart" and (global_probe or h["source"]=="project"))
        print("Project skill and hook discovered. Hook review:",hook["trustStatus"])
        session_id=uuid4().hex
        def simulate_start(event="SessionStart",turn="fixture-turn"):
            data=json.dumps(dict(hook_event_name=event,cwd=str(root),session_id=session_id,source="startup",
                                 turn_id=turn,prompt="ignored",last_assistant_message="ignored",
                                 tool_name="Bash",tool_input={"command":"ignored"},tool_response="ignored"))
            windows=os.name=="nt"
            cmd=hook["command"] if event=="SessionStart" else next(
                h["command"] for h in hooks if h["command"].endswith(" "+event))
            if windows:
                assert cmd.startswith('& "')
                cmd=[shutil.which("pwsh.exe") or "powershell.exe","-NoProfile","-NonInteractive",
                     "-Command","[Console]::OutputEncoding=[Text.Encoding]::UTF8; "+cmd]
            text=subprocess.check_output(cmd,shell=not windows,cwd=root,env=env,
                         encoding="utf8",input=data,timeout=5)
            return json.loads(text)
        if not check_registration and not global_probe:
            assert "先问一个替代解释" in str(simulate_start())
        thread=request("thread/start",dict(cwd=str(root),ephemeral=True,approvalPolicy="never",sandbox="read-only"))
        def call(tool="coach_status",**args):
            return request("mcpServer/tool/call",dict(threadId=thread["thread"]["id"],
                           server="ahp_global" if global_probe else "ahp",tool=tool,arguments=args))
        def read(result):
            assert not result.get("isError")
            return json.loads(result["content"][0]["text"])

        def check_window(start=""):
            store=local_store(ahp if global_probe else root)
            state=runtime_status.snapshot(store,None,coach.now(),isolated=True,since=start)
            return state["coach"]["check"]

        if first:
            import re
            # Begin from the disabled state, without discovering projects through history.
            entry=send("disable")["entry"]
            if global_probe:
                preview=send("first_preview",str(root),entry["version"])
                assert preview["status"]=="ok" and Path(preview["root"])==root
                assert not send("view")["enabled"]
                started=send("first_quick_directory",str(root),preview["plan"],task=preview["project"])
            else:
                started=send("first_quick","enable-one-task-24h",entry["version"])
            assert started["enabled"] and not started["hub"]["sync"] and not started["hub"]["live"]
            assert started["fieldwork"]["settings"]["mode"]=="off" and not started["memory"]["enabled"]
            boundary=check_window()["start"]
            text=simulate_start()["hookSpecificOutput"]["additionalContext"]
            assert "work_start" in text
            route=dict(session=re.search(r"session=([a-f0-9]{32})",text)[1]) if global_probe else {}
            key=read(call("work_ready",**route))["ticket"]
            d=read(call("work_start",**route,ticket=key,kind="review"))
            assert call("work_ready",**route)["isError"]
            # Real local check, scripted event selection. No simulated user acceptance.
            result=subprocess.run([sys.executable,"-m","pytest","-q","test_first_work.py"],
                cwd=ROOT/"backend",env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf8",timeout=60)
            assert result.returncode==0 and "passed" in result.stdout,result.stdout[-400:]
            if not global_probe:
                checked=read(call("work_step",**route,handle=d["handle"],rev=1,event="tested"))
            receipt=root/"verification.txt"
            receipt.write_text(result.stdout.strip().splitlines()[-1],encoding="utf8")
            assert "passed" in receipt.read_text(encoding="utf8")
            if global_probe:
                delivered=read(call("work_step",**route,handle=d["handle"],rev=1,event="tested_and_deliver"))
                assert delivered["rev"]==3
            else:
                delivered=read(call("work_step",**route,handle=d["handle"],rev=checked["rev"],event="deliver"))
            assert delivered["state"]=="review" and delivered["suggestion"]
            proof=check_window(boundary)
            route_stats=proof["work"]["external" if global_probe else "project"]
            assert route_stats["delivered"]==1 and route_stats["approved"]==0 and proof["advice"] is None
            state=send("view")
            assert not state["hub"]["live"] and not state["companion"]["enabled"] and not state["share"]
            assert state["companion"]["drafts"][0]["state"]=="review"
            if global_probe:
                pid=preview["project"]
                stopped=send("global_remove","remove-and-block",state["hub"]["tag"],task=pid)
                assert not stopped["hub"]["projects"] and stopped["hub"]["removed"]==[dict(project=pid,threads=0)]
                assert stopped["companion"]["first"]["phase"]=="off"
                assert str(root.name) not in str(stopped)
                restored=send("global_restore",str(root),stopped["hub"]["tag"],task=pid)
                assert restored["hub"]["projects"][0]["excluded"] and not restored["hub"]["removed"]
                assert call("work_ready",**route)["isError"]
                print("Removed external project, retained draft, restored name without access")
            else:
                stopped=send("first_stop","stop",state["companion"]["first"]["version"])
            assert not stopped["companion"]["drafts"][0]["linked"]
            assert call("work_step",**route,handle=d["handle"],rev=3,event="verify")["isError"]
            print("First work", "external" if global_probe else "project", receipt.read_text(encoding="utf8"),
                  "one draft, one tip, revoked, no user acceptance or model turn")
            return
        if global_probe:
            import re
            if delivery:
                from delivery_cue import ACTIONS
                cfg=send("view")["companion"]
                assert not cfg["deliveryTips"]
                send("companion_delivery","on",cfg["tag"])
                text=simulate_start()["hookSpecificOutput"]["additionalContext"]
                token=re.search(r"session=([a-f0-9]{32})",text)[1]
                def checked_delivery():
                    ticket=read(call("work_ready",session=token))["ticket"]
                    item=read(call("work_start",session=token,kind="review",ticket=ticket))
                    return item["handle"],read(call("work_step",session=token,handle=item["handle"],rev=1,event="tested_and_deliver"))
                handle,result=checked_delivery()
                assert result==dict(state="review",rev=3,suggestion=ACTIONS["review"])
                assert checked_delivery()[1]==dict(state="review",rev=3)
                state=send("view")
                assert not state["memory"]["enabled"] and not state["companion"]["coaching"]["history"]
                assert state["companion"]["drafts"][1]["deliveryCue"]==dict(
                    tested=2,delivered=3,action=ACTIONS["review"])
                for event in ("verify","change","tested_and_deliver"):
                    result=read(call("work_step",session=token,handle=handle,rev=result["rev"],event=event))
                    assert "suggestion" not in result
                assert "reviewQueue" not in state["companion"]
                workbench=send("view")["companion"]
                revised=workbench["drafts"][1]
                assert workbench["reviewQueue"]==[dict(draft=revised["id"],reason="revision",step=7)]
                assert "deliveryCue" not in revised
                assert revised["afterCue"]==dict(round=1,delivered=3,verify=4,change=5)
                assert revised["progress"]["marks"]==dict(tested=6,deliver=7)
                assert not check_window()["work"]["external"]["approved"]
                off=send("companion_delivery","off",state["companion"]["tag"])["companion"]
                assert len(off["drafts"])==2 and all("deliveryCue" not in d and "afterCue" not in d for d in off["drafts"])
                assert off["reviewQueue"]==workbench["reviewQueue"]
                key=revised["id"]
                hold=send("companion_defer","revision",off["reviewControls"][key]["version"],revised["rev"],key)
                assert hold["companion"]["reviewControls"][key]["until"]
                assert hold["companion"]["drafts"]==off["drafts"]
                verified=read(call("work_step",session=token,handle=handle,rev=result["rev"],event="verify"))
                assert verified==dict(state="review",rev=8)
                refreshed=send("view")["companion"]
                assert "reviewQueue" not in refreshed and "reviewControls" not in refreshed
                assert not check_window()["work"]["external"]["approved"]
                print("Delivery CLI: 2 checked drafts, deferred revision cleared on verification, 0 approvals, no memory; revocation OK")
                return
            send("memory_enable")
            text=simulate_start()["hookSpecificOutput"]["additionalContext"]
            credential=re.search(r"session=([a-f0-9]{32})",text)[1]
            def pending_hooks():
                return runtime_status.snapshot(local_store(ahp),None,coach.now(),isolated=True)["coach"]["pendingHooks"]
            assert pending_hooks()["waiting"]==1
            assert any(h["eventName"]=="postToolUse" for h in hooks)
            assert simulate_start("PostToolUse")=={}
            assert simulate_start("Stop")=={} and pending_hooks()["stopOnly"]==1
            passive=runtime_status.snapshot(local_store(ahp),None,coach.now(),isolated=True)["coach"]
            assert passive["localActivity"]["withoutStep"]==1 and passive["localActivity"]["command"]==1
            assert not passive["drafts"] and not passive["approved"]
            print("PostToolUse and Stop without submit or any MCP call: one activity, no draft or approval")
            # Exercise the installed stdio bridge with host envelope fields, without a paid turn.
            manifest=home/"ahp-registration-v1.json"
            version=json.loads(manifest.read_bytes())["version"]
            msg=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name="work_ready",
                     arguments=dict(session=credential),_meta={"threadId":session_id,
                     "x-codex-turn-metadata":{"turn_id":"tool-only"}}))
            output=subprocess.check_output([sys.executable,"-E","-s",ahp/"backend"/"global_bridge.py",manifest,version],
                         cwd=root,env=env,input=json.dumps(msg)+"\n",encoding="utf8",timeout=5)
            assert not json.loads(output)["result"]["isError"]
            assert simulate_start("Stop","tool-only")=={}
            info=runtime_status.snapshot(local_store(ahp),None,coach.now(),isolated=True)["coach"]
            assert info["toolActivity"]["recovered"]["ready"]==1 and not any(info["turns"].values())
            print("Isolated MCP metadata and matching Stop recovered without a submit callback")
            note=simulate_start("UserPromptSubmit")
            assert not any(pending_hooks().values())
            assert "work_ready" in str(note) and "ignored" not in str(note) and credential not in str(note)
            assert call("work_ready",session="f"*32)["isError"]
            ticket=read(call("work_ready",session=credential))["ticket"]
            d=read(call("work_start",session=credential,kind="build",ticket=ticket))
            assert read(call("work_step",session=credential,handle=d["handle"],rev=1,event="deliver"))["state"]=="review"
            assert simulate_start("Stop")=={}
            observed=runtime_status.snapshot(local_store(ahp),None,coach.now(),isolated=True)
            assert observed["coach"]["turns"]["delivered"]==1
            print("Submit and Stop commands: authorized turn, explicit delivery, non-blocking end OK")
            current=send("view")
            draft=current["companion"]["drafts"][0]
            assert draft["project"].startswith(root.name)
            assert draft["progress"]["marks"]=={"deliver":2}
            assert not current["memory"]["cards"][0]["refs"]
            checked=send("companion_confirm","confirm",current["companion"]["tag"],draft["rev"],draft["id"])
            receipt=checked["receipt"]
            assert receipt["topic"]=="verify" and receipt["rounds"][0]["verified"]==[]
            assert send("view")["workReviews"][0]==receipt
            print("Work review: one approved delivery, no invented verification, attribution retained")
            observation=checked["memory"]["cards"][0]
            assert len(observation["groups"])==1 and len(observation["refs"])==1
            assert observation["groups"][0]["id"]==draft["project"].split(" · ")[-1]
            if signals:
                from work_signals import CHECKED
                prior_work(ahp,root,send,("deliver","verify"))
                tag=send("view")["companion"]["coaching"]["tag"]
                info=send("scene_enable","share-action",tag)["companion"]
                send("scene_measure","start-local",info["coaching"]["tag"])
                def work(name,**args):
                    return read(call(name,session=credential,**args))
                item=work("work_start",kind="fix",ticket=work("work_ready")["ticket"])
                assert "suggestion" not in item
                for rev,event in enumerate(("tested","deliver","change","deliver"),1):
                    response=work("work_step",handle=item["handle"],rev=rev,event=event)
                    if event=="deliver" and rev==2:
                        assert response==dict(state="review",rev=3,suggestion=CHECKED["fix"])
                    else:
                        assert set(response)=={"rev","state"}
                state=send("view")
                info=state["companion"]
                assert len(state["tasks"])==len(checked["tasks"])+5
                assert info["drafts"][0]["progress"]==dict(round=2,start=4,last=5,marks=dict(deliver=5))
                record,=info["coaching"]["history"]
                assert len(record["refs"])==5 and record["action"]==CHECKED["fix"]
                assert (record["context"]["origin"],record["context"]["trigger"])==(2,3)
                assert send("scene_report",plan=info["coaching"]["tag"],task=record["id"])["target"]=={"status":"draft"}
                print("Live work CLI: one adapted action, five local references, steps 2/3 matched; revision reset, no automatic approval")
                draft=info["drafts"][0]
                confirmed=send("companion_confirm","confirm",info["tag"],draft["rev"],draft["id"])
                scene=confirmed["companion"]["coaching"]
                assert scene["history"][0]["exposure"]=="unknown"
                result=send("scene_report",plan=scene["tag"],task=record["id"])
                assert result["target"]["steps"]==dict(trigger=3,compare=[],change=[4],verify=[],tested=[],
                                                        deliver=[5],manual=False,finalVerified=False)
                print("Scaffolded local approval: only later steps 4 and 5, no inferred exposure")
                return
            prior_work(ahp,root,send)
            offer=send("view")["strategy"]
            assert offer["phase"]=="offer" and offer["topic"]=="redo" and offer["before"]["total"]==5
            pinned=send("strategy_start","observe-14-days",offer["tag"])["strategy"]
            assert pinned["phase"]=="active" and pinned["after"]["total"]==0
            tag=send("view")["companion"]["coaching"]["tag"]
            c=send("scene_enable","share-action",tag)["companion"]["coaching"]
            permission=send("scene_measure","start-local",c["tag"])["strategy"]["guide"]
            assert not permission["enabled"]
            assert send("strategy_guide","share-action",permission["tag"])["strategy"]["guide"]["enabled"]
            boundary=check_window()["start"]
            ticket=read(call("work_ready",session=credential))["ticket"]
            assert check_window(boundary)["work"]["external"]["started"]==0
            guided=read(call("work_start",session=credential,kind="fix",ticket=ticket))
            started=check_window(boundary)
            assert started["work"]["external"]["started"]==1 and started["work"]["external"]["stepped"]==0
            assert started["advice"]["strategy"]==1 and started["advice"]["confirmed"]==0
            from long_term import REVIEW
            assert set(guided)=={"handle","state","rev","suggestion"} and guided["suggestion"]==REVIEW["fix"][1]
            assert "suggestion" not in read(call("work_step",session=credential,handle=guided["handle"],rev=1,event="compare"))
            checked=send("view")
            records=checked["companion"]["coaching"]["history"]
            assert len(records)==1 and len(records[0]["refs"])==5
            cfg=checked["companion"]
            assert records[0]["strategy"]=="redo" and records[0]["action"]==guided["suggestion"]
            print("Strategy guidance: separate approval, action matched the CLI response, no evidence sent")
            case=records[0]["id"]
            assert send("scene_report",plan=cfg["coaching"]["tag"],task=case)["target"]["status"]=="draft"
            for rev,event in [(2,"deliver"),(3,"verify")]:
                read(call("work_step",session=credential,handle=guided["handle"],rev=rev,event=event))
            draft=send("view")["companion"]["drafts"][0]
            checked=send("companion_confirm","confirm",cfg["tag"],draft["rev"],draft["id"])
            result=checked["strategy"]
            assert result["after"]["hits"]==result["after"]["total"]==1 and result["delta"] is None
            print("Strategy: five local baseline tasks, one later acceptance, no early comparison")
            report=send("scene_report",plan=cfg["coaching"]["tag"],task=case)
            assert report["target"]["verify"] and not report["target"]["redo"] and not report["closed"]
            assert report["target"]["steps"]==dict(trigger=1,compare=[2],change=[],verify=[4],
                                                    tested=[],deliver=[3],manual=False,finalVerified=True)
            proof=check_window(boundary)
            assert proof["work"]["external"]["approved"]==1 and not proof["work"]["project"]["started"]
            assert proof["advice"]["confirmed"]==1 and proof["advice"]["useful"]==proof["advice"]["tried"]==0
            print("New-work check: CLI ticket excluded, external start, approved delivery, no invented feedback")
            print("Advice review: pending to confirmed with verification and no early trend")
            print("Contextual: CLI received only the approved action once, five references stayed local")
            paused=send("global_paused","on",current["hub"]["tag"])
            assert not check_window(boundary)["work"]["external"]["started"]
            assert paused["strategy"]["phase"]=="paused"
            assert not paused["memory"]["cards"][0]["refs"]
            cleared=send("memory_clear","erase-memory",paused["memory"]["tag"])
            assert not cleared["memory"]["enabled"] and checked["tasks"]==cleared["tasks"]
            print("Isolated memory: approved project attribution, pause and clear retained source task")
            assert not simulate_start() and call("work_ready",session=credential)["isError"]
            register_global.apply(home,home,ahp,remove=True)
            assert (home/"config.toml").read_bytes()==original and not (home/"hooks.json").exists()
            print("Cross-project CLI: user skill, manually invoked hook, routed draft, pause and uninstall OK")
            return
        servers=request("mcpServerStatus/list",dict(threadId=thread["thread"]["id"],serverName="ahp",
                                                   detail="toolsAndAuthOnly"))
        tools=next(s["tools"] for s in servers["data"] if s["name"]=="ahp")
        assert {"work_ready","work_start","work_step","coach_status","coach_respond","partner_guide",
                "work_guide","work_observe"}<=set(tools)
        print("Project MCP registration verified, 8 AHP tools found")
        if check_registration:
            result=call()
            assert "content" in result
            print("Installed project MCP reachable. Access:", "denied" if result.get("isError") else "allowed")
            return
        if work_smoke:
            # Run a real verification task and produce a local artifact. Never infer user acceptance.
            send("context_mode","track")
            send("companion_enable")
            boundary=check_window()["start"]
            key=read(call("work_ready"))["ticket"]
            d=read(call("work_start",kind="review",ticket=key))
            run=subprocess.run([sys.executable,"-m","pytest","-q","test_companion.py"],cwd=ROOT/"backend",
                               env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",timeout=60)
            assert run.returncode==0 and "passed" in run.stdout,run.stdout[-400:]
            tested=read(call("work_step",handle=d["handle"],rev=1,event="tested"))
            stats=check_window(boundary)["work"]["project"]
            assert stats["started"]==stats["stepped"]==1 and stats["delivered"]==0
            receipt=root/"verification.txt"
            receipt.write_text(run.stdout.strip().splitlines()[-1],encoding="utf8")
            assert "passed" in receipt.read_text(encoding="utf8")
            delivered=read(call("work_step",handle=d["handle"],rev=tested["rev"],event="deliver"))
            state=send("view")
            assert delivered["state"]=="review" and not state["fieldwork"]["weeks"][-1]["tasks"]
            stats=check_window(boundary)["work"]["project"]
            assert stats["delivered"]==1 and stats["approved"]==0
            print("Work check: one tested project draft, then one delivery, no approval inferred")
            events=state["companion"]["drafts"][0]["events"]
            assert [e["actor"] for e in events]==["user","assistant","assistant"]
            print("Actual pytest run and local receipt:",receipt.read_text(encoding="utf8"))
            print("Driver selected event types. Draft pending review, 0 approved. No model turn.")
            return
        current=read(call())
        assert current["preference"]=="先问一个替代解释" and not current["canAnswer"]
        attempt=dict(task=current["task"],rev=current["rev"],choice="B")
        assert call("coach_respond",**attempt)["isError"]
        offer=send("partner_enable")["partner"]["offer"]
        active=send("partner_adopt",plan=offer["token"],rev=1)["partner"]["active"]
        assert call("partner_guide")["isError"]
        send("partner_share",plan=active["task"],rev=2)
        guide=read(call("partner_guide"))
        assert set(guide)=={"title","style","opening","action","criterion"}
        send("partner_revoke",rev=3)
        assert call("partner_guide")["isError"]
        print("Partner MCP denied before consent, limited guide verified, revoked OK")
        send("bridge","answer")
        send("preference","check")
        assert "先问如何检验预测" in str(simulate_start())
        updated=read(call("coach_respond",**attempt))
        assert updated["lesson"]["index"]==1 and updated["preference"]=="先问如何检验预测"
        assert call("coach_respond",**attempt)["isError"]
        send("bridge","off")
        assert call()["isError"] and not simulate_start()
        assert call("work_guide",scene="reason")["isError"]
        cfg=send("context_mode","guide")["fieldwork"]["settings"]
        assert "ticket" not in read(call("work_guide",scene="reason"))
        cfg=send("context_mode","track",cfg["tag"])["fieldwork"]["settings"]
        cfg=send("context_auto","on",cfg["tag"])["fieldwork"]["settings"]
        assert "work_guide" in str(simulate_start())
        ticket=read(call("work_guide",scene="verify"))["ticket"]
        assert read(call("work_observe",scene="verify",ticket=ticket))["recorded"]
        assert not read(call("work_observe",scene="verify",ticket=ticket))["recorded"]
        assert call("work_ready")["isError"]
        original=send("companion_enable")["tasks"]
        assert "work_start" in str(simulate_start())
        key=read(call("work_ready"))["ticket"]
        draft=read(call("work_start",kind="fix",ticket=key))
        assert call("work_start",kind="fix",ticket=key)["isError"]
        tips=0
        for rev,event in enumerate(("tested","deliver","change","tested","deliver","verify","accept"),1):
            step=read(call("work_step",handle=draft["handle"],rev=rev,event=event))
            assert step["rev"]==rev+1
            tips+=int("suggestion" in step)
        assert tips==1 and step["state"]=="accepted"
        view=send("view")
        assert view["tasks"]==original and len(view["companion"]["drafts"])==1
        assert view["companion"]["drafts"][0]["progress"]==dict(
            round=2,start=4,last=8,marks=dict(tested=5,deliver=6,verify=7,accept=8))
        assert call("work_step",handle=draft["handle"],rev=8,event="finish")["isError"]
        cfg=send("context_mode","off",cfg["tag"])
        assert call("work_ready")["isError"]
        print("Companion MCP: 7 attributed steps, 1 suggestion, no automatic acceptance, revocation OK")
        assert call("work_observe",scene="verify",ticket=ticket)["isError"] and not simulate_start()
        print("Real work coaching MCP: scoped guide, separate tracking, duplicate and revocation OK")
        print("Real Codex MCP read, denied write, choice, stale revision, correction and revocation OK")
        print("Direct hook command OK. No model turn or automatic trust.")
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        # Windows may briefly keep a child process's working directory open.
        time.sleep(1)


if __name__=="__main__":
    if sys.argv[1:]==["--first-work"]:
        for external in (False,True):
            with TemporaryDirectory(prefix="ahp-first-") as folder:
                probe(Path(folder).resolve(),global_probe=external,first=True)
        sys.exit(0)
    with TemporaryDirectory(prefix="ahp-codex-") as folder:
        probe(Path(folder).resolve(),sys.argv[1:]==["--check-registration"],sys.argv[1:]==["--work-smoke"],
              sys.argv[1:] in (["--global"],["--signals"],["--delivery"]),signals=sys.argv[1:]==["--signals"],
              delivery=sys.argv[1:]==["--delivery"])
