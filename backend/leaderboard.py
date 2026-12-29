"""Signed local bridge to a participant-selected, independent score board."""
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import re
import secrets
from threading import Lock
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

import ai_scores
import global_access as hub
from leaderboard_server import PATH, MODEL_PATH
import model_board


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["status","view","publish","leave","forget"]
    server: str = Field(default="",max_length=270)
    expected: float | None = Field(default=None,ge=0,le=100)


parse = TypeAdapter(Request | model_board.Request).validate_json


class RateLimited(Exception):
    pass


class Histogram(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    counts: list[Annotated[int,Field(ge=0,le=2**31-1)]] = Field(min_length=1001,max_length=1001)
    mine: int | None = Field(ge=0,le=1000)


def ranking(data):
    """Competition ranks, with all ties at the cutoff and a pinned personal row."""
    total = sum(data.counts)
    if data.mine is not None and not data.counts[data.mine]:
        raise ValueError("Missing personal score")
    rows = []
    higher = 0
    mine = None
    for points in range(1000,-1,-1):
        tied = data.counts[points]
        if not tied:
            continue
        rank = higher+1
        row = dict(rank=rank,score=points/10,tied=tied)
        if points==data.mine:
            # Round up to avoid claiming a narrower band (or displaying 'top 0%').
            top = ((rank*10000+total-1)//total)/100 if total>1 else None
            mine = dict(**row,top=top)
        if rank<=10 or points==data.mine:
            rows.append(row)
        higher += tied
    return dict(total=total,mine=mine,rows=rows)


def origin(value):
    # Accept an origin only. The path is fixed and the client never follows redirects.
    match = re.fullmatch(r"(https?)://([a-zA-Z0-9.-]{1,253})(?::([1-9][0-9]{0,4}))?/?",value)
    if not match:
        raise ValueError("Invalid board address")
    scheme,host,port = match.groups()
    if (scheme=="http" and host!="127.0.0.1" or port and int(port)>65535 or
            any(not label or len(label)>63 or label.startswith("-") or label.endswith("-")
                for label in host.split("."))):
        raise ValueError("Invalid board address")
    return scheme+"://"+host.lower()+(":"+port if port else "")


def exchange(server,action,token,points,*,models=False):
    target = urlsplit(origin(server))
    connection = HTTPSConnection if target.scheme=="https" else HTTPConnection
    client = connection(target.hostname,target.port,timeout=5)
    headers = {"User-Agent":"AHP-Leaderboard/1.0"}
    if token:
        headers["Authorization"] = "Bearer "+token
    body = None
    if action=="publish":
        headers["Content-Type"] = "application/json"
        body = json.dumps({"rows":points} if models else {"points":points},separators=(",",":"))
    try:
        client.request({"view":"GET","publish":"PUT","leave":"DELETE"}[action],
                       MODEL_PATH if models else PATH,body,headers)
        response = client.getresponse()
        if response.status==429:
            raise RateLimited
        if response.status!=200:
            raise ValueError("Board unavailable")
        if response.headers.get_content_type() != "application/json" or response.getheader("Content-Encoding"):
            raise ValueError("Expected uncompressed JSON")
        limit = 128 if action == "leave" else 65536 if models else 16384
        raw = response.read(limit+1)
        if len(raw)>limit:
            raise ValueError("Oversized board")
        if action=="leave":
            confirmation = json.loads(raw)
            if not isinstance(confirmation,dict) or set(confirmation) != {"removed"} or confirmation["removed"] is not True:
                raise ValueError("Deletion unconfirmed")
            return None
        if models:
            return model_board.Board.model_validate_json(raw).model_dump()
        data = Histogram.model_validate_json(raw)
        if (action=="publish" and data.mine!=points) or (not token and data.mine is not None):
            raise ValueError("Unexpected participant")
        return ranking(data)
    finally:
        client.close()


def state(db,store):
    enabled = bool(store.settings(db)["enabled"])
    entry = None
    if hub.exists(db,"leaderboard_membership"):
        entry = db.execute("SELECT server,token FROM leaderboard_membership WHERE scope=?",
                           (store.scope,)).fetchone()
    score = ai_scores.summarize(ai_scores.visible(db,store.scope))["score"] if enabled else None
    return dict(enabled=enabled,score=score,server=entry[0] if entry else ""),entry and entry[1]


_operations = Lock()


def execute(store,cmd):
    if isinstance(cmd, model_board.Request):
        with _operations:
            return model_board.execute(store,cmd)
    return personal(store,cmd)


def personal(store,cmd):
    if (cmd.action=="publish")!=(cmd.expected is not None):
        raise ValueError("Unexpected fields")
    if cmd.action=="status" and cmd.server:
        raise ValueError("Status is local only")
    server = origin(cmd.server) if cmd.action!="status" else ""
    # Serialize updates and withdrawals across tabs, without holding SQLite over the network.
    with _operations:
        token = None
        points = None
        local = dict(enabled=False,score=None,server="")
        if store.path.is_file() and store.path.stat().st_size:
            with store.tx(readonly=cmd.action!="publish") as db:
                local,token = state(db,store)
                if cmd.action=="publish":
                    if local["score"] is None or local["score"]!=cmd.expected:
                        return dict(**local,error="changed")
                    points = round(local["score"]*10)
                    if not token:
                        # Commit first so that a lost reply never strands an uploaded score.
                        token = secrets.token_hex(32)
                        db.execute("""CREATE TABLE IF NOT EXISTS leaderboard_membership(
                                   scope TEXT PRIMARY KEY,server TEXT NOT NULL,token TEXT NOT NULL)""")
                        db.execute("INSERT INTO leaderboard_membership VALUES(?,?,?)",
                                   (store.scope,server,token))
                        local["server"] = server
        if cmd.action=="status":
            return local
        if (token and server!=local["server"]) or (not token and cmd.action!="view"):
            return dict(**local,error="changed")
        if cmd.action=="view" and not local["enabled"]:
            token = None
        try:
            result = None if cmd.action=="forget" else exchange(server,cmd.action,token,points)
        except RateLimited:
            return dict(**local,error="limited")
        except (OSError,HTTPException,ValueError,RecursionError):
            return dict(**local,error="unavailable")
        if cmd.action in ("leave","forget"):
            with store.tx() as db:
                db.execute("DELETE FROM leaderboard_membership WHERE scope=? AND token=?",
                           (store.scope,token))
            local["server"] = ""
        return dict(**local,board=result)
