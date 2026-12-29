"""Opt-in work drafts. The model can suggest events but never approve a result."""
from hashlib import sha256
import json
import re
from uuid import uuid4

import fieldwork
import first_work
import long_term
import contextual
import advice_review
import work_signals
import delivery_cue
from routine import local_day

KINDS={"build":"开发实现","fix":"排查修复","compare":"方案对比","review":"检查验证","write":"内容制作"}
# Input state, output state, attributed actor, display label, ledger transition, possible nudge
STEPS={
    "request":(None,"active","user","提出交付要求","create",None),
    "compare":("active","active","user","比较不同解释",None,"reason"),
    "pause":("active","paused","user","明确暂停任务","interrupt",None),
    "resume":("paused","active","user","回到这项任务","resume","return"),
    "tested":("active","active","assistant","报告实际检查结果",None,None),
    "deliver":("active","review","assistant","交付可核验结果","submit",None),
    "verify":("review","review","user","报告亲自核验结果",None,"verify"),
    "change":("review","active","user","要求修正已交付内容","revise","revise"),
    "accept":("review","accepted","user","明确表示通过，待本机确认",None,None),
}
CONFIG="""CREATE TABLE IF NOT EXISTS companion_config_v1(
 scope TEXT PRIMARY KEY, enabled INTEGER NOT NULL, muted INTEGER NOT NULL,
 tag TEXT NOT NULL, seed TEXT NOT NULL)"""
DRAFTS="""CREATE TABLE IF NOT EXISTS companion_drafts_v1(
 scope TEXT NOT NULL, id TEXT NOT NULL, handle TEXT, rev INTEGER NOT NULL,
 kind TEXT NOT NULL, log TEXT NOT NULL, nudged INTEGER NOT NULL,
 PRIMARY KEY(scope,id), UNIQUE(scope,handle))"""


def uid():
    return uuid4().hex


def settings(db,scope):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='companion_config_v1'").fetchone():
        row=db.execute("SELECT * FROM companion_config_v1 WHERE scope=?",(scope,)).fetchone()
        if row:
            return dict(row)
    return dict(enabled=0,muted=0,tag="",seed="")


def disable(db,scope,erase=False):
    first_work.close(db,scope)
    contextual.reset(db,scope,erase=erase)
    delivery_cue.configure(db,scope,False,erase=erase)
    if not settings(db,scope)["tag"]:
        return
    if erase:
        db.execute("DELETE FROM companion_drafts_v1 WHERE scope=?",(scope,))
        db.execute("DELETE FROM companion_config_v1 WHERE scope=?",(scope,))
    else:
        db.execute("UPDATE companion_drafts_v1 SET handle=NULL WHERE scope=?",(scope,))
        db.execute("UPDATE companion_config_v1 SET enabled=0,tag=?,seed=? WHERE scope=?",(uid(),uid(),scope))


def describe(event):
    _,_,actor,label,_,_=STEPS[event["event"]]
    return dict(**event,actor=actor,label=label)


def view(db,scope,stamp):
    cfg=settings(db,scope)
    data=dict(enabled=bool(cfg["enabled"]),muted=bool(cfg["muted"]),tag=cfg["tag"],
              deliveryTips=delivery_cue.enabled(db,scope),
              kinds=KINDS,drafts=[],coaching=contextual.view(db,scope,cfg,stamp),
              first=first_work.view(db,scope,cfg,stamp))
    if cfg["tag"]:
        show_round=not fieldwork.assessing(db,scope)
        rows=db.execute("SELECT * FROM companion_drafts_v1 WHERE scope=? ORDER BY rowid DESC",(scope,))
        for row in rows:
            log=json.loads(row["log"])
            data["drafts"].append(dict(id=row["id"],kind=row["kind"],rev=row["rev"],
                linked=bool(row["handle"]) and (bool(cfg["enabled"]) or
                    (data["first"]["phase"]=="draft" and data["first"]["draft"]==row["id"])),
                state=STEPS[log[-1]["event"]][1],
                events=[describe(e) for e in log]))
            if show_round and data["drafts"][-1]["linked"]:
                data["drafts"][-1]["progress"]=work_signals.current(log)
        if show_round and data["deliveryTips"]:
            delivery_cue.annotate(db,scope,data["drafts"],stamp)
    return data


def serial(log):
    return json.dumps(log,separators=(",",":"))


def invoke(db,scope,name,args,stamp,*,seed=None,project=""):
    cfg=settings(db,scope)
    if not cfg["enabled"] and seed is None and not project:
        return first_work.invoke(db,scope,name,args,stamp)
    if not cfg["enabled"] or fieldwork.allowed(db,scope)["mode"]!="track" or not isinstance(args,dict):
        raise PermissionError
    return record(db,scope,name,args,stamp,muted=cfg["muted"],seed=seed,project=project)


def record(db,scope,name,args,stamp,*,muted,seed,project):
    key=seed or settings(db,scope)["seed"]
    ticket=sha256(f'{scope}/{key}/{local_day(stamp)}'.encode()).hexdigest()
    if name=="work_ready" and args=={}:
        return dict(ticket=ticket)
    if name=="work_start" and set(args)=={"kind","ticket"}:
        if args["ticket"]!=ticket or not isinstance(args["kind"],str) or args["kind"] not in KINDS:
            raise ValueError
        handle=uid()
        log=[dict(event="request",at=stamp)]
        draft=uid()
        suggestion=None if muted else contextual.suggest(db,scope,draft,project,args["kind"],"request",stamp,None)
        db.execute("INSERT INTO companion_drafts_v1 VALUES(?,?,?,?,?,?,?)",
                   (scope,draft,handle,1,args["kind"],serial(log),int(bool(suggestion))))
        if not muted and not contextual.state(db,scope)["enabled"]:
            delivery_cue.begin(db,scope,draft)
        if seed is None:
            db.execute("UPDATE companion_config_v1 SET seed=? WHERE scope=?",(uid(),scope))
        result=dict(handle=handle,rev=1,state="active")
        if suggestion:
            result["suggestion"]=suggestion
        return result
    if (name!="work_step" or set(args)!={"handle","rev","event"} or type(args["rev"]) is not int
            or not isinstance(args["handle"],str) or not isinstance(args["event"],str)
            or args["event"] not in STEPS or args["event"]=="request"):
        raise ValueError
    row=db.execute("SELECT * FROM companion_drafts_v1 WHERE scope=? AND handle=?",
                   (scope,args["handle"])).fetchone()
    if not row:
        raise PermissionError
    if seed is None and db.execute("SELECT 1 FROM sqlite_master WHERE name='hub_routes'").fetchone() and db.execute(
            "SELECT 1 FROM hub_routes WHERE scope=? AND draft=?",(scope,row["id"])).fetchone():
        raise PermissionError
    log=json.loads(row["log"])
    if args["rev"]!=len(log):
        raise PermissionError
    event=args["event"]
    before,state,_,_,_,scene=STEPS[event]
    if (STEPS[log[-1]["event"]][1]!=before or stamp<log[-1]["at"] or len(log)>=200
            or event==log[-1]["event"]):
        raise ValueError("Stale or invalid work step")
    suggestion=None
    if not muted and not row["nudged"]:
        suggestion=contextual.suggest(db,scope,row["id"],project,row["kind"],event,stamp,
                                      fieldwork.SCENES[scene][1] if scene else None,position=len(log)+1,
                                      started=log[0]["at"],log=log)
        if event=="deliver" and not suggestion and not contextual.state(db,scope)["enabled"]:
            suggestion=delivery_cue.offer(db,scope,row,log,stamp)
    log.append(dict(event=event,at=stamp))
    result=dict(rev=len(log),state=state)
    if suggestion:
        result["suggestion"]=suggestion
    db.execute("UPDATE companion_drafts_v1 SET rev=?,log=?,nudged=? WHERE scope=? AND id=?",
               (row["rev"]+1,serial(log),int(bool(suggestion or row["nudged"])),scope,row["id"]))
    return result


def materialize(db,scope,row,log,c,stamp):
    """Materialize the confirmed timeline atomically, keeping the original event provenance."""
    finish=c.action=="companion_confirm"
    state=STEPS[log[-1]["event"]][1]
    if stamp<log[-1]["at"] or (finish and state not in ("review","accepted")):
        raise ValueError("Check delivery first")
    state="done" if finish else {"accepted":"review","paused":"interrupted"}.get(state,state)
    task=uid()
    title=c.title or f'Codex · {KINDS[row["kind"]]} · {row["id"][:6]}'
    db.execute("INSERT INTO goals VALUES(?,?,?,?,?,?)",
               (scope,task,title,"本人对照交付要求核验","manual",state))
    transitions=[(STEPS[e["event"]][4],e) for e in log if STEPS[e["event"]][4]]
    db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)",(scope,task,task,state,len(transitions)+int(finish),log[0]["at"]))
    long_term.link(db,scope,row["id"],task)
    advice_review.link(db,scope,row["id"],task)
    for rev,(action,e) in enumerate(transitions,1):
        detail=describe(e)
        payload=dict(value=detail["label"],actor=detail["actor"])
        if rev==1:
            payload["timeline"]=[describe(a) for a in log]
            payload["kind"]=row["kind"]
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
                   (scope,uid(),task,rev,action,json.dumps(payload,ensure_ascii=False),e["at"],"codex"))
        if action=="revise":
            db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",
                       (scope,task,rev,action,detail["label"],"confirmed_context"))
    if not finish:
        return
    rev=len(transitions)+1
    note="本人核对伴随记录和实际交付后确认通过"
    db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
               (scope,c.nonce,task,rev,"finish",json.dumps(dict(value=note),ensure_ascii=False),stamp,"app"))
    db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",(scope,task,rev,"finish",note,"self_report"))


def confirm_selected(db,scope,c,stamp):
    """One explicit app confirmation, fixed revisions, one ledger transaction."""
    import work_check
    if (c.task or c.rev or not settings(db,scope)["enabled"] or first_work.current(db,scope)
            or fieldwork.assessing(db,scope)):
        raise PermissionError
    selections=c.value.split(",")
    if not 2<=len(selections)<=5:
        raise ValueError("Select two to five drafts")
    chosen={}
    for item in selections:
        if not re.fullmatch(r"[0-9a-f]{32}:[1-9][0-9]{0,6}",item):
            raise ValueError("Invalid draft selection")
        task,revision=item.split(":")
        row=db.execute("""SELECT * FROM companion_drafts_v1
            WHERE scope=? AND id=? AND rev=? AND handle IS NOT NULL""",
            (scope,task,int(revision))).fetchone()
        if task in chosen or not row:
            raise ValueError("Duplicate or stale draft")
        timeline,_=work_check.inspect(row["log"],False,stamp)
        if (STEPS[timeline[-1]["event"]][1] not in ("review","accepted")
                or not work_signals.current(timeline)["marks"].get("deliver")):
            raise ValueError("Current delivery required")
        chosen[task]=int(revision)
    for i,(task,rev) in enumerate(chosen.items()):
        single=c.model_copy(update=dict(action="companion_confirm",value="confirm",task=task,rev=rev,
                                        nonce=c.nonce if not i else uid()))
        change(db,scope,single,stamp)


def change(db,scope,c,stamp):
    cfg=settings(db,scope)
    if (not c.nonce or c.plan!=cfg["tag"] or c.criterion or
            (c.title and c.action not in ("companion_confirm","companion_adopt"))):
        raise ValueError("Stale configuration")
    if c.action=="companion_confirm_many":
        return confirm_selected(db,scope,c,stamp)
    if not c.task:
        if c.rev:
            raise ValueError
        if c.action=="companion_enable" and not c.value and not cfg["enabled"]:
            if first_work.current(db,scope):
                raise PermissionError
            if fieldwork.allowed(db,scope)["mode"]!="track":
                raise PermissionError
            db.execute(CONFIG)
            db.execute(DRAFTS)
            db.execute("""INSERT INTO companion_config_v1 VALUES(?,1,?,?,?)
                          ON CONFLICT(scope) DO UPDATE SET enabled=1,tag=excluded.tag,seed=excluded.seed""",
                       (scope,cfg["muted"],uid(),uid()))
        elif c.action=="companion_delivery" and cfg["enabled"] and c.value in ("on","off"):
            on=c.value=="on"
            if delivery_cue.enabled(db,scope)==on:
                raise ValueError("Stale delivery preference")
            if on and (cfg["muted"] or contextual.state(db,scope)["enabled"] or
                       first_work.current(db,scope) or fieldwork.allowed(db,scope)["mode"]!="track"):
                raise PermissionError
            delivery_cue.configure(db,scope,on)
            db.execute("UPDATE companion_config_v1 SET tag=? WHERE scope=?",(uid(),scope))
        elif c.action=="companion_disable" and not c.value:
            disable(db,scope)
        elif c.action=="companion_clear" and c.value=="erase-drafts" and cfg["tag"]:
            # Retain only an off switch with a fresh version to reject stale enable commands.
            disable(db,scope)
            db.execute("DELETE FROM companion_drafts_v1 WHERE scope=?",(scope,))
            db.execute("UPDATE companion_config_v1 SET muted=0 WHERE scope=?",(scope,))
        elif c.action=="companion_mute" and cfg["enabled"] and c.value in ("on","off"):
            db.execute("UPDATE companion_config_v1 SET muted=?,tag=?,seed=? WHERE scope=?",
                       (int(c.value=="on"),uid(),uid(),scope))
        else:
            raise ValueError
        return
    if not cfg["tag"]:
        raise ValueError
    row=db.execute("SELECT * FROM companion_drafts_v1 WHERE scope=? AND id=? AND rev=?",
                   (scope,c.task,c.rev)).fetchone()
    if not row:
        raise ValueError("Stale draft")
    log=json.loads(row["log"])
    if c.action in ("companion_undo","companion_kind","companion_remove"):
        contextual.withdraw(db,scope,draft=row["id"])
        delivery_cue.forget(db,scope,row["id"])
    if (c.action,c.value) in (("companion_confirm","confirm"),("companion_adopt","adopt")):
        materialize(db,scope,row,log,c,stamp)
    elif c.action=="companion_undo" and not c.value and len(log)>1:
        first_work.close(db,scope,draft=c.task)
        db.execute("UPDATE companion_drafts_v1 SET handle=NULL,log=?,rev=rev+1 WHERE scope=? AND id=?",
                   (serial(log[:-1]),scope,c.task))
        return
    elif c.action=="companion_kind" and c.value in KINDS:
        db.execute("UPDATE companion_drafts_v1 SET kind=?,rev=rev+1 WHERE scope=? AND id=?",
                   (c.value,scope,c.task))
        return
    elif c.action!="companion_remove" or c.value!="discard":
        raise ValueError("Invalid draft operation")
    first_work.close(db,scope,draft=c.task)
    db.execute("DELETE FROM companion_drafts_v1 WHERE scope=? AND id=?",(scope,c.task))
