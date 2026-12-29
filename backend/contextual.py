"""M17. Choose one approved action, never send the evidence to an MCP client."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from uuid import uuid4

import advice_review
import fieldwork
import guidance
import long_term
import work_signals
from routine import local_day

# Event -> memory topic, local description, public intervention. No interpolation of user data.
RULES = {
    "request": ("redo", "启动任务", "交付后有返工", None),
    "compare": ("compare", "比较解释", "记录过本人比较解释",
                "给两种解释各写一条不同的预测，用同一个小例子检查哪条预测成立。"),
    "deliver": ("verify", "交付核验", "记录过本人核验",
                "交付时附上一个可独立复现的步骤和预期结果，方便对照实际输出。"),
    "change": ("redo", "限定修订", "交付后有返工",
               "先列出已通过的部分，只改未通过的那一项，再复查受影响的边界。"),
    "resume": ("redo", "中断恢复", "恢复后有返工",
               "先核对中断前最后一个通过的结果，接着只推进下一小步。"),
}
COOLDOWN = timedelta(minutes=90)
QUIET = timedelta(days=7)
DAY = timedelta(hours=24)
DDL = (
    """CREATE TABLE IF NOT EXISTS scene_policy(
        scope TEXT PRIMARY KEY, tag TEXT NOT NULL, enabled INTEGER NOT NULL, until_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS scene_offers(
        scope TEXT, id TEXT, draft TEXT, project TEXT, kind TEXT, event TEXT, at TEXT,
        samples TEXT, response TEXT, responded TEXT, PRIMARY KEY(scope,id), UNIQUE(scope,draft))""",
)


def state(db, scope):
    if long_term.exists(db, "scene_policy"):
        row = db.execute("SELECT * FROM scene_policy WHERE scope=?", (scope,)).fetchone()
        if row:
            return dict(row)
    return dict(tag="", enabled=0, until_at=None)


def version(cfg, companion, memory):
    return sha256(f'{cfg["tag"]}/{companion["tag"]}/{memory["tag"]}'.encode()).hexdigest()


def reset(db, scope, *, erase=False):
    guidance.reset(db, scope)
    advice_review.clear(db,scope)
    if state(db, scope)["tag"]:
        db.execute("DELETE FROM scene_offers WHERE scope=?", (scope,))
        if erase:
            db.execute("DELETE FROM scene_policy WHERE scope=?", (scope,))
        else:
            db.execute("UPDATE scene_policy SET enabled=0,tag=?,until_at=NULL WHERE scope=?",
                       (uuid4().hex, scope))


def withdraw(db, scope, *, draft=None, project=None, topic=None, ref=None, strategies=False):
    """Invalidate derived evidence, keeping only the timestamps for rate limiting."""
    if not state(db, scope)["enabled"]:
        return
    for row in db.execute("SELECT id,draft,project,event,samples FROM scene_offers WHERE scope=? AND event IS NOT NULL",
                          (scope,)).fetchall():
        refs = json.loads(row["samples"])
        selected = refs[0].get("strategy")
        # An interruption reference identifies a timer rather than a task. Drop derived
        # interruption reminders conservatively without retaining additional timer ids.
        if ref and not (selected == topic == "interrupt") and not any(
                long_term.reference(scope, topic, r["task"]) == ref for r in refs):
            continue
        if ((draft and draft == row["draft"]) or (project and project == row["project"]) or
                (selected and (strategies or topic in ("redo", selected))) or
                (not selected and topic and topic == RULES[row["event"]][0])):
            advice_review.forget(db,scope,row["id"])
            db.execute("""UPDATE scene_offers SET draft=NULL,project=NULL,kind=NULL,event=NULL,
                          samples=NULL,response=NULL,responded=NULL WHERE scope=? AND id=?""", (scope, row["id"]))


def change(db, scope, c, stamp, companion):
    memory = long_term.policy(db, scope)
    cfg = state(db, scope)
    if not c.nonce or c.plan != version(cfg, companion, memory) or c.rev or c.title or c.criterion:
        raise ValueError("Refresh contextual settings")
    op = c.action.removeprefix("scene_")
    now = datetime.fromisoformat(stamp)
    if op == "enable" and not cfg["enabled"] and not c.task and c.value == "share-action":
        if (not memory["enabled"] or not companion["enabled"] or companion["muted"]
                or fieldwork.allowed(db, scope)["mode"] != "track"):
            raise PermissionError
        for sql in DDL:
            db.execute(sql)
        cfg["enabled"] = 1
    elif not cfg["enabled"]:
        raise PermissionError
    elif op in ("measure","exposure","untrack"):
        info = view(db,scope,companion,stamp)
        allowed = None if info.get("restricted") else {r["id"] for r in info["history"]}
        advice_review.change(db,scope,c,allowed)
    elif op == "clear" and c.value == "stop-and-delete" and not c.task:
        reset(db, scope)
        return
    elif op == "pause" and not c.task and c.value in ("on", "off"):
        cfg["until_at"] = (now + DAY).isoformat() if c.value == "on" else None
    elif op == "feedback" and c.task and c.value in ("useful", "skip", "undo"):
        row = db.execute("""SELECT * FROM scene_offers WHERE scope=? AND id=? AND event IS NOT NULL""",
                         (scope, c.task)).fetchone()
        if not row or not visible(db, scope, row, now) or (row["response"] is None) == (c.value=="undo"):
            raise ValueError("Stale feedback")
        response = None if c.value == "undo" else c.value
        db.execute("UPDATE scene_offers SET response=?,responded=? WHERE scope=? AND id=?",
                   (response, stamp if response else None, scope, c.task))
    else:
        raise ValueError("Unknown coaching request")
    token = uuid4().hex
    guidance.rotate(db, scope, cfg["tag"], token)
    db.execute("INSERT OR REPLACE INTO scene_policy VALUES(?,?,?,?)",
               (scope, token, cfg["enabled"], cfg["until_at"]))


def visible(db, scope, row, now):
    if not now - timedelta(days=28) < datetime.fromisoformat(row["at"]) <= now:
        return False
    return not row["project"] or not db.execute(
        "SELECT 1 FROM hub_policy WHERE scope=? AND paused=1", (scope,)).fetchone()


def advice(event, kind):
    return RULES[event][3] or long_term.REVIEW[kind][1]


def view(db, scope, companion, stamp):
    cfg = state(db, scope)
    memory = long_term.policy(db, scope)
    now = datetime.fromisoformat(stamp)
    info = dict(enabled=bool(cfg["enabled"]), tag=version(cfg, companion, memory), history=[],
                memory=bool(memory["enabled"]), until=None)
    if not cfg["enabled"]:
        return info
    try:
        fieldwork.allowed(db, scope)
    except PermissionError:
        info["tracking"] = advice_review.enabled(db,scope)
        info["restricted"] = True
        return info
    if cfg["until_at"] and datetime.fromisoformat(cfg["until_at"]) > now:
        info["until"] = cfg["until_at"]
    rows = db.execute("SELECT * FROM scene_offers WHERE scope=? AND event IS NOT NULL ORDER BY at DESC", (scope,))
    for row in rows:
        if not visible(db, scope, row, now):
            continue
        event = row["event"]
        _, title, reason, _ = RULES[event]
        refs = json.loads(row["samples"])
        selected = refs[0].get("strategy")
        extra = {}
        cue = refs[0].pop("contextV1", None)
        if cue and not selected:
            from companion import STEPS
            extra["context"] = work_signals.explain(cue, event, lambda key: STEPS[key][3])
        if selected:
            from strategy import RULES as directions
            title = "成长策略 · " + directions[selected][0]
            reason = directions[selected][2]
            extra["strategy"] = selected
            for ref in refs:
                ref.pop("strategy")
        until = None
        if row["response"] == "skip":
            end = datetime.fromisoformat(row["responded"]) + QUIET
            if end > now:
                until = end.isoformat()
        info["history"].append(dict(id=row["id"], at=row["at"], project=row["project"][:6],
            kind=row["kind"], title=title, reason=reason,
            action=guidance.action(selected, row["kind"]) if selected else
                   work_signals.action(cue, row["kind"]) if cue else advice(event, row["kind"]),
            refs=refs, response=row["response"], until=until, **extra))
    advice_review.annotate(db,scope,info)
    return info


def review(db, scope, c, companion, stamp):
    info = view(db,scope,companion,stamp)
    if (c.plan != info["tag"] or c.rev or c.title or c.value or c.criterion or not companion["enabled"]
            or not any(x["id"]==c.task and "exposure" in x for x in info["history"])):
        raise PermissionError
    return advice_review.report(db,scope,c.task,stamp)


def evidence(db, scope, project, kind, event, stamp, memory):
    from companion import STEPS
    topic = RULES[event][0]
    ignored = {r[0] for r in db.execute("SELECT ref FROM memory_ignored WHERE scope=? AND topic=?", (scope, topic))}
    first = local_day(stamp) - timedelta(days=long_term.PERIOD - 1)
    cutoff = memory["cutoffs"].get(topic)
    lower = datetime.combine(first, datetime.min.time()).astimezone(datetime.fromisoformat(stamp).tzinfo).isoformat()
    # Join only the first structured draft payload and the timestamp of the final self-report.
    rows = db.execute("""SELECT t.id, a.payload, z.at,
        EXISTS(SELECT 1 FROM events e WHERE e.scope=t.scope AND e.task=t.id AND e.action='revise') AS revised
        FROM memory_links l JOIN tasks t ON t.scope=l.scope AND t.id=l.task
        JOIN events a ON a.scope=t.scope AND a.task=t.id AND a.rev=1 AND a.origin='codex'
        JOIN events z ON z.scope=t.scope AND z.task=t.id AND z.rev=t.rev AND z.action='finish' AND z.origin='app'
        JOIN outcomes o ON o.scope=t.scope AND o.task=t.id AND o.rev=t.rev
        WHERE l.scope=? AND l.project=? AND t.state='done' AND o.result='finish' AND o.kind='self_report'
        AND z.at>=? AND z.at<=? ORDER BY z.at DESC""", (scope, project, lower, stamp))
    samples = []
    for tid, payload, at, revised in rows:
        if at > stamp or (cutoff and at <= cutoff) or local_day(at) < first:
            continue
        if long_term.reference(scope, topic, tid) in ignored:
            continue
        try:
            source = json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(source,dict) or source.get("kind") != kind or not source.get("timeline"):
            continue
        log = source["timeline"]
        if not isinstance(log,list) or not all(isinstance(x,dict) and isinstance(x.get("event"),str)
                and x["event"] in STEPS and x.get("actor")==STEPS[x["event"]][2] for x in log):
            continue
        actions = [x["event"] for x in log if x["actor"] == "user"]
        if event == "resume":
            # A change before a pause does not establish rework after resuming.
            hit = "resume" in actions and "change" in actions[actions.index("resume")+1:]
        elif topic == "redo":
            hit = bool(revised)
        else:
            hit = topic in actions
        samples.append(dict(task=tid, date=str(local_day(at)), hit=hit))
    hits = [r for r in samples if r["hit"]]
    if len(samples) < 5 or len({r["date"] for r in samples}) < 3 or len({r["date"] for r in hits}) < 2:
        return []
    if event == "request" and (len(hits) < 3 or 2*len(hits) < len(samples)):
        return []
    return samples


def limited_until(db, scope, cfg, stamp, project, topic):
    """One budget for ordinary and strategy suggestions, shared by preview and delivery."""
    now = datetime.fromisoformat(stamp)
    limits = [now]
    if cfg["until_at"]:
        limits.append(datetime.fromisoformat(cfg["until_at"]))
    latest = db.execute("SELECT at FROM scene_offers WHERE scope=? ORDER BY at DESC LIMIT 2", (scope,)).fetchall()
    if latest:
        limits.append(datetime.fromisoformat(latest[0]["at"]) + COOLDOWN)
    if len(latest) == 2:
        limits.append(datetime.fromisoformat(latest[1]["at"]) + DAY)
    for row in db.execute("""SELECT event,samples,responded FROM scene_offers
                             WHERE scope=? AND project=? AND response='skip' AND responded>?""",
                          (scope, project, (now-QUIET).isoformat())):
        key = json.loads(row["samples"])[0].get("strategy") or RULES[row["event"]][0]
        if key == topic:
            limits.append(datetime.fromisoformat(row["responded"]) + QUIET)
    return max(limits).isoformat() if max(limits) > now else None


def suggest(db, scope, draft, project, kind, event, stamp, default, position=1, started=None, log=()):
    """Called only by authenticated work operations under the draft's write transaction."""
    cfg = state(db, scope)
    if not cfg["enabled"]:
        cue = work_signals.choose(log, event) if default else None
        return work_signals.action(cue, kind) if cue else default
    if event not in RULES:
        return None
    memory = long_term.policy(db, scope)
    if not memory["enabled"]:
        return None
    now = datetime.fromisoformat(stamp)
    selected = guidance.match(db, scope, cfg, project, kind, stamp, started or stamp)
    topic = selected["topic"] if selected else RULES[event][0]
    if selected and event != guidance.trigger(topic):
        return None
    if limited_until(db, scope, cfg, stamp, project, topic):
        return None
    refs = (guidance.evidence(db, scope, selected, stamp, memory) if selected
            else evidence(db, scope, project, kind, event, stamp, memory))
    if not refs:
        return None
    cue = None if selected else work_signals.choose(log, event)
    if cue:
        refs[0]["contextV1"] = cue
    db.execute("""DELETE FROM scene_offers WHERE scope=? AND at<=?
               AND (response IS NOT 'skip' OR responded<=?)""",
               (scope, (now-timedelta(days=28)).isoformat(), (now-QUIET).isoformat()))
    offer = uuid4().hex
    db.execute("INSERT INTO scene_offers VALUES(?,?,?,?,?,?,?,?,NULL,NULL)",
               (scope, offer, draft, project, kind, event, stamp, json.dumps(refs)))
    advice_review.begin(db, scope, offer, position)
    if selected:
        return guidance.action(topic, kind)
    return work_signals.action(cue, kind) if cue else advice(event, kind)
