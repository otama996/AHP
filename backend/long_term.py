"""Local evidence projections. No transcript bodies, sign-in data or model calls."""
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
from uuid import uuid4

from partner import locked
from routine import local_day
from transfer import REAL

PERIOD = 28
WINDOWS = 6
TOPICS = {
    "redo": ("交付后返工", "已验收的实际任务中，至少返工一次的比例",
             "下一项任务开始前，先给出一个能直接验收的例子，再让 AI 开始实现。"),
    "verify": ("亲自核验", "已验收的伴随任务中，记录过本人检查的比例",
               "让 AI 给出最短复现步骤，亲自核对一个边界条件再确认交付。"),
    "compare": ("比较不同解释", "已验收的伴随任务中，记录过本人比较解释的比例",
                "下次排查问题时，列出两个可能原因，再找一项能区分它们的检查。"),
    "interrupt": ("专注段中断", "已结束的实战计时中，有明确中断记录的比例",
                  "把下一段计时缩短到一个可验证的小步骤，离开时记下回来要做的第一件事。"),
    "switch": ("短时间跨项目", "有相邻发言间隔不超过 30 分钟的日期中，出现跨项目切换的比例",
               "试着把同一项目的问题集中处理，切换前先留下当前进度和下一步。"),
}
# A repeated revision is evidence of a workflow pattern, not proof of an error.
REVIEW = {
    "fix": ("排查修复", "先固定能复现问题的最小例子，再让 AI 每次只改一个变量。"),
    "write": ("内容制作", "先确认一个小样的风格和篇幅，再让 AI 展开整份内容。"),
    "build": ("开发实现", "先约定一条失败用例和通过条件，交付时用同一用例回归。"),
    "compare": ("方案对比", "先列三项共同标准，让 AI 用同一组标准核对每个方案。"),
    "review": ("检查验证", "让 AI 先列出已验证和未覆盖的边界，再补最重要的一项。"),
}
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS memory_policy(
        scope TEXT PRIMARY KEY, tag TEXT, enabled INTEGER, activity INTEGER, cutoffs TEXT)""",
    """CREATE TABLE IF NOT EXISTS memory_links(
        scope TEXT,task TEXT,project TEXT,PRIMARY KEY(scope,task),
        FOREIGN KEY(scope,task) REFERENCES tasks(scope,id) ON DELETE CASCADE)""",
    """CREATE TABLE IF NOT EXISTS memory_ignored(
        scope TEXT,topic TEXT,ref TEXT,PRIMARY KEY(scope,topic,ref))""",
)


def exists(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()


def policy(db, scope):
    if exists(db, "memory_policy"):
        row = db.execute("SELECT * FROM memory_policy WHERE scope=?", (scope,)).fetchone()
        if row:
            return dict(enabled=row["enabled"], tag=row["tag"], activity=row["activity"],
                        cutoffs=json.loads(row["cutoffs"]))
    return dict(enabled=0, tag="", activity=0, cutoffs={})


def reset(db, scope, erase=False):
    if exists(db, "memory_policy"):
        if erase:
            for table in ("memory_links", "memory_ignored", "memory_policy"):
                db.execute(f"DELETE FROM {table} WHERE scope=?", (scope,))
        else:
            db.execute("UPDATE memory_policy SET tag=?,enabled=0,activity=0 WHERE scope=?",
                       (uuid4().hex, scope))


def revoke_source(db, scope, topic):
    if not exists(db, "memory_policy"):
        return
    db.execute("DELETE FROM memory_ignored WHERE scope=? AND topic=?", (scope, topic))
    if topic == "switch":
        db.execute("UPDATE memory_policy SET tag=?,activity=0 WHERE scope=?", (uuid4().hex, scope))


def link(db, scope, draft, task):
    """Called in the approval transaction, before the route is removed with the draft."""
    if not policy(db, scope)["enabled"]:
        return
    project = ""
    if exists(db, "hub_routes"):
        row = db.execute("""SELECT project,excluded FROM hub_routes
            LEFT JOIN hub_projects USING(scope,project) WHERE scope=? AND draft=?""", (scope, draft)).fetchone()
        if row:
            if row["excluded"] != 0:
                return
            project = row["project"]
    db.execute("INSERT INTO memory_links VALUES(?,?,?)", (scope, task, project))


def change(db, scope, c, stamp, snapshot):
    cfg = policy(db, scope)
    if not c.nonce or c.plan != cfg["tag"] or c.rev or c.title or c.criterion:
        raise ValueError("Refresh memory")
    op = c.action.removeprefix("memory_")
    if op == "enable" and not cfg["enabled"] and not c.task and not c.value:
        for statement in SCHEMA:
            db.execute(statement)
        cfg["enabled"] = 1
    elif op == "clear" and not c.task and c.value == "erase-memory" and cfg["tag"]:
        reset(db, scope, erase=True)
        cfg.update(enabled=0, activity=0, cutoffs={key:stamp for key in TOPICS})
    elif not cfg["enabled"]:
        raise PermissionError
    elif op == "disable" and not c.task and not c.value:
        reset(db, scope)
        return
    elif op == "activity" and not c.task and c.value in ("on", "off"):
        cfg["activity"] = int(c.value == "on")
    elif op == "forget" and c.task in TOPICS and c.value == "forget-topic":
        cfg["cutoffs"][c.task] = stamp
        db.execute("DELETE FROM memory_ignored WHERE scope=? AND topic=?", (scope, c.task))
    elif op in ("ignore", "restore") and c.task in TOPICS:
        refs = [r for card in snapshot()["cards"] if card["key"] == c.task for r in card["refs"]]
        if not any(r["ref"] == c.value and r["ignored"] == (op == "restore") for r in refs):
            raise ValueError("Missing evidence")
        args = (scope, c.task, c.value)
        if op == "ignore":
            db.execute("INSERT INTO memory_ignored VALUES(?,?,?)", args)
        else:
            db.execute("DELETE FROM memory_ignored WHERE scope=? AND topic=? AND ref=?", args)
    else:
        raise ValueError("Unknown memory change")
    db.execute("INSERT OR REPLACE INTO memory_policy VALUES(?,?,?,?,?)",
               (scope, uuid4().hex, cfg["enabled"], cfg["activity"], json.dumps(cfg["cutoffs"])))


def activity_days(db, scope, start, end):
    """Read only timestamps and project pseudonyms. Tied times have ambiguous order."""
    if not exists(db, "hub_messages"):
        return
    rows = db.execute("""SELECT DISTINCT m.created,t.project FROM hub_messages m
        JOIN hub_threads t USING(scope,thread) JOIN hub_projects p USING(scope,project)
        WHERE m.scope=? AND p.excluded=0 AND m.created>? AND m.created<=? ORDER BY m.created""",
        (scope, int(start.timestamp()*1000), int(end.timestamp()*1000)))
    days = defaultdict(lambda: defaultdict(set))
    for at, project in rows:
        days[datetime.fromtimestamp(at/1000).date()][at].add(project)
    for day, items in days.items():
        prev = None
        pairs = switches = 0
        for at, projects in items.items():
            if len(projects) != 1:
                prev = None
                continue
            pid = next(iter(projects))
            if prev and at-prev[0] <= 1800000:
                pairs += 1
                switches += int(pid != prev[1])
            prev = at, pid
        if pairs:
            yield day, switches, pairs


def card(key, refs, today, busy):
    title, meaning, tip = TOPICS[key]
    windows = []
    for i in reversed(range(WINDOWS)):
        end = today - timedelta(days=i*PERIOD)
        selected = [r for r in refs if r["period"] == i and not r["ignored"]]
        days = len({r["date"] for r in selected})
        windows.append(dict(start=str(end-timedelta(days=PERIOD-1)), end=str(end),
                            hits=sum(r["hit"] for r in selected), total=len(selected),
                            days=days, enough=len(selected)>=5 and days>=3))
    previous, current = windows[-2:]
    delta = None
    if previous["enough"] and current["enough"]:
        delta = round(100*(current["hits"]/current["total"] - previous["hits"]/previous["total"]), 1)
    projects = defaultdict(list)
    for r in refs:
        if not r["ignored"] and not r["period"] and r.get("project"):
            projects[r["project"]].append(r["hit"])
    groups = [dict(id=p[:6], hits=sum(values), total=len(values)) for p, values in sorted(projects.items())]
    adverse = current["total"]-current["hits"] if key in ("verify","compare") else current["hits"]
    suggest = current["enough"] and adverse >= 2 and not busy
    if suggest and key == "redo":
        repeated = []
        for kind, (label, advice) in REVIEW.items():
            samples = [r for r in refs if r.get("kind")==kind and not r["period"] and not r["ignored"]]
            hits = [r for r in samples if r["hit"]]
            if len({r["date"] for r in hits}) >= 2:
                repeated.append((len(hits), len(samples), label, advice))
        if repeated:
            count, total, label, advice = max(repeated)
            tip = f"近 28 天的{total}项「{label}」中有{count}项返工。{advice}"
    return dict(key=key, title=title, meaning=meaning, windows=windows, delta=delta, groups=groups,
                tip=tip if suggest else None, refs=sorted(
                    [{k:v for k,v in r.items() if k not in ("project","kind")} for r in refs],
                    key=lambda r:r["date"], reverse=True))


def reference(scope, key, token):
    return sha256(f"{scope}/{key}/{token}".encode()).hexdigest()[:32]


def view(db, scope, tasks, sessions, stamp, *, include_activity=True):
    cfg = policy(db, scope)
    result = dict(enabled=cfg["enabled"], activity=cfg["activity"], tag=cfg["tag"], cards=[])
    if not cfg["enabled"]:
        return result
    today = local_day(stamp)
    end = datetime.fromisoformat(stamp)
    first = today - timedelta(days=PERIOD*WINDOWS-1)
    cut = {k:datetime.fromisoformat(v) for k,v in cfg["cutoffs"].items()}
    ignored = set(map(tuple, db.execute("SELECT topic,ref FROM memory_ignored WHERE scope=?", (scope,))))
    links = dict(db.execute("SELECT task,project FROM memory_links WHERE scope=?", (scope,)))
    excluded = set()
    paused = False
    if exists(db, "hub_policy"):
        excluded = {r[0] for r in db.execute("SELECT project FROM hub_projects WHERE scope=? AND excluded=1", (scope,))}
        paused = bool(db.execute("SELECT 1 FROM hub_policy WHERE scope=? AND paused=1", (scope,)).fetchone())
    result["paused"] = paused
    data = defaultdict(list)

    def add(key, day, token, hit, detail, task=None, project="", kind=None):
        if first <= day <= today:
            ref = reference(scope, key, token)
            data[key].append(dict(date=str(day), ref=ref, hit=hit, detail=detail, task=task,
                                  period=(today-day).days//PERIOD, ignored=(key,ref) in ignored,
                                  project=project, kind=kind))

    eligible = {}
    for task in tasks:
        tid, events = task["id"], task["events"]
        if task["source"] not in REAL or not events:
            continue
        from_draft = events[0]["origin"] == "codex"
        pid = links.get(tid, "")
        if (from_draft and tid not in links) or pid in excluded or (pid and paused):
            continue
        eligible[tid] = pid
        last = events[-1]
        if (task["state"] != "done" or last["action"] != "finish" or last["origin"] != "app"
                or last["rev"] != task["rev"] or not any(o["rev"] == last["rev"] and o["result"] == "finish"
                                                       and o["kind"] == "self_report" for o in task["outcomes"])):
            continue
        at = datetime.fromisoformat(last["at"])
        if at > end or local_day(last["at"]) < first:
            continue
        kind, timeline = None, []
        if from_draft:
            from work_review import timeline as validated_timeline
            try:
                kind, timeline = validated_timeline(events)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError):
                continue
        label = REVIEW[kind][0]+" · " if kind in REVIEW else ""
        if "redo" not in cut or at > cut["redo"]:
            n = sum(e["action"] == "revise" for e in events)
            add("redo", local_day(last["at"]), tid, bool(n), f"{label}返工 {n} 次", tid, pid, kind)
        if from_draft:
            if not timeline:
                continue
            for key in ("verify", "compare"):
                if key in cut and at <= cut[key]:
                    continue
                actions = [e for e in timeline if e["actor"]=="user" and e["event"]==key]
                add(key, local_day(last["at"]), tid, bool(actions),
                    f"记录 {len(actions)} 次" if actions else "未记录", tid, pid)

    for s in sessions or ():
        at = datetime.fromisoformat(s["ended"])
        if (s["task"] not in eligible or at > end or s["elapsed"] <= 0
                or s["reason"] in ("disable","assessment") or ("interrupt" in cut and at <= cut["interrupt"])):
            continue
        add("interrupt", local_day(s["ended"]), f'{s["seq"]}/{s["started"]}', bool(s["interruptions"]),
            f'计时编号 {s["seq"]} · 中断 {s["interruptions"]} 次', s["task"], eligible[s["task"]])

    if include_activity and cfg["activity"] and not paused:
        start = datetime.combine(first, datetime.min.time()).astimezone() - timedelta(milliseconds=1)
        for day, switches, pairs in activity_days(db, scope, max(start, cut.get("switch",start)), end):
            add("switch", day, day, bool(switches), f"{pairs} 对相邻发言 · 跨项目 {switches} 次")
    busy = locked(tasks)
    result["cards"] = [card(k, data[k], today, busy) for k in TOPICS
                       if (k != "switch" or (cfg["activity"] and not paused))
                       and (k != "interrupt" or sessions is not None)]
    return result
