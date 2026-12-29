"""M24. Read-only evidence from retained work, without identities or conversation content."""
from datetime import datetime, timedelta, timezone
import json

import companion
import contextual
import long_term

HISTORY = timedelta(days=28)
WATCH = timedelta(hours=24)


def instant(value):
    """Only canonical service timestamps can cross the aggregate status boundary."""
    if not isinstance(value, str):
        raise ValueError("Expected UTC time")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo != timezone.utc or parsed.isoformat() != value:
        raise ValueError("Expected service time")
    return parsed


def window(stamp, since):
    now = instant(stamp)
    if since is None:
        return "history", (now-HISTORY).isoformat()
    if since == "":
        return "watch", stamp
    start = instant(since)
    if start > now or now-start >= WATCH:
        return "expired", (now-HISTORY).isoformat()
    return "watch", since


def bucket():
    return dict(started=0, stepped=0, delivered=0, approved=0, last=None)


def inspect(raw, promoted, stamp):
    return inspect_events(json.loads(raw), promoted, stamp)


def inspect_events(items, promoted, stamp):
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        raise ValueError
    state = previous = prior = None
    delivered = False
    for item in items:
        event, at = item["event"], item["at"]
        before, after, actor, *_ = companion.STEPS[event]
        instant(at)
        if (state != before or prior == event or at > stamp or (previous and previous > at)
                or (promoted and item["actor"] != actor)):
            raise ValueError
        delivered |= event == "deliver"
        state, previous, prior = after, at, event
    return items, delivered


def records(db, scope, lower, stamp, memory):
    if long_term.exists(db, "companion_drafts_v1"):
        routes = long_term.exists(db, "hub_routes")
        route = "LEFT JOIN hub_routes r ON r.scope=d.scope AND r.draft=d.id" if routes else ""
        project = "coalesce(r.project,'')" if routes else "''"
        for row in db.execute(f"""SELECT d.log AS steps,{project} AS project,NULL AS task,
                NULL AS approved,NULL AS delivered FROM companion_drafts_v1 d {route}
                WHERE d.scope=? AND json_extract(d.log,'$[0].at')>? AND json_extract(d.log,'$[0].at')<=?""",
                              (scope, lower, stamp)):
            yield row
    # Once a draft is transferred, only authorized memory links can establish its source.
    links = "LEFT JOIN memory_links m ON m.scope=t.scope AND m.task=t.id" if memory else ""
    project = "m.project" if memory else "NULL"
    yield from db.execute(f"""SELECT json_extract(a.payload,'$.timeline') AS steps,{project} AS project,
            t.id AS task,CASE WHEN o.task IS NOT NULL THEN z.at END AS approved, s.at AS delivered
        FROM tasks t JOIN events a ON t.scope=a.scope AND t.id=a.task AND a.rev=1 AND a.origin='codex'
            AND a.action='create' AND a.at=t.created
        {links}
        LEFT JOIN events z ON t.scope=z.scope AND t.id=z.task AND z.rev=t.rev AND t.state='done'
            AND z.action='finish' AND z.origin='app'
        LEFT JOIN outcomes o ON o.scope=z.scope AND o.task=z.task AND o.rev=z.rev
            AND o.result='finish' AND o.kind='self_report'
        LEFT JOIN events s ON s.scope=t.scope AND s.task=t.id AND s.rev=t.rev-1
            AND s.origin='codex' AND s.action='submit'
        WHERE t.scope=? AND t.created>? AND t.created<=?""", (scope, lower, stamp))


def work(db, scope, lower, stamp, access, visible, links):
    counters = {key: bucket() for key in ("project", "external", "unassigned")}
    invalid = confirmed = 0
    for row in records(db, scope, lower, stamp, access["memory"]):
        project = row["project"]
        if project and project not in visible:
            continue
        key = "unassigned" if project is None else "external" if project else "project"
        try:
            steps, delivered = inspect(row["steps"], row["task"] is not None, stamp)
            if not lower < steps[0]["at"] <= stamp:
                continue
            final = next((s["at"] for s in reversed(steps) if s["event"] == "deliver"), None)
            accepted = bool(final and row["delivered"] == final and row["approved"]
                            and steps[-1]["at"] <= row["approved"] <= stamp)
            if accepted:
                instant(row["approved"])
        except (ValueError, KeyError, TypeError, IndexError):
            invalid += 1
            continue
        count = counters[key]
        count["started"] += 1
        count["stepped"] += int(len(steps) > 1)
        count["delivered"] += int(delivered)
        count["approved"] += int(accepted)
        count["last"] = max(count["last"] or "", steps[-1]["at"])
        if accepted and project is not None and row["task"] in links:
            source, pos, event, at = links[row["task"]]
            if type(pos) is int and 1 <= pos <= len(steps) and project == source:
                step = steps[pos-1]
                if step["event"] == event and step["at"] == at:
                    confirmed += 1
    return counters, confirmed, invalid


def receipts(db, scope, lower, stamp, access, visible):
    links = {}
    if not access["scene"] or not access["memory"]:
        return None, links
    tracking = access["tracking"]
    link = "LEFT JOIN scene_cases c ON s.scope=c.scope AND c.offer=s.id" if tracking else ""
    fields = "c.position,c.task,c.exposure" if tracking else "NULL AS position,NULL AS task,NULL AS exposure"
    totals = dict(returned=0, strategy=0, useful=0, tracked=0, tried=0, confirmed=0, last=None)
    for row in db.execute(f"""SELECT s.project,s.at,s.event,s.response,s.responded,{fields},
            json_extract(s.samples,'$[0].strategy') AS strategy FROM scene_offers s {link}
            WHERE s.scope=? AND s.at>? AND s.at<=? AND s.event IS NOT NULL""", (scope, lower, stamp)):
        if (row["project"] and row["project"] not in visible) or row["event"] not in contextual.RULES:
            continue
        instant(row["at"])
        totals["returned"] += 1
        totals["last"] = max(totals["last"] or "", row["at"])
        totals["strategy"] += int(row["strategy"] in ("redo", "compare", "interrupt", "verify"))
        if row["response"] == "useful" and row["responded"] and row["at"] <= row["responded"] <= stamp:
            totals["useful"] += 1
        if row["position"] is None:
            continue
        totals["tracked"] += 1
        totals["tried"] += int(row["exposure"] == "tried")
        if row["task"]:
            links[row["task"]] = (row["project"], row["position"], row["event"], row["at"])
    return totals, links


def summarize(db, scope, stamp, since, access, paused):
    mode, lower = window(stamp, since)
    if access["assessment"]:
        return None
    visible = set()
    if not paused and long_term.exists(db, "hub_projects"):
        visible = {r[0] for r in db.execute("SELECT project FROM hub_projects WHERE scope=? AND excluded=0", (scope,))}
    # Retain only the small set of tracked triggers. Stream task timelines one at a time.
    advice, links = receipts(db, scope, lower, stamp, access, visible)
    counters, confirmed, invalid = work(db, scope, lower, stamp, access, visible, links)
    if advice is not None:
        advice["confirmed"] = confirmed
    return dict(mode=mode, start=lower, work=counters, invalid=invalid, advice=advice)
