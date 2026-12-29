"""One optional local strategy. All measurements are recomputed from permitted evidence."""
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from statistics import median
import json
from uuid import uuid4

import global_access
import contextual
import guidance
import long_term
from partner import locked
from routine import local_day
import work_review

SPAN = timedelta(days=14)
TOPICS = ("redo", "interrupt", "verify", "compare")
RULES = {
    "redo": ("减少交付后返工", "一次交付后验收", "有返工记录"),
    "interrupt": ("保护一段连续工作时间", "计时段内未记录中断", "计时段有中断"),
    "verify": ("核验最终交付", "最终交付后有本人核验", "最终交付后未记录本人核验"),
    "compare": ("先比较再决定", "首次交付前有解释比较", "首次交付前未记录解释比较"),
}
DDL = """CREATE TABLE IF NOT EXISTS strategy_v1(
    scope TEXT PRIMARY KEY, tag TEXT NOT NULL, started TEXT, project TEXT, kind TEXT, topic TEXT, grant_tag TEXT)"""


def current(db, scope):
    if long_term.exists(db, "strategy_v1"):
        return db.execute("SELECT * FROM strategy_v1 WHERE scope=?", (scope,)).fetchone()


def clear(db, scope, *, erase=False):
    if not current(db, scope):
        return
    guidance.reset(db, scope)
    contextual.withdraw(db, scope, strategies=True)
    if erase:
        db.execute("DELETE FROM strategy_v1 WHERE scope=?", (scope,))
    else:
        # Keep only a fresh version so an old tab cannot recreate the same plan.
        db.execute("UPDATE strategy_v1 SET tag=?,started=NULL,project=NULL,kind=NULL,topic=NULL,grant_tag=NULL WHERE scope=?",
                   (uuid4().hex, scope))


def revoke(db, scope, action, topic="", *, previous=None):
    row = current(db, scope)
    if not row:
        return
    if action in ("memory_enable", "memory_disable", "memory_clear"):
        clear(db, scope, erase=True)
    elif row["started"]:
        if action == "memory_forget" and topic in ("redo", row["topic"]):
            clear(db, scope)
        elif action in ("focus_disable", "focus_clear") and row["topic"] == "interrupt":
            clear(db, scope)
        elif action in ("global_exclude", "global_remove") and row["project"] and not visible(db, scope, row["project"]):
            clear(db, scope)
        elif action == "global_live" and row["project"] and not global_access.policy(db, scope)["live"]:
            guidance.reset(db, scope)
        elif action.startswith("memory_") or action=="global_purge":
            # M16 rotates the grant version on corrections. Only carry forward a known version.
            db.execute("UPDATE strategy_v1 SET grant_tag=? WHERE scope=? AND grant_tag=?",
                       (long_term.policy(db, scope)["tag"], scope, previous))


def visible(db, scope, project):
    return not project or bool(db.execute(
        "SELECT 1 FROM hub_projects WHERE scope=? AND project=? AND excluded=0", (scope, project)).fetchone())


def sample(refs):
    failed = [r for r in refs if not r["met"]]
    return dict(total=len(refs), hits=len(refs)-len(failed), days=len({local_day(r["ended"]) for r in refs}),
                missedDays=len({local_day(r["ended"]) for r in failed}), refs=refs)


def enough(data):
    return data["total"] >= 5 and data["days"] >= 3


def efficiency(records, before, after):
    """Compare only the already selected, visible tasks. Missing timers are not zeroes."""
    index = {r["task"]:r for r in records}
    def period(group):
        rows = [index[ref["task"]] for ref in group["refs"]]
        timed = [r for r in rows if r["timers"]]
        days = len({local_day(r["ended"]) for r in timed})
        totals = [sum(t["seconds"] for t in r["timers"]) for r in timed]
        redos = sum(r["redos"] for r in rows)
        return dict(reworked=sum(r["redos"]>0 for r in rows), redos=redos,
                    perTask=round(redos/len(rows), 2), timed=len(timed), timedDays=days,
                    medianSeconds=median(totals) if enough(dict(total=len(timed),days=days)) else None)
    left, right = period(before), period(after)
    if left["medianSeconds"] is None or right["medianSeconds"] is None:
        left["medianSeconds"] = right["medianSeconds"] = None
    return dict(before=left, after=right)


def repeated(data):
    misses = data["total"] - data["hits"]
    return enough(data) and misses >= 3 and misses*2 >= data["total"] and data["missedDays"] >= 2


def rank(item):
    (_, _, topic), data = item
    missed = data["total"] - data["hits"]
    return (data["missedDays"], missed, missed/data["total"], -TOPICS.index(topic), data["refs"][0]["ended"])


def describe(key):
    project, kind, topic = key
    title, metric, gap = RULES[topic]
    if topic == "redo":
        tip = long_term.REVIEW[kind][1] if kind else long_term.TOPICS[topic][2]
    elif topic == "compare" and kind == "compare":
        tip = "先选一个可能改变结论的条件，再用相同输入比较两个方案。"
    else:
        tip = long_term.TOPICS[topic][2]
    return dict(title=title, metric=metric, gap=gap, topic=topic, tip=tip,
                group=long_term.REVIEW[kind][0] if kind else "本机手动任务",
                source=("#"+project[:6]) if project else ("AHP 项目" if kind else "未按项目区分"))


def groups(db, scope, state, records, lower, upper, *, selected=None):
    links = dict(db.execute("SELECT task,project FROM memory_links WHERE scope=?", (scope,)))
    projects = {""}
    if long_term.exists(db, "hub_projects"):
        projects.update(r[0] for r in db.execute(
            "SELECT project FROM hub_projects WHERE scope=? AND excluded=0", (scope,)))
    starts = {t["id"]: t["events"][0]["at"] for t in state["tasks"] if t["events"]}
    items = defaultdict(list)
    for r in records:
        start = starts.get(r["task"])
        if not start or not lower < start <= r["ended"] <= upper:
            continue
        kind = r["kind"]
        project = links.get(r["task"]) if kind else ""
        if project not in projects:
            continue
        for topic in TOPICS:
            key = (project, kind, topic)
            if selected and key != selected:
                continue
            if topic == "compare" and kind not in ("fix", "compare"):
                continue
            value = work_review.observed(r, topic)
            if value is None:
                continue
            met = not value if topic in ("redo","interrupt") else value
            items[key].append(dict(task=r["task"], started=start, ended=r["ended"], met=met))
    return {key:sample(refs) for key,refs in items.items()}


def propose(db, scope, state, stamp, row):
    start = (datetime.fromisoformat(stamp)-SPAN).isoformat()
    samples = groups(db, scope, state, state.get("workReviews", []), start, stamp)
    eligible = [item for item in samples.items() if repeated(item[1])]
    if not eligible:
        best = max(samples.values(), key=lambda s:(enough(s), min(3,s["days"]), s["total"]), default=sample([]))
        return dict(phase="stable" if enough(best) else "collect", total=best["total"], days=best["days"])
    key, before = max(eligible, key=rank)
    content = [scope, state["memory"]["tag"], row["tag"] if row else "", key, before]
    version = sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
    return dict(phase="offer", tag=version, before=before, choices=len(eligible), **describe(key))


def view(db, scope, state, sessions, stamp):
    if not state["memory"]["enabled"] or locked(state["tasks"]):
        return None
    row = current(db, scope)
    if not row or not row["started"]:
        return propose(db, scope, state, stamp, row)
    project = row["project"]
    limited = dict(tag=row["tag"])
    if row["grant_tag"] != state["memory"]["tag"]:
        return dict(phase="changed", **limited)
    if project and (state["memory"]["paused"] or not visible(db, scope, project)):
        return dict(phase="paused", **limited)
    start = datetime.fromisoformat(row["started"])
    end = (start+SPAN).isoformat()
    lower = (start-SPAN).isoformat()
    if stamp < row["started"]:
        return dict(phase="clock", **limited)
    if (local_day(stamp)-local_day(lower)).days >= long_term.WINDOWS * long_term.PERIOD:
        return dict(phase="expired", **limited)
    key = (project, row["kind"], row["topic"])
    # The ordinary review list covers only the current 28 local days.
    records = state.get("workReviews", [])
    if (local_day(stamp)-local_day(lower)).days >= long_term.PERIOD:
        records = work_review.collect(db, scope, state, sessions, stamp, all_periods=True)
    before = groups(db, scope, state, records, lower, row["started"], selected=key).get(key, sample([]))
    if not repeated(before):
        return dict(phase="changed", **limited)
    after = groups(db, scope, state, records, row["started"], min(end,stamp), selected=key).get(key, sample([]))
    closed = stamp >= end
    delta = None
    if closed and enough(after):
        delta = round(100*(after["hits"]/after["total"] - before["hits"]/before["total"]), 1)
    result = dict(phase="closed" if closed else "active", started=row["started"], end=end, before=before,
                  after=after, delta=delta, **limited, **describe(key))
    if not closed:
        result["guide"] = guidance.panel(db, scope, state, result, stamp)
    elif delta is not None:
        result["efficiency"] = efficiency(records, before, after)
    return result


def change(db, scope, cmd, stamp, snapshot):
    if (not cmd.nonce or not cmd.plan or cmd.rev or cmd.task or cmd.title or cmd.criterion
            or not long_term.policy(db,scope)["enabled"]):
        raise ValueError("Invalid strategy command")
    row = current(db,scope)
    if cmd.action == "strategy_guide":
        return guidance.change(db, scope, cmd, stamp, snapshot)
    if cmd.action == "strategy_clear" and cmd.value == "remove" and row and row["started"] and cmd.plan == row["tag"]:
        clear(db,scope)
        return
    if cmd.action != "strategy_start" or cmd.value != "observe-14-days" or (row and row["started"]):
        raise ValueError("Unknown or overlapping strategy")
    state = snapshot()
    offer = state.get("strategy")
    if not offer or offer["phase"] != "offer" or cmd.plan != offer["tag"]:
        raise ValueError("Refresh the evidence")
    # Only the locally recomputed winner can be pinned. No caller-supplied project or metric.
    task = offer["before"]["refs"][0]["task"]
    kind = next(r["kind"] for r in state["workReviews"] if r["task"] == task)
    project = ""
    if kind:
        project = db.execute("SELECT project FROM memory_links WHERE scope=? AND task=?", (scope,task)).fetchone()[0]
    db.execute(DDL)
    db.execute("INSERT OR REPLACE INTO strategy_v1 VALUES(?,?,?,?,?,?,?)",
               (scope, uuid4().hex, stamp, project, kind, offer["topic"], state["memory"]["tag"]))
