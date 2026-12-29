"""M18. Read-only, within-project follow-up on opted-in contextual suggestions."""
from datetime import datetime, timedelta
import json

import long_term
from routine import local_day

WEEK = timedelta(days=7)
DDL = (
    "CREATE TABLE IF NOT EXISTS scene_follow(scope TEXT PRIMARY KEY)",
    """CREATE TABLE IF NOT EXISTS scene_cases(
       scope TEXT, offer TEXT, position INTEGER NOT NULL, task TEXT, exposure TEXT,
       PRIMARY KEY(scope,offer), UNIQUE(scope,task),
       FOREIGN KEY(scope,offer) REFERENCES scene_offers(scope,id) ON DELETE CASCADE,
       FOREIGN KEY(scope,task) REFERENCES tasks(scope,id) ON DELETE CASCADE)""",
)


def enabled(db, scope):
    return bool(long_term.exists(db, "scene_follow") and db.execute(
        "SELECT 1 FROM scene_follow WHERE scope=?", (scope,)).fetchone())


def clear(db, scope):
    if long_term.exists(db, "scene_follow"):
        db.execute("DELETE FROM scene_cases WHERE scope=?", (scope,))
        db.execute("DELETE FROM scene_follow WHERE scope=?", (scope,))


def change(db, scope, c, allowed):
    if c.action == "scene_measure" and not c.task:
        if c.value == "start-local" and not enabled(db, scope) and allowed is not None:
            for sql in DDL:
                db.execute(sql)
            db.execute("INSERT INTO scene_follow VALUES(?)", (scope,))
        elif c.value == "stop-delete" and enabled(db, scope):
            clear(db, scope)
        else:
            raise ValueError("Unknown or stale follow-up policy")
        return
    if not enabled(db, scope) or allowed is None or c.task not in allowed:
        raise PermissionError
    if c.action == "scene_exposure" and c.value in ("tried", "seen", "missed", "unknown"):
        result = db.execute("UPDATE scene_cases SET exposure=? WHERE scope=? AND offer=?",
                            (None if c.value=="unknown" else c.value, scope, c.task))
    elif c.action == "scene_untrack" and c.value == "delete-case":
        result = db.execute("DELETE FROM scene_cases WHERE scope=? AND offer=?", (scope, c.task))
    else:
        raise ValueError("Unexpected follow-up command")
    if result.rowcount != 1:
        raise ValueError("Not a tracked suggestion")


def begin(db, scope, offer, position):
    if enabled(db, scope):
        db.execute("INSERT INTO scene_cases(scope,offer,position) VALUES(?,?,?)", (scope, offer, position))


def link(db, scope, draft, task):
    if enabled(db, scope):
        db.execute("""UPDATE scene_cases SET task=? WHERE scope=? AND offer IN
            (SELECT id FROM scene_offers WHERE scope=? AND draft=? AND event IS NOT NULL)""",
                   (task, scope, scope, draft))


def forget(db, scope, offer):
    if enabled(db, scope):
        db.execute("DELETE FROM scene_cases WHERE scope=? AND offer=?", (scope, offer))


def annotate(db, scope, info):
    info["tracking"] = enabled(db, scope)
    if info["tracking"]:
        rows = dict(db.execute("SELECT offer,exposure FROM scene_cases WHERE scope=?", (scope,)))
        for offer in info["history"]:
            if offer["id"] in rows:
                offer["exposure"] = rows[offer["id"]] or "unknown"


def permitted_measure(scope, topic, task, ended, memory, ignored):
    cutoff = memory["cutoffs"].get(topic)
    ref = long_term.reference(scope, topic, task)
    return (not cutoff or ended > datetime.fromisoformat(cutoff)) and (topic, ref) not in ignored


def measure(records, key):
    rows = [r for r in records if r.get(key) is not None]
    return dict(total=len(rows), hits=sum(r[key] for r in rows),
                days=len({local_day(r["start"]) for r in rows}))


def group(records, start, end):
    return dict(start=start.isoformat(), end=end.isoformat(), refs=records,
                waiting=sum(r["status"]=="waiting" for r in records),
                **{key:measure(records,key) for key in ("redo","verify","completed")})


def delta(a, b):
    if min(a["total"],b["total"]) < 5 or min(a["days"],b["days"]) < 3:
        return None
    return round((b["hits"]/b["total"] - a["hits"]/a["total"])*100, 1)


def later_steps(db, scope, row, pos, timeline, allowed, stamp):
    """Reconcile the accepted task with its draft. Return step numbers, never notes."""
    import work_review
    tid = row["id"]
    events = db.execute("""SELECT rev,origin,action,at,
        CASE WHEN rev=1 THEN payload END AS payload FROM events
        WHERE scope=? AND task=? ORDER BY rev""", (scope,tid)).fetchall()
    outcomes = db.execute("SELECT rev,result,kind FROM outcomes WHERE scope=? AND task=?",
                          (scope,tid)).fetchall()
    task = dict(id=tid, state=row["state"], source=row["source"], rev=row["rev"],
                events=events, outcomes=outcomes)
    review = work_review.analyze(task, allowed, [], stamp)
    if not review:
        raise ValueError("Inconsistent work record")
    if "redo" not in allowed:
        return None
    result = dict(trigger=pos, change=[], tested=[], deliver=[])
    for key in ("compare","verify"):
        if key in allowed:
            result[key] = []
    for i, item in enumerate(timeline[pos:], pos+1):
        event = item["event"]
        if event in ("compare","verify","change","tested","deliver") and event in result:
            result[event].append(i)
    # A manual submission has no assistant timeline. An earlier check cannot verify it.
    final = review["rounds"][-1]
    result["manual"] = final["tested"] is None
    if final["verified"] is not None:
        result["finalVerified"] = any(step > pos for step in final["verified"])
    return result


def report(db, scope, offer, stamp):
    """Called only after validating the current app grant, visibility and policy version."""
    source = db.execute("""SELECT s.at,s.kind,s.event,s.project,c.position,c.task FROM scene_cases c
        JOIN scene_offers s ON s.scope=c.scope AND s.id=c.offer
        WHERE c.scope=? AND c.offer=? AND s.event IS NOT NULL""", (scope,offer)).fetchone()
    if not source or not enabled(db,scope):
        raise PermissionError
    now = datetime.fromisoformat(stamp)
    trigger = datetime.fromisoformat(source["at"])
    if not now-timedelta(days=28) < trigger <= now:
        raise PermissionError
    project = source["project"]
    if project and not long_term.exists(db,"hub_routes"):
        raise PermissionError
    if project and db.execute("SELECT 1 FROM hub_projects WHERE scope=? AND project=? AND excluded=1",
                              (scope,project)).fetchone():
        raise PermissionError
    memory = long_term.policy(db,scope)
    if not memory["enabled"]:
        raise PermissionError
    ignored = set(map(tuple,db.execute("SELECT topic,ref FROM memory_ignored WHERE scope=?", (scope,))))
    before, after = [], []
    target = dict(status="draft" if not source["task"] else "unavailable")
    start, boundary, stop, due = trigger-2*WEEK, trigger-WEEK, trigger+WEEK, trigger+2*WEEK
    # Use the source enum only, never goal titles, answers, feedback, or free-form notes.
    rows = db.execute("""SELECT t.id,t.state,t.rev,g.source,a.at AS started,a.payload,z.at AS ended,
        (z.action='finish' AND z.origin='app' AND o.result='finish' AND o.kind='self_report') AS verified,
        EXISTS(SELECT 1 FROM events e WHERE e.scope=t.scope AND e.task=t.id AND e.action='revise') AS redo,
        EXISTS(SELECT 1 FROM events e WHERE e.scope=t.scope AND e.task=t.id AND e.action='revise'
               AND e.origin='app') AS manual_redo
        FROM memory_links l JOIN tasks t ON t.scope=l.scope AND t.id=l.task
        JOIN goals g ON g.scope=t.scope AND g.id=t.goal
        JOIN events a ON a.scope=t.scope AND a.task=t.id AND a.rev=1 AND a.origin='codex'
        JOIN events z ON z.scope=t.scope AND z.task=t.id AND z.rev=t.rev
        LEFT JOIN outcomes o ON o.scope=t.scope AND o.task=t.id AND o.rev=t.rev
        WHERE l.scope=? AND l.project=? AND (t.id=? OR (a.at>=? AND a.at<=?))
        ORDER BY a.at,t.id""", (scope,project,source["task"],start.isoformat(),min(now,stop).isoformat()))
    invalid = 0
    for row in rows:
        tid = row["id"]
        direct = tid == source["task"]
        try:
            data = json.loads(row["payload"])
            timeline = data["timeline"]
            if not isinstance(timeline,list) or not all(isinstance(x,dict) and
                    all(isinstance(x.get(k),str) for k in ("event","actor","at")) for x in timeline):
                raise ValueError
        except (ValueError, TypeError, KeyError):
            invalid += 1
            continue
        if data.get("kind") != source["kind"]:
            continue
        ts = datetime.fromisoformat(row["started"])
        if not direct and not (start <= ts < boundary or trigger < ts <= stop):
            continue
        finish = datetime.fromisoformat(row["ended"])
        done = row["state"] == "done"
        if (not timeline or finish < ts or finish > now or (done and not row["verified"])):
            invalid += 1
            continue
        if direct:
            pos = source["position"]
            if not (type(pos) is int and 1 <= pos <= len(timeline) and timeline[pos-1]["event"] == source["event"]
                    and timeline[pos-1]["at"] == source["at"]):
                invalid += 1
                continue
            target = dict(task=tid, status=row["state"], start=row["started"])
            if not done:
                continue
            allowed = {k for k in ("redo","compare","verify")
                       if permitted_measure(scope,k,tid,finish,memory,ignored)}
            try:
                steps = later_steps(db,scope,row,pos,timeline,allowed,stamp)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError):
                target = dict(status="unavailable")
                invalid += 1
                continue
            if steps:
                target["steps"] = steps
            timeline = timeline[pos:]
        rec = dict(task=tid, start=row["started"], status="waiting")
        if not direct:
            (before if ts < trigger else after).append(rec)
            if ts + WEEK > now:
                continue
            rec["completed"] = done and finish <= ts+WEEK
            rec["status"] = "done" if rec["completed"] else "late" if done else "open"
            if not rec["completed"]:
                continue
        else:
            rec = target
        rec["ended"] = row["ended"]
        actions = {x["event"] for x in timeline if x["actor"] == "user"}
        if permitted_measure(scope,"redo",tid,finish,memory,ignored):
            rec["redo"] = bool(row["manual_redo"] or "change" in actions) if direct else bool(row["redo"])
        if permitted_measure(scope,"verify",tid,finish,memory,ignored):
            rec["verify"] = "verify" in actions

    past, later = group(before,start,boundary), group(after,trigger,stop)
    # Make selection bias visible. Unapproved drafts never enter any metric.
    past["drafts"] = later["drafts"] = 0
    route = "LEFT JOIN hub_routes r ON d.scope=r.scope AND d.id=r.draft" if long_term.exists(db,"hub_routes") else ""
    condition = "AND coalesce(r.project,'')=?" if route else ""
    params = (scope, source["kind"], offer) + ((project,) if route else ())
    for row in db.execute(f"""SELECT d.log FROM companion_drafts_v1 d {route}
            WHERE d.scope=? AND d.kind=? AND d.id<>(SELECT draft FROM scene_offers WHERE scope=d.scope AND id=?)
            {condition}""", params):
        ts = datetime.fromisoformat(json.loads(row["log"])[0]["at"])
        if start <= ts < boundary:
            past["drafts"] += 1
        elif trigger < ts <= min(now,stop):
            later["drafts"] += 1
    changes = {key:delta(past[key],later[key]) if now >= due and not invalid else None
               for key in ("completed","redo","verify")}
    other = db.execute("""SELECT count(*) FROM scene_offers WHERE scope=? AND project=? AND kind=?
        AND id<>? AND event IS NOT NULL AND at>=? AND at<=?""",
        (scope,project,source["kind"],offer,start.isoformat(),min(now,due).isoformat())).fetchone()[0]
    return dict(id=offer, target=target, before=past, after=later, delta=changes, invalid=invalid,
                asOf=stamp, due=due.isoformat(), closed=now>=due, others=other)
