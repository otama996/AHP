"""Independent, explicit model contributions. No messages, times of day or project identifiers."""
from hashlib import sha256
from http.client import HTTPException
import json
import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

import global_access as hub
import model_stats


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Request(Strict):
    kind: Literal["models"]
    action: Literal["status", "view", "publish", "leave", "forget"]
    server: str = Field(default="", max_length=270)
    expected: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


# Only standard model identifiers are shareable. Private aliases stay on this device.
MODEL = r"^(?:gpt-[4-9](?:\.[0-9])?o?|o[1-9]|codex)(?:-codex)?(?:-mini|-nano|-max|-pro|-spark)?$"


class Aggregate(Strict):
    model: str = Field(pattern=MODEL)
    first: int = Field(ge=0, le=10**10)
    solved: int = Field(ge=0, le=10**10)
    checked: int = Field(ge=0, le=10**10)
    errors: int = Field(ge=0, le=10**10)
    timed: int = Field(ge=0, le=10**10)
    ms: int = Field(ge=0, le=8_000_000_000_000_000)

    @model_validator(mode="after")
    def validate_counts(self):
        if (self.solved > self.first or self.errors + self.solved > self.checked
                or self.ms > self.timed * 86_400_000 or not (self.first or self.checked or self.timed)):
            raise ValueError("Inconsistent counts")
        return self


class Contribution(Aggregate):
    @model_validator(mode="after")
    def bounded(self):
        if max(self.first, self.checked, self.timed) > 10000:
            raise ValueError("Too many observations")
        return self


class Submission(Strict):
    rows: list[Contribution] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def distinct(self):
        if len({r.model for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate model")
        return self


class Public(Aggregate):
    contributors: int = Field(ge=1, le=10**8)


class Board(Strict):
    rows: list[Public] = Field(max_length=128)

    @model_validator(mode="after")
    def plausible_totals(self):
        if len({row.model for row in self.rows}) != len(self.rows):
            raise ValueError("Duplicate aggregate")
        for row in self.rows:
            observations = (row.first, row.checked, row.timed)
            if (max(observations) > 10000 * row.contributors
                    or sum(observations) < row.contributors):
                raise ValueError("Inconsistent contributor count")
        return self


def state(store, db):
    data = model_stats.view(store, db=db)
    entry = None
    if hub.exists(db, "model_membership"):
        entry = db.execute("SELECT server,token FROM model_membership WHERE scope=?", (store.scope,)).fetchone()
    rows = []
    for original in data.get("byModel", []):
        try:
            rows.append(Contribution.model_validate({k:original[k] for k in Contribution.model_fields}).model_dump())
        except ValueError:
            continue
    rows = sorted(rows, key=lambda r:(-r["checked"], -r["timed"], r["model"]))[:16]
    digest = sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() if rows else None
    return dict(server=entry[0] if entry else "", preview=rows, expected=digest,
                skipped=len(data.get("byModel", []))-len(rows)), entry and entry[1]


def execute(store, cmd):
    import leaderboard
    if (cmd.action == "publish") != (cmd.expected is not None) or (cmd.action == "status" and cmd.server):
        raise ValueError("Invalid fields")
    server = leaderboard.origin(cmd.server) if cmd.action != "status" else ""
    local = dict(server="", preview=[], expected=None, skipped=0)
    token = None
    if store.path.is_file() and store.path.stat().st_size:
        with store.tx(readonly=cmd.action != "publish") as db:
            local, token = state(store, db)
            if cmd.action == "publish":
                if not local["preview"] or local["expected"] != cmd.expected:
                    return dict(**local, error="changed")
                if not token:
                    token = secrets.token_hex(32)
                    db.execute("""CREATE TABLE IF NOT EXISTS model_membership(
                        scope TEXT PRIMARY KEY,server TEXT NOT NULL,token TEXT NOT NULL)""")
                    db.execute("INSERT INTO model_membership VALUES(?,?,?)", (store.scope,server,token))
                    local["server"] = server
    if cmd.action == "status":
        return local
    if (token and server != local["server"]) or (not token and cmd.action != "view"):
        return dict(**local, error="changed")
    try:
        result = None if cmd.action == "forget" else leaderboard.exchange(
            server, cmd.action, None if cmd.action == "view" else token, local["preview"], models=True)
    except leaderboard.RateLimited:
        return dict(**local, error="limited")
    except (OSError, HTTPException, ValueError, RecursionError):
        return dict(**local, error="unavailable")
    if cmd.action in ("leave", "forget"):
        with store.tx() as db:
            db.execute("DELETE FROM model_membership WHERE scope=? AND token=?", (store.scope,token))
        local["server"] = ""
    return dict(**local, board=result)
