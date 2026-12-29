"""Calendar evidence for period reports. Identifiers stay inside this module."""
from collections import defaultdict
from datetime import date, datetime
import json

import companion
import global_access as hub
from impact import percent
from routine import local_day
import work_check
import work_signals


def drafts(db, scope, stamp):
    """Validate fixed events, including retained deliveries disconnected from their session."""
    if not hub.exists(db, "companion_drafts_v1"):
        return
    visible = ""
    if hub.exists(db, "hub_routes"):
        visible = """AND NOT EXISTS (SELECT 1 FROM hub_routes r
            LEFT JOIN hub_projects p USING(scope,project)
            WHERE r.scope=d.scope AND r.draft=d.id AND coalesce(p.excluded,1)<>0)"""
    for row in db.execute(f"""SELECT d.id,d.rev,d.kind,d.log,d.handle IS NOT NULL AS linked FROM companion_drafts_v1 d
            WHERE d.scope=? {visible} ORDER BY d.rowid DESC""", (scope,)):
        try:
            steps, _ = work_check.inspect(row["log"], False, stamp)
            if row["kind"] not in companion.KINDS:
                continue
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        ready = (companion.STEPS[steps[-1]["event"]][1] in ("review","accepted")
                 and bool(work_signals.current(steps)["marks"].get("deliver")))
        yield row, steps, ready


def history(db, scope, today, days):
    if hub.policy(db, scope)["paused"]:
        return "paused", None
    if not hub.exists(db, "hub_activity_days"):
        return "missing", None
    run = db.execute("SELECT status,finished FROM hub_runs WHERE scope=?", (scope,)).fetchone()
    if not run:
        return "missing", None
    for day, thread, count in db.execute("""SELECT a.day,a.thread,a.messages
            FROM hub_activity_days a JOIN hub_threads t USING(scope,thread)
            JOIN hub_projects p USING(scope,project)
            WHERE a.scope=? AND p.excluded=0 AND a.day<=?""", (scope,today.isoformat())):
        item = days[date.fromisoformat(day)]
        item["threads"].add(thread)
        item["messages"] += count
    finished = None
    if run["status"]=="ok" and run["finished"]:
        finished = datetime.fromisoformat(run["finished"]).astimezone().strftime("%Y-%m-%d %H:%M")
    return run["status"], finished


def bucket():
    return dict(messages=0, threads=set(), started=0, tested=0, deliveries=set(), changes=0, pending=0)


def read(tasks, stamp, db=None, scope=None):
    days = defaultdict(bucket)
    status, finished = "missing", None
    def count(key, steps, pending):
        last = None
        for event, at in steps:
            if event not in ("request","tested","deliver","change") or not at or at>stamp:
                continue
            day = days[local_day(at)]
            if event == "deliver":
                day["deliveries"].add(key)
                last = day
            else:
                day[{"request":"started","tested":"tested","change":"changes"}[event]] += 1
        if pending and last is not None:
            last["pending"] += 1

    if db is not None:
        status, finished = history(db, scope, local_day(stamp), days)
        for row, steps, ready in drafts(db,scope,stamp):
            count(("draft",row["id"]), ((s["event"],s["at"]) for s in steps), ready)
    for task in tasks:
        if task["source"] not in ("manual","verify-v1") or task["state"]=="skipped":
            continue
        events = task["events"]
        if not events or events[0]["action"]=="skip":
            continue
        # Ledger transitions preserve creation, every submit and every revision.
        # Only self-tests need to be recovered from the embedded original timeline.
        steps = [("request",task.get("created") or events[0].get("at"))]
        if events[0].get("origin")=="codex":
            try:
                log = json.loads(events[0]["payload"])["timeline"]
                validated,_ = work_check.inspect_events(log,True,stamp)
                steps.extend(("tested",e["at"]) for e in validated if e["event"]=="tested")
            except (ValueError,KeyError,IndexError,TypeError):
                pass
        for e in events:
            if e["action"] in ("submit","revise"):
                steps.append(("deliver" if e["action"]=="submit" else "change",e.get("at")))
        count(("task",task["id"]), steps, task["state"]=="review")
    return days, status, finished


def summarize(activity, chart, summary, work):
    days, status, finished = activity
    threads, delivered = set(), set()
    stats = dict(days=0,messages=0,started=0,tested=0,changes=0,pending=0)
    for day, row in chart.items():
        item = days.get(day) or bucket()
        threads.update(item["threads"])
        delivered.update(item["deliveries"])
        stats["days"] += int(item["messages"]>0)
        row["delivered"] = len(item["deliveries"])
        for key in ("messages","started","tested","changes","pending"):
            row[key] = item[key]
            stats[key] += item[key]
    available = status=="ok" or any(d["messages"] for d in days.values())
    usage = dict(status=status,syncedAt=finished,days=stats["days"] if available else None,
                 threads=len(threads) if available else None,messages=stats["messages"] if available else None)
    output = dict(delivered=len(delivered), **{k:stats[k] for k in ("started","tested","changes","pending")})
    checks = [r["note"]["checked"] for r in work if local_day(r["at"]) in chart and r["note"]
              and r["note"]["approach"] in ("first","assisted") and r["note"]["checked"] in ("yes","no")]
    quality = dict(accepted=summary["completed"],firstRate=percent(summary["first"],summary["completed"]),
                   checked=checks.count("yes"),known=len(checks),checkRate=percent(checks.count("yes"),len(checks)))
    return dict(usage=usage, output=output, quality=quality)
