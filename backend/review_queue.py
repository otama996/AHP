"""Local workbench priorities derived from already visible, linked draft events."""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import work_signals

# Display order, never a score. A common checked first delivery needs no extra reminder.
ORDER = ("gap", "revision", "untested", "waiting")
WAIT = timedelta(days=1)


def reason(draft, groups, counts, stamp):
    # Imported lazily because work_check uses the companion state machine.
    from work_check import inspect_events, instant

    progress = draft.get("progress")
    if not progress or not draft["linked"]:
        return None
    events, _ = inspect_events(draft["events"], True, stamp)
    if progress != work_signals.current(events):
        return None
    marks = progress["marks"]
    last = events[-1]
    if draft["state"] == "active":
        if draft.get("unmatchedStop"):
            # A single Stop could concern any of several drafts. Never pick one by recency.
            session = groups.get(draft["id"])
            if session and counts[session] == 1:
                return "gap"
        elif last["event"] == "tested" and instant(stamp) - instant(last["at"]) >= WAIT:
            return "waiting"
    if draft["state"] == "review" and last["event"] == "deliver":
        if progress["round"] > 1:
            return "revision"
        if "tested" not in marks:
            return "untested"
    return None


def annotate(data, groups, stamp):
    if not data["enabled"] or data["muted"] or data.get("first"):
        return
    counts = Counter(groups[d["id"]] for d in data["drafts"]
                     if d.get("unmatchedStop") and d["id"] in groups)
    buckets = {name: [] for name in ORDER}
    for draft in data["drafts"]:
        try:
            name = reason(draft, groups, counts, stamp)
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if name:
            buckets[name].append(draft)
    queue = []
    for name, drafts in buckets.items():
        drafts.sort(key=lambda d: d["events"][-1]["at"], reverse=True)
        queue.extend(dict(draft=d["id"], reason=name, step=len(d["events"])) for d in drafts)
    if queue:
        data["reviewQueue"] = queue


# Created only on explicit deferral. One replaceable decision for each draft.
HOLDS = """CREATE TABLE IF NOT EXISTS review_holds_v1(
 scope TEXT, draft TEXT, rev INTEGER NOT NULL, reason TEXT NOT NULL, until TEXT NOT NULL,
 active INTEGER NOT NULL CHECK(active IN (0,1)), token TEXT NOT NULL,
 PRIMARY KEY(scope,draft),
 FOREIGN KEY(scope,draft) REFERENCES companion_drafts_v1(scope,id) ON DELETE CASCADE)"""
RESET = """CREATE TRIGGER IF NOT EXISTS review_reset_v1
 AFTER UPDATE OF rev,handle ON companion_drafts_v1
 BEGIN DELETE FROM review_holds_v1 WHERE scope=OLD.scope AND draft=OLD.id; END"""


def setup(db, gap):
    db.execute(HOLDS)
    db.execute(RESET)
    if gap:
        # No copies of session or turn identifiers. A new turn or revoked session
        # invalidates a gap decision even when the draft itself did not change.
        for suffix, event in (("new", "UPDATE OF turn_hash"), ("end", "DELETE")):
            guard = "WHEN OLD.turn_hash <> NEW.turn_hash" if suffix == "new" else ""
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS review_gap_{suffix}_v1
                AFTER {event} ON hub_turn_checks {guard}
                BEGIN DELETE FROM review_holds_v1 WHERE scope=OLD.scope AND reason='gap'
                  AND draft IN (SELECT draft FROM hub_routes
                                WHERE scope=OLD.scope AND session=OLD.session); END""")


def controls(db, scope, data, gaps, stamp):
    from work_check import instant

    if not data.get("reviewQueue"):
        return
    saved = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_holds_v1'").fetchone():
        saved = {row["draft"]: row for row in db.execute(
            "SELECT * FROM review_holds_v1 WHERE scope=?", (scope,))}
    revisions = {d["id"]: d["rev"] for d in data["drafts"]}
    result = {}
    for entry in data["reviewQueue"]:
        draft, name = entry["draft"], entry["reason"]
        rev = revisions[draft]
        row = saved.get(draft)
        until = None
        if row and row["active"] and row["rev"] == rev and row["reason"] == name:
            try:
                if timedelta(0) < instant(row["until"]) - instant(stamp) <= WAIT:
                    until = row["until"]
            except (ValueError, TypeError, OverflowError):
                pass  # Invalid local metadata cannot suppress a review.
        # Optimistic concurrency only. Never persist this fingerprint or expose a turn ID.
        marker = gaps[draft][1] if name == "gap" else ""
        fields = (data["tag"], draft, str(rev), name, marker, row["token"] if row else "", until or "")
        result[draft] = dict(version=sha256("|".join(fields).encode()).hexdigest(), until=until)
    data["reviewControls"] = result


def change(db, scope, c, data, stamp):
    from work_check import instant

    control = data.get("reviewControls", {}).get(c.task)
    if not c.nonce or c.title or c.criterion or not control or c.plan != control["version"]:
        raise ValueError("Stale review decision")
    draft = next(d for d in data["drafts"] if d["id"] == c.task)
    entry = next(e for e in data["reviewQueue"] if e["draft"] == c.task)
    defer = c.action == "companion_defer"
    if c.rev != draft["rev"] or c.value != entry["reason"] or defer == bool(control["until"]):
        raise ValueError("Review changed")
    setup(db, c.value == "gap")
    db.execute("DELETE FROM review_holds_v1 WHERE scope=? AND until<=?", (scope, stamp))
    # Retain a changed version after restore so an old browser tab cannot replay a deferral.
    until = (instant(stamp) + WAIT).isoformat() if defer else control["until"]
    db.execute("""INSERT OR REPLACE INTO review_holds_v1(scope,draft,rev,reason,until,active,token)
                  VALUES(?,?,?,?,?,?,?)""", (scope,c.task,c.rev,c.value,until,int(defer),uuid4().hex))
