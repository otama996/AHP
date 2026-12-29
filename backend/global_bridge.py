"""User-level, write-only subset. Session grants come only from a reviewed startup hook."""
from copy import deepcopy
import json
import sys
from pathlib import Path

import coach
from coach_bridge import TOOLS,ROOT,rpc
import global_access

PUBLIC=[]
for source in TOOLS:
    if source["name"] not in ("work_ready","work_start","work_step"):
        continue
    spec=deepcopy(source)
    schema=spec["inputSchema"]
    schema["properties"]["session"]=dict(type="string",pattern="^[a-f0-9]{32}$")
    schema["required"].append("session")
    if spec["name"]=="work_start":
        spec["description"]+=" When delivering an actual check, call work_step with tested_and_deliver before the final reply."
    if spec["name"]=="work_step":
        schema["properties"]["event"]["enum"].append("tested_and_deliver")
        spec["description"]=(
            "Report observed work. For an actual check AND delivery of its result now, "
            "use tested_and_deliver once before the final response. Use tested for a check alone, "
            "deliver for delivery alone or after tested. Never infer user verification or acceptance. "
            "If a suggestion is returned, apply it once to this task without quoting the instruction.")
    PUBLIC.append(spec)


def dispatch(store,name,args):
    return global_access.invoke(store,name,args,coach.now())


def tool_context(message):
    """Only host metadata, never the model's tool arguments, can identify a turn."""
    params=message.get("params") if isinstance(message,dict) else None
    meta=params.get("_meta") if isinstance(params,dict) else None
    if not isinstance(meta,dict):
        return None
    fields=meta.get("x-codex-turn-metadata")
    if not isinstance(fields,dict) or fields.get("subagent_kind") or fields.get("parent_thread_id"):
        return None
    thread,turn=meta.get("threadId"),fields.get("turn_id")
    if all(isinstance(v,str) and 0<len(v)<=200 and v.isprintable() and v==v.strip() for v in (thread,turn)):
        return thread,turn
    return None


def handle(message,store):
    context=tool_context(message)
    def call(db,name,args):
        return global_access.invoke(db,name,args,coach.now(),context=context)
    return rpc(message,store,tools=PUBLIC,dispatch=call)


def registration():
    if len(sys.argv)<3:
        return None
    try:
        record=json.loads(Path(sys.argv[1]).read_bytes())
        return record if record["version"]==sys.argv[2] else None
    except (KeyError,TypeError,ValueError,OSError):
        return None


def check_input(raw,expected):
    if len(raw)>2_000_000:
        return {}
    event=json.loads(raw)
    if not isinstance(event,dict) or event.get("hook_event_name")!=expected:
        return {}
    kept={k:event[k] for k in ("hook_event_name","session_id","turn_id","cwd","permission_mode",
                               "agent_id","stop_hook_active") if k in event}
    if expected=="PostToolUse":
        if event.get("tool_name") not in ("Bash","apply_patch"):
            return {}
        kept["tool_name"]=event["tool_name"]
    return kept


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv)==4 and sys.argv[3] in ("UserPromptSubmit","Stop","PostToolUse"):
        try:
            name=sys.argv[3]
            event=check_input(sys.stdin.buffer.read(2_000_001),name)
            record=registration() or {}
            checks=record.get("checks",{})
            activity=("PostToolUse" in record.get("activity",{}) and
                      {"UserPromptSubmit","Stop"}.issubset(checks))
            allowed=activity if name=="PostToolUse" else name in checks
            result=global_access.turn_check.checkpoint(coach.local_store(ROOT),event,ROOT,coach.now(),
                                                       activity=activity) if event and allowed else {}
        except Exception:
            result={}
        print(json.dumps(result,ensure_ascii=False))
        return
    if sys.argv[3:]==["hook"]:
        try:
            record=registration()
            if not record:
                raise PermissionError
            checks={"UserPromptSubmit","Stop"}.issubset(record.get("checks",{}))
            result=global_access.launch(coach.local_store(ROOT),json.loads(sys.stdin.read(65537)),ROOT,coach.now(),
                                        checks=checks)
        except Exception:
            result={}
        print(json.dumps(result,ensure_ascii=False))
        return
    for line in sys.stdin:
        try:
            if not registration():
                return
            result=handle(json.loads(line),coach.local_store(ROOT))
        except Exception:
            result=dict(jsonrpc="2.0",id=None,error=dict(code=-32603,message="Unavailable"))
        if result is not None:
            print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
