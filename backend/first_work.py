"""One voluntary work draft. No persistent companion, dialogue or history grant."""
from datetime import datetime, timedelta
import json
from pathlib import Path

import companion
import fieldwork
import global_access as hub
import work_signals

TABLE = """CREATE TABLE IF NOT EXISTS first_work_v1(
 scope TEXT PRIMARY KEY, project TEXT NOT NULL, started TEXT NOT NULL, expires TEXT NOT NULL,
 seed TEXT NOT NULL, session TEXT NOT NULL, token TEXT NOT NULL, draft TEXT NOT NULL,
 version TEXT NOT NULL)"""
ROOT = Path(__file__).resolve().parents[1]
TIPS = {
    "build": "挑一条最重要的验收条件，用真实输入走一遍，核对输出是否符合预期。",
    "fix": "先重放最初失败的输入，再试一个相邻边界，核对修复是否引入新问题。",
    "compare": "找一个可能改变选择的条件，用它重新比较两个方案。",
    "review": "选一项最重要的结论，独立复核对应证据。",
    "write": "从读者角度检查第一段，确认能直接找到结论和下一步。"
}


def current(db, scope):
    if hub.exists(db, "first_work_v1"):
        return db.execute("SELECT * FROM first_work_v1 WHERE scope=?", (scope,)).fetchone()


def eligible(db, scope, project):
    if not hub.exists(db):
        return not project
    pid = project or hub.project(str(ROOT), scope)[0]
    row = db.execute("SELECT excluded FROM hub_projects WHERE scope=? AND project=?", (scope, pid)).fetchone()
    if not project:
        return not row or not row[0]
    return (not hub.policy(db, scope)["paused"] and row is not None and not row[0]
            and project != hub.project(str(ROOT), scope)[0])


def deadline(stamp):
    return (datetime.fromisoformat(stamp) + timedelta(hours=24)).isoformat()


def activate(db,scope,stamp):
    # Only a new pending grant has an empty deadline. Legacy grants never gain time.
    db.execute("UPDATE first_work_v1 SET started=?,expires=? WHERE scope=? AND expires=''",
               (stamp,deadline(stamp),scope))


def phase(db, scope, row, stamp):
    if not row:
        return "off"
    # A prior release may revoke companion access without knowing about this table.
    cfg = companion.settings(db, scope)
    until = row["expires"] or deadline(row["started"])
    if (cfg["tag"] != row["version"] or cfg["enabled"] or not row["started"] <= stamp < until
            or not db.execute("SELECT 1 FROM permissions WHERE scope=? AND enabled=1", (scope,)).fetchone()):
        return "expired"
    if fieldwork.assessing(db, scope) or not eligible(db, scope, row["project"]):
        return "paused"
    if row["draft"]:
        return "draft"
    return "ready" if not row["project"] or row["token"] else "waiting"


def view(db, scope, cfg, stamp):
    row = current(db, scope)
    since = db.execute("SELECT since FROM permissions WHERE scope=? AND enabled=1", (scope,)).fetchone()
    if not since or cfg["enabled"]:
        return None
    version = hub.key(scope, since[0], cfg["tag"], hub.policy(db, scope)["tag"],
                      fieldwork.settings(db, scope)["tag"])
    return dict(version=version, phase=phase(db, scope, row, stamp),
                local=hub.project(str(ROOT), scope)[0] if hub.exists(db) else "",
                assessing=fieldwork.assessing(db, scope),
                project=row["project"] if row else "", draft=row["draft"] if row else "",
                expires=(row["expires"] or None) if row else None,
                waitUntil=deadline(row["started"]) if row and not row["expires"] else None)


def close(db, scope, *, draft=None, external=False):
    row = current(db, scope)
    if not row or (draft is not None and row["draft"] != draft) or (external and not row["project"]):
        return
    db.execute("UPDATE companion_drafts_v1 SET handle=NULL WHERE scope=? AND id=?", (scope, row["draft"]))
    db.execute("DELETE FROM first_work_v1 WHERE scope=?", (scope,))
    db.execute("UPDATE companion_config_v1 SET tag=?,seed=? WHERE scope=? AND tag=?",
               (hub.uid(), hub.uid(), scope, row["version"]))


def change(db, scope, cmd, stamp):
    cfg = companion.settings(db, scope)
    state = view(db, scope, cfg, stamp)
    if (not state or not cmd.nonce or cmd.title or cmd.criterion or cmd.rev or cmd.plan != state["version"]):
        raise ValueError("Refresh first")
    if cmd.action == "first_stop" and cmd.value == "stop" and not cmd.task and state["phase"] != "off":
        close(db, scope)
        return
    if (cmd.action != "first_start" or cmd.value != "one-task-24h" or state["phase"] != "off"
            or state["assessing"] or not eligible(db, scope, cmd.task)):
        raise PermissionError
    start(db, scope, cmd.task, stamp)


def start(db, scope, project, stamp):
    """Called only after the app has checked the exact trial and project grant."""
    for statement in (companion.CONFIG, companion.DRAFTS, TABLE):
        db.execute(statement)
    version = hub.uid()
    db.execute("""INSERT INTO companion_config_v1 VALUES(?,0,0,?,?)
        ON CONFLICT(scope) DO UPDATE SET tag=excluded.tag, seed=excluded.seed""",
        (scope, version, hub.uid()))
    # A pending invitation times out separately. Old clients see it as expired.
    db.execute("INSERT INTO first_work_v1 VALUES(?,?,?,?,?,'','','',?)",
               (scope, project, stamp, "", hub.uid(), version))


def launch(db, scope, project, session, stamp):
    row = current(db, scope)
    if (not row or row["project"] != project or (row["session"] and row["session"] != session)
            or phase(db, scope, row, stamp) not in ("waiting", "ready", "draft")):
        return None
    token = hub.uid()
    activate(db,scope,stamp)
    db.execute("UPDATE first_work_v1 SET session=?,token=?,seed=? WHERE scope=?",
               (session, hub.key(token), hub.uid(), scope))
    return token


def invoke(db, scope, name, args, stamp, *, token=None):
    row = current(db, scope)
    if (not row or not isinstance(args, dict) or phase(db, scope, row, stamp) not in ("ready", "draft")
            or bool(row["project"]) != (token is not None)
            or (token is not None and hub.key(token) != row["token"])):
        raise PermissionError
    if row["draft"]:
        if name != "work_step" or not isinstance(args.get("handle"), str) or not db.execute(
                "SELECT 1 FROM companion_drafts_v1 WHERE scope=? AND id=? AND handle=?",
                (scope, row["draft"], args["handle"])).fetchone():
            raise PermissionError
    elif name not in ("work_ready", "work_start"):
        raise PermissionError
    # Only this branch accepts the temporary grant. Never enter M17 or share memories.
    result = companion.record(db, scope, name, args, stamp, muted=True,
                              seed=row["seed"], project=row["project"])
    if not row["project"] and not row["expires"]:
        activate(db,scope,stamp)
    if name == "work_start":
        draft = db.execute("SELECT id FROM companion_drafts_v1 WHERE scope=? AND handle=?",
                           (scope, result["handle"])).fetchone()[0]
        db.execute("UPDATE first_work_v1 SET draft=?,seed=? WHERE scope=?", (draft, hub.uid(), scope))
        if row["project"]:
            db.execute("INSERT INTO hub_routes VALUES(?,?,?,?)", (scope, draft, row["session"], row["project"]))
    elif name == "work_step" and args["event"] == "deliver" and not companion.settings(db, scope)["muted"]:
        tip = db.execute("""UPDATE companion_drafts_v1 SET nudged=1 WHERE scope=? AND id=? AND nudged=0
                         RETURNING kind,log""", (scope, row["draft"])).fetchone()
        if tip:
            cue = work_signals.choose(json.loads(tip["log"])[:-1], "deliver")
            result["suggestion"] = (work_signals.action(cue, tip["kind"]) if cue and cue[0]=="contrast"
                                    else TIPS[tip["kind"]])
    return result
