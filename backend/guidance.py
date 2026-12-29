"""M23: one separately approved action during the active strategy. No transcript access."""
from datetime import datetime
from hashlib import sha256
import json
from uuid import uuid4

import focus
import long_term
from routine import local_day

DDL = """CREATE TABLE IF NOT EXISTS strategy_guide_v1(
    scope TEXT PRIMARY KEY, token TEXT NOT NULL, plan TEXT, scene TEXT, since TEXT)"""


def current(db, scope):
    if long_term.exists(db, "strategy_guide_v1"):
        return db.execute("SELECT * FROM strategy_guide_v1 WHERE scope=?", (scope,)).fetchone()


def reset(db, scope):
    if current(db, scope):
        db.execute("DELETE FROM strategy_guide_v1 WHERE scope=?", (scope,))


def rotate(db, scope, old, new):
    # Only a continuous M17 grant may survive pauses and feedback.
    if current(db, scope):
        db.execute("UPDATE strategy_guide_v1 SET scene=? WHERE scope=? AND scene=?", (new, scope, old))


def trigger(topic):
    return "deliver" if topic == "verify" else "request"


def action(topic, kind):
    if topic == "redo":
        return long_term.REVIEW[kind][1]
    if topic == "compare":
        if kind == "compare":
            return "先选一个可能改变结论的条件，再用相同输入比较两个方案。"
        return "先列出两个可能原因和各自的预测，用同一个例子区分它们，再决定怎么改。"
    if topic == "verify":
        return "附上最短复现步骤和预期结果，请用户亲自核对一个边界条件后再验收。"
    if topic == "interrupt":
        return "先约定这段时间只完成一个可核对的小结果，切换前留下一句下一步。"
    raise ValueError("Unknown strategy")


def authorized(grant, row, scene):
    return bool(grant and grant["since"] and grant["plan"] == row["tag"] and grant["scene"] == scene["tag"])


def panel(db, scope, state, direction, stamp):
    from contextual import state as policy, limited_until
    from strategy import current as plan

    row = plan(db, scope)
    if not row["kind"]:
        return dict(status="manual")
    companion = state["companion"]
    scene = policy(db, scope)
    grant = current(db, scope)
    active = authorized(grant, row, scene)
    project, topic = row["project"], row["topic"]
    status, until = "ready", None
    if not (companion["enabled"] and scene["enabled"]):
        status = "settings"
    elif project and not state["hub"]["live"]:
        status = "external"
    elif companion["muted"]:
        status = "muted"
    elif active and grant["since"] > stamp:
        status = "clock"
    else:
        until = limited_until(db, scope, scene, stamp, project, topic)
        if until:
            status = "waiting"
    key = [scope, row["tag"], grant["token"] if grant else "", companion["coaching"]["tag"],
           state["hub"]["tag"] if project else "", direction["before"]]
    tag = sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    return dict(status=status, enabled=active, tag=tag, until=until,
                event=trigger(topic), action=action(topic, row["kind"]))


def change(db, scope, cmd, stamp, snapshot):
    from contextual import state as policy

    d = snapshot().get("strategy")
    guide = (d or {}).get("guide")
    if not guide or cmd.plan != guide.get("tag"):
        raise ValueError("Refresh strategy guidance")
    if cmd.value == "stop" and guide["enabled"]:
        db.execute("UPDATE strategy_guide_v1 SET token=?,plan=NULL,scene=NULL,since=NULL WHERE scope=?",
                   (uuid4().hex, scope))
        return
    if cmd.value != "share-action" or guide["enabled"] or guide["status"] not in ("ready", "waiting"):
        raise PermissionError
    db.execute(DDL)
    db.execute("INSERT OR REPLACE INTO strategy_guide_v1 VALUES(?,?,?,?,?)",
               (scope, uuid4().hex, d["tag"], policy(db, scope)["tag"], stamp))


def match(db, scope, scene, project, kind, stamp, started):
    """Reserve the one suggestion for a new matching draft, including while paused."""
    from strategy import current as plan, SPAN

    grant = current(db, scope)
    if not grant or not grant["since"]:
        return None
    row = plan(db, scope)
    if (not row or not authorized(grant, row, scene) or row["project"] != project or row["kind"] != kind
            or not (row["started"] < started <= stamp) or started < grant["since"]
            or datetime.fromisoformat(stamp) >= datetime.fromisoformat(row["started"]) + SPAN):
        return None
    return row


def evidence(db, scope, row, stamp, memory):
    """Recheck the fixed baseline using M21/M22 rules and only structured work fields."""
    import strategy
    import work_review

    project, kind, topic = row["project"], row["kind"], row["topic"]
    if row["grant_tag"] != memory["tag"] or not strategy.visible(db, scope, project):
        return []
    lower = (datetime.fromisoformat(row["started"]) - strategy.SPAN).isoformat()
    tasks = []
    for task in db.execute("""SELECT t.id,t.rev,t.state,g.source FROM memory_links l
            JOIN tasks t ON t.scope=l.scope AND t.id=l.task
            JOIN goals g ON g.scope=t.scope AND g.id=t.goal
            JOIN events z ON z.scope=t.scope AND z.task=t.id AND z.rev=t.rev
            WHERE l.scope=? AND l.project=? AND t.state='done' AND t.created>? AND z.at<=?
            ORDER BY t.rowid DESC""", (scope, project, lower, row["started"])):
        events = [dict(e) for e in db.execute("""SELECT rev,action,at,origin,
                  CASE WHEN rev=1 AND origin='codex' THEN payload END AS payload
                  FROM events WHERE scope=? AND task=? ORDER BY rev""", (scope, task["id"]))]
        outcomes = [dict(o) for o in db.execute("SELECT rev,result,kind FROM outcomes WHERE scope=? AND task=?",
                                               (scope, task["id"]))]
        tasks.append(dict(**task, events=events, outcomes=outcomes))
    sessions = None
    if topic == "interrupt":
        timer = focus.Focus(db, scope, stamp)
        if not timer.enabled:
            return []
        sessions = timer.sessions
    state = dict(tasks=tasks, memory=long_term.view(db, scope, tasks, sessions, stamp, include_activity=False))
    records = work_review.collect(db, scope, state, sessions, stamp, all_periods=True)
    key = (project, kind, topic)
    sample = strategy.groups(db, scope, state, records, lower, row["started"], selected=key).get(key)
    if not sample or not strategy.repeated(sample):
        return []
    return [dict(task=r["task"], date=str(local_day(r["ended"])), hit=not r["met"], strategy=topic)
            for r in sample["refs"]]
