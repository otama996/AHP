"""Opt-in, task-bound timers and in-panel suggestions. No background observers."""
import json
from datetime import datetime, timedelta
from math import ceil
from uuid import uuid4

TABLE = """CREATE TABLE IF NOT EXISTS focus_v1 (
    scope TEXT NOT NULL, seq INTEGER NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
    at TEXT NOT NULL, kind TEXT NOT NULL, task TEXT NOT NULL, detail TEXT NOT NULL,
    PRIMARY KEY(scope,seq), UNIQUE(scope,nonce))"""
DURATIONS = ("10", "25", "45")
COOLDOWN = timedelta(minutes=10)
VISIBLE = timedelta(minutes=15)
MUTE = timedelta(minutes=30)
DAY = timedelta(hours=24)
LIMIT = 3


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus_v1'").fetchone()


def erase(db, scope):
    if exists(db):
        db.execute("DELETE FROM focus_v1 WHERE scope=?", (scope,))


def seconds(start, end):
    # Keep fractional seconds across short pauses. Round only for the display.
    return max(0, (end-start).total_seconds())


def eligible(db, scope, task):
    return db.execute("""SELECT 1 FROM tasks t JOIN goals g ON g.id=t.goal AND g.scope=t.scope
        WHERE t.scope=? AND t.id=? AND t.state='active' AND g.source IN ('manual','verify-v1','reasoning-v1')""",
        (scope, task)).fetchone()


def assessing(db, scope):
    return bool(db.execute("""SELECT 1 FROM tasks t JOIN goals g ON g.id=t.goal AND g.scope=t.scope
        WHERE t.scope=? AND t.state='active' AND g.source LIKE 'logic-%'""", (scope,)).fetchone())


class Focus:
    """Replay only this project's explicitly enabled focus events, in commit order."""
    def __init__(self, db, scope, stamp):
        self.db, self.scope = db, scope
        self.rev = 0
        self.enabled = self.prompts = False
        self.active = self.notice = self.muted = None
        self.sessions, self.offers, self.trace = [], [], []
        self.rework = {}
        self.now = datetime.fromisoformat(stamp)
        if exists(db):
            for row in db.execute("SELECT * FROM focus_v1 WHERE scope=? ORDER BY seq", (scope,)):
                self.rev = row["seq"]
                at = datetime.fromisoformat(row["at"])
                self.advance(at)
                self.reduce(row["kind"], row["task"], at, json.loads(row["detail"]))
        self.advance(self.now)

    def advance(self, at):
        block = self.active
        if block and block["running"] is not None:
            due = block["running"] + timedelta(seconds=block["limit"]-block["elapsed"])
            if at >= due:
                self.end("elapsed", due)
                self.offer("break", block["task"], due, block["limit"]//60)
        if self.notice and at >= self.notice["until"]:
            self.notice = None
        if self.muted and at >= self.muted:
            self.muted = None

    def offer(self, reason, task, at, count):
        if not self.prompts or self.notice or (self.muted and at < self.muted):
            return
        if self.offers and at-self.offers[-1] < COOLDOWN:
            return
        if len(self.offers) >= LIMIT and self.offers[-LIMIT] > at-DAY:
            return
        self.offers.append(at)
        self.notice = dict(reason=reason, task=task, at=at, count=count, until=at+VISIBLE)
        self.trace.append(dict(reason=reason, task=task, at=at.isoformat(), count=count,
                               response=None, seq=self.rev))

    def end(self, reason, at):
        block = self.active
        if block:
            if block["running"] is not None:
                block["elapsed"] += seconds(block["running"], at)
            block.update(ended=at.isoformat(), reason=reason, running=None)
            self.sessions.append(block)
            self.active = None
        self.notice = None

    def reduce(self, kind, task, at, detail):
        block = self.active
        if kind == "enable":
            self.enabled = True
        elif kind == "disable":
            self.end(kind, at)
            self.enabled = self.prompts = False
            self.muted = None
            self.rework.clear()
        elif kind in ("prompt_on","prompt_off"):
            self.prompts = kind == "prompt_on"
            self.notice = self.muted = None
        elif kind in ("dismiss","helpful","mute"):
            if self.notice:
                self.trace[-1]["response"] = kind
            self.notice = None
            if kind == "mute":
                self.muted = at+MUTE
        elif kind == "unmute":
            self.muted = None
        elif kind == "start":
            self.notice = None
            self.rework.setdefault(task, 0)
            self.active = dict(task=task, step=detail["step"], limit=detail["minutes"]*60,
                               started=at.isoformat(), running=at, elapsed=0, interruptions=0,
                               pauses=0, away=None, returns=[], seq=self.rev)
        elif kind in ("stop","assessment"):
            self.end(kind, at)
        elif kind in ("revise","silent_revise"):
            self.rework[task] += 1
            if kind == "revise" and self.rework[task] >= 2 and not block:
                self.offer("revise", task, at, self.rework[task])
        elif kind in ("finish","cancel","submit","done"):
            if block and task == block["task"]:
                self.end(kind, at)
            if self.notice and self.notice["task"] == task:
                self.notice = None
            if kind != "submit":
                self.rework.pop(task, None)
        elif block and block["task"] == task:
            if kind in ("pause","interrupt") and block["running"] is not None:
                block["elapsed"] += seconds(block["running"], at)
                block["running"] = None
                if kind == "pause":
                    block["pauses"] += 1
                else:
                    block["interruptions"] += 1
                    block["away"] = at
                self.notice = None
            elif kind == "resume" and block["running"] is None:
                block["running"] = at
                if block["away"] is not None:
                    block["returns"].append(int(seconds(block["away"], at)))
                    block["away"] = None
                    if block["interruptions"] >= 2:
                        self.offer("return", task, at, block["interruptions"])

    def append(self, kind, task="", detail=None, nonce=None, digest=""):
        self.db.execute(TABLE)
        self.db.execute("INSERT INTO focus_v1 VALUES(?,?,?,?,?,?,?,?)",
                        (self.scope,self.rev+1,nonce or uuid4().hex,digest,self.now.isoformat(),
                         kind,task,json.dumps(detail or {},ensure_ascii=False)))

    def command(self, c, digest):
        kind = c.action.removeprefix("focus_")
        if not c.nonce:
            raise ValueError("Request ID required")
        if self.rev:
            old = self.db.execute("SELECT digest FROM focus_v1 WHERE scope=? AND nonce=?",
                                  (self.scope,c.nonce)).fetchone()
            if old:
                if old["digest"] != digest:
                    raise ValueError("Reused id")
                return
        if c.rev != self.rev or c.plan or c.criterion:
            raise ValueError("Stale focus command")
        if kind == "clear" and c.value == "erase-focus":
            erase(self.db,self.scope)
            return
        if kind != "start" and (c.task or c.title or c.value):
            raise ValueError("Unexpected fields")
        if not self.enabled and kind != "enable":
            raise PermissionError
        data = {}
        if kind == "start":
            if self.active or c.value not in DURATIONS or not eligible(self.db,self.scope,c.task):
                raise ValueError("Unavailable task or duration")
            if assessing(self.db,self.scope):
                raise ValueError("Assessment in progress")
            data = dict(minutes=int(c.value),step=c.title)
        elif kind == "enable" and not self.enabled:
            pass
        elif kind == "disable" or (kind == "stop" and self.active):
            pass
        elif kind in ("prompt_on","prompt_off") and self.prompts != (kind == "prompt_on"):
            pass
        elif kind in ("dismiss","helpful") and self.notice:
            pass
        elif self.prompts and ((kind == "mute" and not self.muted) or (kind == "unmute" and self.muted)):
            pass
        else:
            raise ValueError("Unsupported focus operation")
        self.append(kind,c.task,data,c.nonce,digest)

    def observe(self, task, action, state, rev):
        if not self.enabled:
            return
        if action in ("assess","resume") and assessing(self.db,self.scope):
            if self.active or self.notice:
                self.append("assessment")
            return
        if task not in self.rework:
            return
        if action in ("pause","resume","interrupt"):
            if not self.active or self.active["task"] != task:
                return
        elif state == "done":
            action = "done" if action == "answer" else "finish"
        elif action not in ("submit","revise","cancel"):
            return
        if action == "revise" and assessing(self.db,self.scope):
            action = "silent_revise"
        self.append(action,task,dict(revision=rev))

    def view(self):
        result = dict(enabled=self.enabled,rev=self.rev)
        if not self.enabled:
            return result
        def display(block):
            item = {k:v for k,v in block.items() if k not in ("running","away")}
            if block["running"] is not None:
                item["elapsed"] += seconds(block["running"], self.now)
            item["elapsed"] = int(item["elapsed"])
            item["paused"] = block["running"] is None
            return item
        active = display(self.active) if self.active else None
        notice = None
        if self.notice:
            notice = dict(reason=self.notice["reason"],task=self.notice["task"],
                          count=self.notice["count"],expiresIn=ceil((self.notice["until"]-self.now).total_seconds()))
        recent = [s for s in self.sessions if self.now-timedelta(days=7) < datetime.fromisoformat(s["ended"]) <= self.now]
        totals = dict(blocks=len(recent), seconds=int(sum(s["elapsed"] for s in recent)),
                      interruptions=sum(s["interruptions"] for s in recent),
                      returns=sum(len(s["returns"]) for s in recent))
        result.update(prompts=self.prompts, active=active, notice=notice,
                      mutedUntil=self.muted.isoformat() if self.muted else None,
                      mutedSeconds=ceil((self.muted-self.now).total_seconds()) if self.muted else 0,
                      recent=[display(s) for s in reversed(self.sessions[-10:])],
                      trace=self.trace[-10:][::-1], totals=totals)
        return result
