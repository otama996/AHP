"""M33. Optional delivery prompts based only on the current draft's own explicit events."""
from datetime import datetime, timedelta

import work_signals

# Stable wording for the v1 draft receipt. Never interpolate private data here.
ACTIONS = {
    "review": "从本次核验中选一个会改变结论的边界，用一句话说明如何复查和预期看到什么。",
    "fix": "用触发原问题的输入，给出一句可复现的复查步骤和修复后的预期结果。",
    "build": "选一条最短的用户操作路径，用一句话说明怎么操作、看到什么才算通过。",
    "compare": "指出一个能改变当前排序的条件，并给出用同一输入复查两个方案的方法。",
    "write": "选一处影响结论的表述，用一句话指出原始依据和可核对的关键细节。",
}
RECHECK = "用一句话给出本轮修订的复查方法，包含原来的失败条件和一个应保持不变的结果。"
POLICY = """CREATE TABLE IF NOT EXISTS delivery_policy_v1(
 scope TEXT PRIMARY KEY, enabled INTEGER NOT NULL, latest TEXT, previous TEXT)"""
NOTES = """CREATE TABLE IF NOT EXISTS delivery_cues_v1(
 scope TEXT, draft TEXT, tested INTEGER, delivered INTEGER,
 PRIMARY KEY(scope,draft), FOREIGN KEY(scope,draft) REFERENCES companion_drafts_v1(scope,id) ON DELETE CASCADE)"""


def policy(db, scope):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery_policy_v1'").fetchone():
        return db.execute("SELECT * FROM delivery_policy_v1 WHERE scope=?", (scope,)).fetchone()


def enabled(db, scope):
    row = policy(db, scope)
    return bool(row and row["enabled"])


def configure(db, scope, on, *, erase=False):
    if on:
        db.execute(POLICY)
        db.execute(NOTES)
        db.execute("""INSERT INTO delivery_policy_v1(scope,enabled) VALUES(?,1)
            ON CONFLICT(scope) DO UPDATE SET enabled=1""", (scope,))
    elif policy(db, scope):
        db.execute("DELETE FROM delivery_cues_v1 WHERE scope=?", (scope,))
        if erase:
            db.execute("DELETE FROM delivery_policy_v1 WHERE scope=?", (scope,))
        else:
            # Keep only the two throttle timestamps across an off/on cycle.
            db.execute("UPDATE delivery_policy_v1 SET enabled=0 WHERE scope=?", (scope,))


def begin(db, scope, draft):
    if enabled(db, scope):
        db.execute("INSERT INTO delivery_cues_v1(scope,draft) VALUES(?,?)", (scope,draft))


def forget(db, scope, draft):
    if policy(db, scope):
        db.execute("DELETE FROM delivery_cues_v1 WHERE scope=? AND draft=?", (scope,draft))


def offer(db, scope, row, log, stamp):
    cfg = policy(db, scope)
    if not cfg or not cfg["enabled"] or log[-1]["event"] != "tested":
        return None
    now = datetime.fromisoformat(stamp)
    for key, limit in (("latest",timedelta(minutes=90)), ("previous",timedelta(hours=24))):
        if cfg[key] and now < datetime.fromisoformat(cfg[key]) + limit:
            return None
    changed = db.execute("""UPDATE delivery_cues_v1 SET tested=?, delivered=?
        WHERE scope=? AND draft=? AND delivered IS NULL""",(len(log),len(log)+1,scope,row["id"]))
    if not changed.rowcount:
        return None
    db.execute("UPDATE delivery_policy_v1 SET previous=latest, latest=? WHERE scope=?", (stamp,scope))
    return RECHECK if work_signals.current(log)["round"] > 1 else ACTIONS[row["kind"]]


def annotate(db, scope, drafts, stamp):
    from work_check import inspect_events

    if not enabled(db, scope):
        return
    notes = {r["draft"]:r for r in db.execute(
        "SELECT * FROM delivery_cues_v1 WHERE scope=? AND delivered IS NOT NULL", (scope,))}
    for draft in drafts:
        note = notes.get(draft["id"])
        if not note or not draft.get("progress"):
            continue
        log = draft["events"]
        tested, delivered = note["tested"], note["delivered"]
        if not (type(tested) is int and type(delivered) is int and
                2 <= tested < delivered <= len(log) and tested + 1 == delivered):
            continue
        try:
            inspect_events(log, True, stamp)
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if log[tested - 1]["event"] != "tested" or log[delivered - 1]["event"] != "deliver":
            continue
        # Stop at the first revision. A later verification belongs to a different delivery.
        change = next((i for i in range(delivered, len(log)) if log[i]["event"] == "change"), len(log))
        origin = work_signals.current(log[:change])
        if change == len(log):
            draft["deliveryCue"] = dict(tested=tested, delivered=delivered,
                                        action=RECHECK if origin["round"] > 1 else ACTIONS[draft["kind"]])
        if len(log) > delivered:
            draft["afterCue"] = dict(round=origin["round"], delivered=delivered,
                                     verify=origin["marks"].get("verify"),
                                     change=change + 1 if change < len(log) else None)
