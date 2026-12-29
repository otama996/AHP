"""AHP Codex stdio bridge. No report, transcript, free text, or arbitrary storage access."""
import json
import sys
from pathlib import Path

from coach import Command, MODES, local_store, LESSON
from training import exercise
import coach
import partner
import focus
import fieldwork
import companion
import first_work

ROOT=Path(__file__).resolve().parents[1]
PROTOCOLS=("2025-11-25","2025-06-18","2025-03-26","2024-11-05")


def tool(name,description,properties):
    return dict(name=name,description=description,
                inputSchema=dict(type="object",properties=properties,
                                 required=list(properties),additionalProperties=False),
                annotations=dict(readOnlyHint=name in ("partner_guide","coach_status","work_guide","work_ready"),destructiveHint=False,openWorldHint=False))


TOOLS=[
    tool("partner_guide","Read the explicitly shared AHP practice instructions only. No observations or history.",{}),
    tool("coach_status","Read only AHP coach preference, aggregate counts and active reasoning question.",{}),
    tool("coach_respond","Record a user's explicit A/B/C choice or requested hint for the current exercise.",
         dict(task=dict(type="string",pattern="^[a-f0-9]{32}$"),rev=dict(type="integer",minimum=1),
              choice=dict(type="string",enum=["A","B","C","hint"]))),
    tool("work_guide","Get one local contextual suggestion for an authorized real task. No user text.",
         dict(scene=dict(type="string",enum=list(fieldwork.SCENES)))),
    tool("work_ready","Check separate work draft consent before a new user-requested deliverable. No lists or text.",{}),
    tool("work_start","Create one pending draft only for a concrete new user request. Never for questions or assistant suggestions.",
         dict(kind=dict(type="string",enum=list(companion.KINDS)),ticket=dict(type="string",pattern="^[a-f0-9]{64}$"))),
    tool("work_step","One directly observed event for this draft. Assistant: tested, deliver. User: compare, pause, resume, verify, change, accept. Never approve on behalf of a user.",
         dict(handle=dict(type="string",pattern="^[a-f0-9]{32}$"),rev=dict(type="integer",minimum=1),
              event=dict(type="string",enum=[k for k in companion.STEPS if k!="request"]))),
    tool("work_observe","Only record a directly observed user behavior matching work_guide.onlyIf. Never record an AI action.",
         dict(scene=dict(type="string",enum=list(fieldwork.SCENES)),ticket=dict(type="string",pattern="^[a-f0-9]{64}$")))
]


def brief(db,store):
    settings=store.settings(db)
    if not settings["enabled"] or not settings["share"]:
        raise PermissionError
    rows=db.execute("""SELECT t.id,t.rev,t.state FROM tasks t JOIN goals g
      ON t.scope=g.scope AND t.goal=g.id WHERE t.scope=? AND g.source=?
      AND t.state IN ('active','paused','interrupted','done') ORDER BY t.created DESC""",
      (store.scope,LESSON)).fetchall()
    result=dict(preference=MODES[settings["mode"]],canAnswer=settings["share"]==2,
                completed=sum(r["state"]=="done" for r in rows))
    if rows:
        t=rows[0]
        events=db.execute("SELECT action,payload FROM events WHERE scope=? AND task=? ORDER BY rev",
                          (store.scope,t["id"])).fetchall()
        result["state"]=t["state"]
        if t["state"] in ("active","done"):
            result["lesson"]=exercise(events)
            if t["state"]=="active":
                result.update(task=t["id"],rev=t["rev"])
            if events[-1]["action"] in ("hint","answer"):
                result["feedback"]=json.loads(events[-1]["payload"])["feedback"]
    return result


def invoke(store,name,args):
    if not store.path.is_file():
        raise PermissionError
    with store.tx() as db:
        if name in ("work_ready","work_start","work_step"):
            if not store.settings(db)["enabled"]:
                raise PermissionError
            return companion.invoke(db,store.scope,name,args,coach.now())
        if name in ("work_guide","work_observe"):
            if not store.settings(db)["enabled"]:
                raise PermissionError
            cfg=companion.settings(db,store.scope)
            if cfg["enabled"] and cfg["muted"] and name=="work_guide":
                raise PermissionError
            return fieldwork.dialogue(db,store.scope,name,args,coach.now())
        if name=="partner_guide" and args=={}:
            flags=store.settings(db)
            if not flags["enabled"] or not flags["share"]:
                raise PermissionError
            p=partner.Partner(db,store.scope,coach.now())
            if (not p.enabled or not p.until or not p.current
                    or not focus.eligible(db,store.scope,p.current["task"])
                    or focus.assessing(db,store.scope)):
                raise PermissionError
            return partner.guide(p.current["method"],p.current["style"])
        status=brief(db,store)
        if name=="coach_status" and args=={}:
            return status
        if name!="coach_respond" or not isinstance(args,dict) or set(args)!={"task","rev","choice"}:
            raise ValueError
        if (type(args["rev"]) is not int or not status["canAnswer"] or status.get("state")!="active"
                or status["task"]!=args["task"] or status["rev"]!=args["rev"]):
            raise PermissionError
        choice=args["choice"]
        action="hint" if choice=="hint" else "answer"
        value={"A":"0","B":"1","C":"2","hint":""}[choice]
        cmd=Command(action=action,value=value,task=args["task"],rev=args["rev"],
                    nonce=f'mcp-{args["task"]}-{args["rev"]}')
        store.apply(db,cmd,"codex",())
        return brief(db,store)


def rpc(message,store,*,tools=TOOLS,dispatch=invoke):
    if not isinstance(message,dict) or message.get("jsonrpc")!="2.0":
        return dict(jsonrpc="2.0",id=None,error=dict(code=-32600,message="Invalid Request"))
    if "id" not in message:
        return None
    request_id=message["id"]
    method=message.get("method")
    params=message.get("params",{})
    if method=="initialize":
        version=params.get("protocolVersion")
        result=dict(protocolVersion=version if version in PROTOCOLS else PROTOCOLS[0],
                    capabilities={"tools":{"listChanged":False}},serverInfo={"name":"ahp","version":"6.0"})
    elif method=="ping":
        result={}
    elif method=="tools/list":
        result={"tools":tools}
    elif method=="tools/call":
        try:
            value=dispatch(store,params["name"],params.get("arguments",{}))
            result=dict(isError=False,content=[dict(type="text",text=json.dumps(value,ensure_ascii=False))])
        except Exception:
            result=dict(isError=True,content=[dict(type="text",text="Unavailable, stale or not authorized. Check AHP coach settings.")])
    else:
        return dict(jsonrpc="2.0",id=request_id,error=dict(code=-32601,message="Method not found"))
    return dict(jsonrpc="2.0",id=request_id,result=result)


def session_start(store,event,root):
    # Ignore transcript_path, prompt, and session identifiers. No file follows or logging.
    if (event.get("hook_event_name")!="SessionStart" or not event.get("cwd")
            or Path(event["cwd"]).resolve()!=root or not store.path.is_file()):
        return {}
    with store.tx() as db:
        flags=store.settings(db)
        trial=first_work.current(db,store.scope)
        if (flags["enabled"] and trial and not trial["project"] and not event.get("agent_id")
                and event.get("source") in ("startup","resume")
                and first_work.phase(db,store.scope,trial,coach.now()) in ("ready","draft")):
            first_work.activate(db,store.scope,coach.now())
            return {"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":
                "AHP 本项目仅试用一项工作，最长 24 小时。仅明确的新交付请求使用 work_ready、work_start，"
                "同一任务凭 handle 和最新 rev 调 work_step。不要记录闲聊、假设、敏感内容或用户拒绝的任务。"
                "不传正文，不代替用户验收，实际检查 tested、交付 deliver。只在返回 suggestion 时融入一次，失败静默跳过。"}}
        if flags["enabled"] and fieldwork.settings(db,store.scope)["auto"]:
            try:
                fieldwork.allowed(db,store.scope)
            except PermissionError:
                return {}
            if companion.settings(db,store.scope)["enabled"]:
                return {"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":
                    "本项目已选择 AHP 真实工作伴随。普通问答、闲聊、假设、敏感信息或用户拒绝时跳过。"
                    "对用户明确要求的新交付物先调用 work_ready，凭新 ticket 用 work_start 创建一份草稿，"
                    "不传正文。仅同一任务用 handle 和最新 rev 调用 work_step，勿重复建单。"
                    "助手实际检查用 tested、交付用 deliver。用户比较解释用 compare、暂停 pause、恢复 resume、"
                    "亲自核验 verify、明确返工 change、明确验收 accept。禁止用 AI 行为代替用户行为。"
                    "只有收到 suggestion 才自然融入一次建议，不用 work_guide 或 work_observe 重复提示和记录。"
                    "不要求答题或确认，继续正常工作。授权拒绝、归属不明或工具失败就静默跳过。"}}
            preference=""
            if flags["share"] and flags["hooks"] and flags["mode"]!="quiet":
                preference="仅当用户另行主动要求推理练习时，重新调用 coach_status 核对偏好。"
            return {"hookSpecificOutput":{"hookEventName":"SessionStart",
                "additionalContext":"本项目已选择 AHP 随工作引导。仅在明确的任务决策点调用 work_guide 复核授权。"
                "scene 可选 scope 明确范围、reason 检验解释、verify 核验、revise 返工、return 恢复。"
                "不传正文。每项任务最多融入一条建议，继续交付，不出题、不要求回应。仅当工具返回 ticket 且本轮用户"
                "实际行为符合 onlyIf 时才用同一 scene 和 ticket 调用 work_observe。不要记录助手的行为或推断。"
                "用户拒绝、工具不可用或拒绝授权时静默跳过。"+preference}}
        if not (flags["enabled"] and flags["share"] and flags["hooks"]):
            return {}
        if flags["mode"]=="quiet":
            return {}
        return {"hookSpecificOutput":{"hookEventName":"SessionStart",
            "additionalContext":"仅在用户主动请求 AHP 教练时，按最新授权重新调用 coach_status。"
                                "本次启动时的偏好为"+MODES[flags["mode"]]+"。不要主动采集或改变普通任务流程。"}}


def main(root):
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:]==["hook"]:
        try:
            event=json.loads(sys.stdin.read(65537))
            result=session_start(local_store(root),event,root)
        except Exception:
            result={}
        print(json.dumps(result,ensure_ascii=False))
        return
    for line in sys.stdin:
        try:
            response=rpc(json.loads(line),local_store(root))
        except Exception:
            response=dict(jsonrpc="2.0",id=None,error=dict(code=-32603,message="Unavailable"))
        if response is not None:
            print(json.dumps(response,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main(ROOT)
