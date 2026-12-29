"""Real-task coaching. No chat text, titles, paths or prompts in the dialogue ledger."""
from datetime import datetime,timedelta
from hashlib import sha256
from uuid import uuid4

from partner import locked
from routine import local_day
from transfer import REAL

# The model chooses an observed situation, never a score or an arbitrary payload.
SCENES={
    "scope":("明确验收条件","把这次要交付的结果和一条能直接检查的通过条件放在一起。","用户给出了可检查的通过条件"),
    "reason":("核对因果","先保留一个替代解释，找一项能区分两种解释的观察。","用户比较了不同解释或提出了区分方法"),
    "verify":("独立核验","用同一份输入对照修改前后结果，写清实际差异。","用户报告了实际核验结果"),
    "revise":("减少返工","圈定未通过的部分，保留已核验内容，只复查这次变化和受影响的边界。","用户限定了修订范围和保留项"),
    "return":("恢复专注","先接回中断前的最后一步，只推进这一个可验收结果。","用户回到原任务并完成了下一步"),
}
CONFIG="""CREATE TABLE IF NOT EXISTS work_context_v1(
 scope TEXT PRIMARY KEY, mode TEXT NOT NULL, auto INTEGER NOT NULL, tag TEXT NOT NULL)"""
LOG="""CREATE TABLE IF NOT EXISTS work_observations_v1(
 scope TEXT NOT NULL, day TEXT NOT NULL, scene TEXT NOT NULL, at TEXT NOT NULL, id TEXT NOT NULL,
 PRIMARY KEY(scope,day,scene), UNIQUE(scope,id))"""


def settings(db,scope):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_context_v1'").fetchone():
        row=db.execute("SELECT mode,auto,tag FROM work_context_v1 WHERE scope=?",(scope,)).fetchone()
        if row:
            return dict(row)
    return dict(mode="off",auto=0,tag="")


def disable(db,scope):
    if settings(db,scope)["mode"]!="off":
        db.execute("UPDATE work_context_v1 SET mode='off',auto=0,tag=? WHERE scope=?",(uuid4().hex,scope))


def erase(db,scope):
    if settings(db,scope)["tag"]:
        for table in ("work_observations_v1","work_context_v1"):
            db.execute(f"DELETE FROM {table} WHERE scope=?",(scope,))


def change(db,scope,c):
    cfg=settings(db,scope)
    if c.title or c.criterion or c.rev or not c.nonce or c.plan!=cfg["tag"]:
        raise ValueError("Stale context settings")
    if c.action=="context_clear" and c.value=="erase-context" and not c.task:
        erase(db,scope)
        return
    if c.action=="context_mode" and not c.task and c.value in ("off","guide","track"):
        cfg.update(mode=c.value,auto=0)
    elif c.action=="context_auto" and not c.task and cfg["mode"]!="off" and c.value in ("on","off"):
        cfg["auto"]=int(c.value=="on")
    elif c.action=="context_remove" and not c.value and c.task and cfg["tag"]:
        if not db.execute("DELETE FROM work_observations_v1 WHERE scope=? AND id=?",(scope,c.task)).rowcount:
            raise ValueError("Missing observation")
    else:
        raise ValueError("Invalid context operation")
    db.execute(CONFIG)
    db.execute(LOG)
    db.execute("INSERT INTO work_context_v1 VALUES(?,?,?,?) ON CONFLICT(scope) DO UPDATE SET "
               "mode=excluded.mode,auto=excluded.auto,tag=excluded.tag",
               (scope,cfg["mode"],cfg["auto"],uuid4().hex))


def assessing(db,scope):
    return bool(db.execute(
            """SELECT 1 FROM tasks t JOIN goals g ON t.scope=g.scope AND t.goal=g.id
               WHERE t.scope=? AND g.source LIKE 'logic-%' AND t.state IN ('active','paused','interrupted')""",
            (scope,)).fetchone())


def allowed(db,scope):
    cfg=settings(db,scope)
    if cfg["mode"] not in ("guide","track") or assessing(db,scope):
        raise PermissionError
    return cfg


def dialogue(db,scope,name,args,stamp):
    cfg=allowed(db,scope)
    fields={"scene"} if name=="work_guide" else {"scene","ticket"}
    if not isinstance(args,dict) or set(args)!=fields or not isinstance(args["scene"],str) or args["scene"] not in SCENES:
        raise ValueError("Unknown situation")
    scene=args["scene"]
    title,action,signal=SCENES[scene]
    day=local_day(stamp).isoformat()
    ticket=sha256(f'{cfg["tag"]}/{scene}/{day}'.encode()).hexdigest()
    if name=="work_guide":
        result=dict(title=title,action=action,rule="结合眼前任务给出一条具体建议，直接继续工作，不要求答题。")
        if cfg["mode"]=="track":
            result.update(ticket=ticket,onlyIf=signal)
        return result
    if name!="work_observe" or cfg["mode"]!="track" or args["ticket"]!=ticket:
        raise PermissionError
    created=db.execute("INSERT INTO work_observations_v1 VALUES(?,?,?,?,?) "
                       "ON CONFLICT(scope,day,scene) DO NOTHING",(scope,day,scene,stamp,uuid4().hex))
    return dict(recorded=bool(created.rowcount))


def hint(scene,why,tip=None,refs=None):
    label,default,_=SCENES[scene]
    return dict(label=label,tip=tip or default,why=why,refs=refs or [])


def recent_hint(rework,observed):
    # Use outcomes or repeated actions, never infer a weakness from missing data.
    if len(rework)>=2:
        return hint("scope",f"近 28 天有 {len(rework)} 项验收任务经历返工，先用小样确认范围。",
                "先交一个小样，核对最容易返工的一项，再开始批量处理。",rework)
    if observed:
        # Insertion order breaks ties in favour of the latest observation.
        scene=max(observed,key=lambda k:len(observed[k]))
        refs=[f"{day} · {key}" for day,key in observed[scene].items()]
        if len(refs)>=2:
            target={"reason":"verify","verify":"reason","scope":"verify","revise":"scope","return":"scope"}[scene]
            return hint(target,f"近 28 天有 {len(refs)} 天记录了「{SCENES[scene][0]}」，这次可以再多做一步。",
                    refs=refs)


def cue(t,plans,recent):
    if t["state"] in ("interrupted","paused"):
        return hint("return","任务已暂停或中断")
    if t["state"]=="review":
        return hint("verify","等待验收")
    revisions=sum(e["action"]=="revise" for e in t["events"])
    if revisions:
        return hint("revise",f"这项任务已返工 {revisions} 次")
    if any(e["action"]=="resume" for e in t["events"]):
        return hint("return","刚恢复这项任务")
    if t["source"]=="verify-v1":
        return hint("verify","正在核验 AI 方案")
    if recent:
        return recent
    for plan in plans:
        if plan["refs"]:
            return hint("reason" if plan["id"]=="reasoning-v1" else "verify",plan["reason"])
    return hint("scope","任务刚开始")


def view(db,scope,state,plans,stamp):
    today=local_day(stamp)
    first=today-timedelta(days=today.weekday()+7*11)
    cfg=settings(db,scope)
    observations=[]
    since=today-timedelta(days=27)
    rework,observed,pending=[],{},[]
    if cfg["tag"]:
        for r in db.execute("SELECT id,at,scene FROM work_observations_v1 WHERE scope=? AND at<=? "
                            "ORDER BY at DESC,rowid DESC",(scope,stamp)):
            if cfg["mode"]=="track" and local_day(r["at"])>=since:
                observed.setdefault(r["scene"],{})[local_day(r["at"]).isoformat()]=r["id"][:8]
            observations.append(dict(id=r["id"],at=r["at"],label=SCENES[r["scene"]][2]))
    weeks=[dict(start=(first+timedelta(weeks=i)).isoformat(),tasks=0,once=0,redone=0,returns=0,
                observations=0,days=0,refs=[]) for i in range(12)]
    def log(at,kind,key,rev,detail):
        day=local_day(at)
        if first<=day<=today:
            week=weeks[(day-first).days//7]
            week[kind]+=1
            week["refs"].append(dict(day=day.isoformat(),id=key[:8],rev=rev,detail=detail))
            return week
    for r in observations:
        log(r["at"],"observations",r["id"],None,r["label"])
    busy=locked(state["tasks"])
    for t in state["tasks"]:
        if t["source"] not in REAL:
            continue
        if t["state"] in ("active","interrupted","paused","review") and not busy:
            pending.append(t)
        if t["state"]!="done" or not t["events"]:
            continue
        e=t["events"][-1]
        if e["action"]!="finish" or e["rev"]!=t["rev"] or e["at"]>stamp:
            continue
        changes=sum(a["action"]=="revise" for a in t["events"])
        if changes and local_day(e["at"])>=since:
            rework.append(f'{local_day(e["at"])} · {t["id"][:8]} / {t["rev"]}')
        resumed=any(a["action"]=="resume" for a in t["events"])
        detail=(f"返工 {changes} 次后验收" if changes else "首次验收通过")+(" · 恢复后完成" if resumed else "")
        week=log(e["at"],"tasks",t["id"],e["rev"],detail)
        if week:
            week["once"]+=int(not changes)
            week["redone"]+=int(changes>0)
            week["returns"]+=int(resumed)
    recent=recent_hint(rework,observed)
    for t in pending:
        t["cue"]=cue(t,plans,recent)
    for w in weeks:
        w["days"]=len({r["day"] for r in w["refs"]})
    return dict(weeks=weeks,settings=cfg,observations=observations,
                midnight=datetime.combine(today+timedelta(days=1),datetime.min.time()).astimezone().isoformat())
