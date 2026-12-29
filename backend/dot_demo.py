"""D73 synthetic trials. No imports from the coach, user stores or model clients."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import secrets
import sqlite3

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "dot-demo.db"
SAMPLES = {"A": (4, 4), "B": (5, 5), "C": (6, 4), "D": (6, 3)}
WAIT = timedelta(minutes=2)
LIFETIME = timedelta(minutes=10)
MAX_CALLS = 16
TIP = "修复前先用最小示例复现问题，每次只改一个变量，再运行同一项回归测试。"
METRIC = "接下来 5 项同类修复，记录交付后需要返工的项数，目标不超过 1 项。"


def summary(case):
    total, redo = SAMPLES[case]
    reason = "sparse" if total < 5 else "high" if redo * 2 > total else "stable"
    return dict(synthetic=True, case=case, samples=total, reworked=redo, reason=reason,
                intervention=reason == "high")


@contextmanager
def transaction(path, create=False):
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path.resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw"),
                         uri=True, timeout=4)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        if create:
            db.execute("""CREATE TABLE IF NOT EXISTS trial(
                slot INTEGER PRIMARY KEY CHECK(slot=1), code TEXT UNIQUE NOT NULL,
                sample TEXT NOT NULL, started TEXT NOT NULL, matched TEXT, checked TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS calls(
                receipt TEXT PRIMARY KEY, source TEXT NOT NULL, at TEXT NOT NULL)""")
        yield db
        db.commit()
    finally:
        db.close()


def current(db):
    return db.execute("SELECT * FROM trial WHERE slot=1").fetchone()


def bounds(row):
    start = datetime.fromisoformat(row["started"])
    return start, start + WAIT, start + LIFETIME


def issue(db, row, code, now, source):
    if not row or row["code"] != code or row["matched"]:
        raise ValueError
    start, _, end = bounds(row)
    if not start <= now < end or db.execute("SELECT count(*) FROM calls").fetchone()[0] >= MAX_CALLS:
        raise ValueError
    receipt = secrets.token_hex(16)
    db.execute("INSERT INTO calls VALUES(?,?,?)", (receipt, source, now.isoformat()))
    return dict(**summary(row["sample"]), receipt=receipt, queriedAt=now.isoformat())


def read_summary(path, code):
    if not isinstance(code, str) or not re.fullmatch("[0-9a-f]{32}", code):
        raise ValueError
    with transaction(path) as db:
        return issue(db, current(db), code, datetime.now(timezone.utc), "mcp")


def snapshot(db, row, now):
    if not row:
        return {"state": "idle"}
    start, due, end = bounds(row)
    info = summary(row["sample"])
    calls = db.execute("SELECT * FROM calls ORDER BY rowid").fetchall()
    matched = next((r for r in calls if r["receipt"] == row["matched"]), None)
    expired = not start <= now < end
    overdue = now >= due and (not matched or datetime.fromisoformat(row["checked"]) >= due)
    if matched:
        state = "matched"
    elif expired:
        state = "expired"
    elif overdue and info["intervention"]:
        state = "fallback"
    else:
        state = "queried" if calls else "waiting"
    # A tool read alone is never delivery. Do not expose the full receipt to the verifier.
    return dict(**info, state=state, code=row["code"], started=row["started"],
                seconds=max(0, int((due-now).total_seconds()+0.999)), expires=end.isoformat(),
                checked=row["checked"], source=matched["source"] if matched else None,
                calls=[dict(at=r["at"], source=r["source"], suffix=r["receipt"][-6:]) for r in calls],
                fallback=dict(action=TIP, metric=METRIC) if overdue and info["intervention"] else None)


def control(path, cmd, clock):
    """Only the signed local dashboard may manage or attest a test."""
    op = cmd.action
    if cmd.rev or cmd.plan or cmd.title or cmd.criterion or not cmd.nonce:
        raise ValueError
    if op == "dot_status" and not cmd.task and not cmd.value and not path.exists():
        return {"state": "idle"}
    if op == "dot_start" and (cmd.task or cmd.value not in SAMPLES):
        raise ValueError
    with transaction(path, op == "dot_start") as db:
        now = datetime.fromisoformat(clock()).astimezone(timezone.utc)
        row = current(db)
        receipt = None
        if op == "dot_status" and not cmd.task and not cmd.value:
            return snapshot(db, row, now)
        if op == "dot_start" and not row:
            db.execute("INSERT INTO trial VALUES(1,?,?,?,NULL,NULL)",
                       (secrets.token_hex(16), cmd.value, now.isoformat()))
        elif not row or cmd.task != row["code"]:
            raise ValueError
        elif op == "dot_clear" and not cmd.value:
            db.execute("DELETE FROM calls")
            db.execute("DELETE FROM trial")
        elif op == "dot_simulate" and not cmd.value:
            receipt = issue(db, row, cmd.task, now, "simulation")["receipt"]
        elif op == "dot_match" and not row["matched"]:
            call = db.execute("SELECT at FROM calls WHERE receipt=?", (cmd.value,)).fetchone()
            if not call or not datetime.fromisoformat(call["at"]) <= now < bounds(row)[2]:
                raise ValueError
            db.execute("UPDATE trial SET matched=?, checked=?", (cmd.value, now.isoformat()))
        else:
            raise ValueError
        result = snapshot(db, current(db), now)
        if receipt:
            result["simulatedReceipt"] = receipt
        return result
