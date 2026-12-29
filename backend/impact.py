"""M7 local outcomes. Separate task facts, measured assessments and optional self-reports."""
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from assessment_bank import PRE
from partner import CARDS, STYLES, Partner
import transfer

CONFIG = """CREATE TABLE IF NOT EXISTS impact_v1(
 scope TEXT PRIMARY KEY, rev INTEGER NOT NULL, enabled INTEGER NOT NULL,
 adapt INTEGER NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL)"""
NOTES = """CREATE TABLE IF NOT EXISTS impact_notes_v1(
 scope TEXT NOT NULL, task TEXT NOT NULL, report TEXT NOT NULL, updated TEXT NOT NULL,
 PRIMARY KEY(scope,task), FOREIGN KEY(scope,task) REFERENCES tasks(scope,id))"""
WEEK = timedelta(days=7)
KINDS = ("build","study","work","other")
WINDOWS = (7,28,90)
MIN_N = 3


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    kind: Literal["build","study","work","other"]
    approach: Literal["solo","first","assisted","unknown"] = "unknown"
    checked: Literal["yes","no","unknown"] = "unknown"
    minutes: int | None = Field(None, ge=1, le=10080)
    turns: int | None = Field(None, ge=1, le=999)
    reuse: Literal["alone","guided","no","unknown"] = "unknown"
    applied: Literal["alone","guided","no","unknown"] = "unknown"


def config(db, scope):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='impact_v1'").fetchone():
        return db.execute("SELECT * FROM impact_v1 WHERE scope=?",(scope,)).fetchone()


def erase(db, scope):
    if config(db,scope):
        db.execute("DELETE FROM impact_notes_v1 WHERE scope=?",(scope,))
        db.execute("DELETE FROM impact_v1 WHERE scope=?",(scope,))


def disable(db, scope):
    if config(db,scope):
        db.execute("UPDATE impact_v1 SET enabled=0,adapt=0,rev=rev+1 WHERE scope=? AND enabled=1",(scope,))


def stop_adapting(db, scope):
    if config(db,scope):
        db.execute("UPDATE impact_v1 SET adapt=0,rev=rev+1 WHERE scope=? AND adapt=1",(scope,))


def write(db, scope, c, digest, stamp):
    row = config(db,scope)
    rev = row["rev"] if row else 0
    enabled = bool(row and row["enabled"])
    adapt = bool(row and row["adapt"])
    if not c.nonce or c.title or c.criterion or c.plan:
        raise ValueError("Unexpected fields")
    if row and row["nonce"] == c.nonce:
        if row["digest"] != digest:
            raise ValueError("Reused nonce")
        return
    if c.rev != rev:
        raise ValueError("Stale review")
    if c.action == "impact_clear" and not c.task and c.value == "erase-impact":
        erase(db,scope)
        return
    if not enabled and c.action != "impact_enable":
        raise PermissionError
    if c.action == "impact_enable" and not enabled and not c.value and not c.task:
        db.execute(CONFIG)
        db.execute(NOTES)
        enabled = True
    elif c.action == "impact_disable" and not c.task and not c.value:
        enabled = adapt = False
    elif c.action == "impact_adapt" and not c.task and c.value in ("on","off"):
        if c.value=="on" and not Partner(db,scope,stamp).enabled:
            raise PermissionError
        adapt = c.value == "on"
    elif c.action == "impact_remove" and c.task and not c.value:
        if not db.execute("DELETE FROM impact_notes_v1 WHERE scope=? AND task=?",(scope,c.task)).rowcount:
            raise ValueError("Missing report")
    elif c.action == "impact_note":
        item = db.execute("""SELECT e.at FROM tasks t JOIN goals g ON t.goal=g.id AND t.scope=g.scope
          JOIN events e ON t.scope=e.scope AND t.id=e.task AND e.rev=t.rev
          WHERE t.scope=? AND t.id=? AND t.state='done' AND e.action='finish'
          AND g.source IN ('manual','verify-v1')""",(scope,c.task)).fetchone()
        note = Report.model_validate_json(c.value)
        if not item or (note.turns is not None and note.approach not in ("first","assisted")):
            raise ValueError("Invalid report")
        event=db.execute("""SELECT action FROM events WHERE scope=? AND task=?
            AND action IN ('skill_new','skill_bind','skill_unbind') ORDER BY rev DESC LIMIT 1""",
            (scope,c.task)).fetchone()
        linked=event and event["action"] in transfer.BIND
        if not linked and note.applied!="unknown":
            raise ValueError("Missing practice link")
        if linked and "applied" not in note.model_fields_set:
            previous=db.execute("SELECT report FROM impact_notes_v1 WHERE scope=? AND task=?",(scope,c.task)).fetchone()
            if previous:
                note.applied=Report.model_validate_json(previous["report"]).applied
        if linked and note.reuse!="unknown" and note.applied not in ("alone","guided"):
            raise ValueError("Report initial use first")
        age = datetime.fromisoformat(stamp)-datetime.fromisoformat(item["at"])
        if age < timedelta(0) or (note.reuse != "unknown" and age < WEEK):
            raise ValueError("Too early")
        content=note.model_dump_json(exclude=None if linked else {"applied"})
        db.execute("INSERT OR REPLACE INTO impact_notes_v1 VALUES (?,?,?,?)",
                   (scope,c.task,content,stamp))
    else:
        raise ValueError("Unsupported review command")
    db.execute("INSERT OR REPLACE INTO impact_v1 VALUES (?,?,?,?,?,?)",
               (scope,rev+1,int(enabled),int(adapt),c.nonce,digest))


def percent(k,n):
    return round(100*k/n,1) if n else None


def ratio(values):
    return dict(n=len(values),yes=sum(values),value=percent(sum(values),len(values)))


def middle(values):
    return dict(n=len(values),value=median(values) if values else None)


def summarize(items):
    reported = [r["note"] for r in items if r["note"]]
    ai = [n for n in reported if n["approach"] in ("first","assisted")]
    known = [n for n in reported if n["approach"] != "unknown"]
    return dict(tasks=len(items),reported=len(reported),
        ai=len(ai), ids=[r["task"] for r in items],
        minutes=middle([n["minutes"] for n in ai if n["minutes"] is not None]),
        turns=middle([n["turns"] for n in ai if n["turns"] is not None]),
        checked=ratio([n["checked"]=="yes" for n in ai if n["checked"]!="unknown"]),
        solo=ratio([n["approach"]=="solo" for n in known]),
        first=ratio([n["approach"]!="assisted" for n in known]),
        once=ratio([r["revisions"]==0 for r in items]),
        aiOnce=ratio([r["revisions"]==0 for r in items if r["note"]
                      and r["note"]["approach"] in ("first","assisted")]),
        reuse=ratio([n["reuse"]=="alone" for n in reported if n["reuse"]!="unknown"]))


def compare(items, now, days, kind):
    split = now-timedelta(days=days)
    start = split-timedelta(days=days)
    groups = [[],[]]
    for row in items:
        if kind != "all" and (not row["note"] or row["note"]["kind"]!=kind):
            continue
        when = datetime.fromisoformat(row["at"])
        if start < when <= now:
            groups[int(when > split)].append(row)
    prev, cur = map(summarize,groups)
    changes = {}
    for key in ("minutes","turns","checked","solo","first","once","aiOnce","reuse"):
        # A pooled duration comparison mixes e.g. debugging with study.
        if kind=="all" and key in ("minutes","turns"):
            continue
        if min(prev[key]["n"],cur[key]["n"])>=MIN_N:
            changes[key] = round(cur[key]["value"]-prev[key]["value"],1)
    return dict(previous=prev,current=cur,changes=changes,interpretation=interpret(prev,cur,changes,kind))


def interpret(prev,cur,changes,kind):
    if kind=="all":
        return "选择同一个任务类别，再比较 AI 耗时与轮数。"
    if "minutes" not in changes:
        return "两期均需至少 3 条同类 AI 任务耗时记录。"
    if any(3*s[k]["n"]<2*s["ai"] for s in (prev,cur) for k in ("minutes","checked")) or "checked" not in changes:
        return "耗时或核验记录覆盖不足。先补全同类任务的核验记录，再解读效率。"
    if changes["minutes"]<0:
        if changes["checked"]<0 or changes["aiOnce"]<0:
            return "耗时缩短，但核验或首次验收比例也下降了。建议先核对返工记录。"
        return "耗时缩短，已记录的核验和首次验收比例没有下降。仍需排除任务难度变化。"
    return "尚未观察到耗时缩短。可核对对话轮数和验收记录，再选择要调整的步骤。"


def focus_period(sessions, now, days):
    def summarize_period(end):
        rows = [s for s in sessions if end-timedelta(days=days)<datetime.fromisoformat(s["ended"])<=end]
        duration = sum(s["elapsed"] for s in rows)
        breaks = sum(s["interruptions"] for s in rows)
        returns = [t for s in rows for t in s["returns"]]
        return dict(blocks=len(rows),seconds=int(duration),interruptions=breaks,
                    rate=round(breaks*3600/duration,1) if duration>=3600 else None,
                    recovery=middle(returns),refs=[s["seq"] for s in rows])
    return dict(current=summarize_period(now),previous=summarize_period(now-timedelta(days=days)))


def guidance(items, memory):
    if not memory.enabled:
        return []
    tasks = {r["task"]:r for r in items}
    groups = defaultdict(lambda: defaultdict(list))
    trials = memory.history + ([memory.current] if memory.current else [])
    for h in trials:
        if h["task"] in tasks:
            groups[h["method"]][h["style"]].append((tasks[h["task"]],h.get("response","skip")))
    result = []
    for method, variants in groups.items():
        rows, qualified = [], []
        for style, pairs in variants.items():
            due = [r for r,_ in pairs if r["due"]]
            reuse = ratio([r["note"]["reuse"]=="alone" for r in due
                           if r["note"] and r["note"]["reuse"]!="unknown"])
            helpful = ratio([v=="helpful" for _,v in pairs if v!="skip"])
            rows.append(dict(style=style,label=STYLES[style],completed=len(pairs),eligible=len(due),
                             reuse=reuse,helpful=helpful,ids=[r["task"] for r,_ in pairs]))
            if reuse["n"]>=MIN_N and 3*reuse["n"]>=2*len(due):
                qualified.append((reuse["yes"]/reuse["n"],style))
        qualified.sort(reverse=True)
        preferred = None
        if len(qualified)>=2 and qualified[0][0]-qualified[1][0]>=0.2-1e-10:
            preferred = qualified[0][1]
        result.append(dict(method=method,title=CARDS[method][0],rows=rows,preferred=preferred,
                           label=STYLES.get(preferred)))
    return result


def reasoning(growth):
    points = growth.get("points",[])
    reviews = [p for p in points if p["code"]!=PRE]
    series = [dict(label=p["label"],at=p["at"],score=p["score"],transfer=p["transfer"]) for p in points]
    span = None
    if len(points)>=2:
        span = (datetime.fromisoformat(points[-1]["at"])-datetime.fromisoformat(points[0]["at"])).days
    return dict(available=not growth.get("unavailable"),series=series,span=span,
                baseline=growth.get("hasBaseline",False),delta=growth.get("delta"),
                transfer=ratio([p["transfer"] for p in reviews]))


def view(db, scope, state, memory, stamp, sessions=None):
    cfg = config(db,scope)
    if not cfg or not cfg["enabled"]:
        return dict(enabled=False,rev=cfg["rev"] if cfg else 0)
    now = datetime.fromisoformat(stamp)
    notes = {row["task"]:row for row in db.execute("SELECT * FROM impact_notes_v1 WHERE scope=?",(scope,))}
    items = []
    for t in state["tasks"]:
        if t["source"] not in ("manual","verify-v1") or t["state"]!="done":
            continue
        end = t["events"][-1]
        if end["action"]!="finish" or end["rev"]!=t["rev"]:
            continue
        closed = datetime.fromisoformat(end["at"])
        if closed > now:
            continue
        raw = notes.get(t["id"])
        report = Report.model_validate_json(raw["report"]).model_dump() if raw else None
        if report and not t.get("transfer"):
            report.pop("applied",None)
        if report and (closed+WEEK>now or datetime.fromisoformat(raw["updated"])<closed+WEEK):
            report["reuse"]="unknown"
        items.append(dict(task=t["id"],at=end["at"],rev=t["rev"],due=closed+WEEK<=now,
                          dueAt=(closed+WEEK).isoformat(),note=report,updated=raw["updated"] if raw else None,
                          revisions=sum(e["action"]=="revise" for e in t["events"])))
        if t.get("transfer"):
            items[-1]["skill"]=t["transfer"].get("skill","专项方法")
    items.sort(key=lambda r:r["at"],reverse=True)
    windows = {str(days):{k:compare(items,now,days,k) for k in ("all",*KINDS)} for days in WINDOWS}
    extra={}
    if any("skill" in item for item in items):
        extra["transfers"]=transfer.summarize(state["tasks"],items,now,MIN_N)
    return dict(enabled=True,rev=cfg["rev"],version="impact-v1",adapt=bool(cfg["adapt"]),**extra,
                at=stamp,items=items,windows=windows,reasoning=reasoning(state["growth"]),
                focus={str(d):focus_period(sessions,now,d) for d in WINDOWS} if sessions is not None else None,
                guidance=guidance(items,memory),partner=memory.enabled)
