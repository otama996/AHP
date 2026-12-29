"""Standalone shared board. Run separately from the private AHP application."""
from contextlib import asynccontextmanager, closing
from collections import OrderedDict
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import time

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
import model_board
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
import uvicorn


PATH = "/v1/leaderboard"
MODEL_PATH = "/v1/models"


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    points: int = Field(ge=0, le=1000)  # tenths of a point


def transact(path, method, member, points):
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("BEGIN" if method=="GET" else "BEGIN IMMEDIATE")
        if method=="DELETE":
            db.execute("DELETE FROM participants WHERE member=?", (member,))
            return {"removed": True}
        if method=="PUT":
            db.execute("""INSERT INTO participants(member,points) VALUES(?,?)
                          ON CONFLICT(member) DO UPDATE SET points=excluded.points
                          WHERE participants.points<>excluded.points""",
                       (member,points))
        mine = db.execute("SELECT points FROM participants WHERE member=?", (member,)).fetchone()
        # A fixed-size histogram keeps the response bounded and contains no identifiers.
        counts = [0]*1001
        for value,n in db.execute("SELECT points,count(*) FROM participants GROUP BY points"):
            counts[value] = n
        return {"counts":counts,"mine":mine[0] if mine else None}


def model_transaction(path, method, member, rows):
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN" if method=="GET" else "BEGIN IMMEDIATE")
        if method in ("PUT","DELETE"):
            db.execute("DELETE FROM model_entries WHERE member=?", (member,))
            if method == "DELETE":
                return {"removed": True}
            db.executemany("INSERT INTO model_entries VALUES(?,?,?,?,?,?,?,?)",
                [(member,r.model,r.first,r.solved,r.checked,r.errors,r.timed,r.ms) for r in rows])
        return {"rows":[dict(row) for row in db.execute("""
            SELECT model, count(*) contributors, sum(first_n) AS first, sum(solved) solved,
                   sum(checked) checked, sum(errors) errors, sum(timed) timed, sum(ms) ms
            FROM model_entries GROUP BY model ORDER BY contributors DESC, model LIMIT 128""")]}


def create_app(path):
    # Bound memory even with many one-off clients. Behind a proxy enforce limits
    # at the edge as well. Never read untrusted forwarding headers here.
    windows = OrderedDict()
    @asynccontextmanager
    async def lifespan(app):
        path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS participants(
                       member TEXT PRIMARY KEY, points INTEGER NOT NULL CHECK(points BETWEEN 0 AND 1000))""")
            db.execute("CREATE INDEX IF NOT EXISTS by_points ON participants(points)")
            db.execute("""CREATE TABLE IF NOT EXISTS model_entries(
              member TEXT NOT NULL, model TEXT NOT NULL, first_n INTEGER NOT NULL,
              solved INTEGER NOT NULL, checked INTEGER NOT NULL, errors INTEGER NOT NULL,
              timed INTEGER NOT NULL, ms INTEGER NOT NULL, PRIMARY KEY(member,model))""")
        yield

    app = FastAPI(lifespan=lifespan,openapi_url=None,redirect_slashes=False)

    @app.middleware("http")
    async def guard(request, call_next):
        write = request.method != "GET"
        key = (request.client.host if request.client else "unknown",write)
        start, count = windows.pop(key,(time.monotonic(),0))
        if time.monotonic()-start >= 60:
            start,count = time.monotonic(),0
        windows[key] = start,count+1
        if len(windows)>4096:
            windows.popitem(last=False)
        if count >= (30 if write else 120):
            result = JSONResponse({"error":"Rate limited"},429,headers={"Retry-After":"60"})
        elif request.url.query or any(len(request.headers.getlist(name)) > 1
                                     for name in ("authorization", "content-type", "content-length")):
            result = JSONResponse({"error":"Invalid request"},400)
        else:
            try:
                result = await call_next(request)
            except Exception:
                result = JSONResponse({"error":"Unavailable"},503)
        result.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
                               "Referrer-Policy":"no-referrer", "Cross-Origin-Resource-Policy":"same-origin",
                               "Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'"})
        return result

    @app.api_route(MODEL_PATH,methods=["GET","PUT","DELETE"])
    @app.api_route(PATH,methods=["GET","PUT","DELETE"])
    async def board(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        method = request.method
        auth = request.headers.get("authorization","")
        member = None
        models = request.url.path == MODEL_PATH
        if "authorization" in request.headers or method!="GET":
            if not re.fullmatch(r"Bearer [0-9a-f]{64}",auth):
                raise HTTPException(401,"Participant credential required")
            member = sha256((("models:" if models else "")+auth[7:]).encode()).hexdigest()
        points = None
        if method=="PUT":
            maximum = 4096 if models else 128
            length = request.headers.get("content-length")
            if length is not None:
                if not re.fullmatch("[0-9]{1,18}", length):
                    raise HTTPException(400,"Invalid length")
                if int(length) > maximum:
                    raise HTTPException(413,"Too large")
            raw = bytearray()
            async for part in request.stream():
                if len(raw)+len(part)>maximum:
                    raise HTTPException(413,"Too large")
                raw.extend(part)
            if length is not None and len(raw) != int(length):
                raise HTTPException(400,"Length mismatch")
            if (request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json"
                    or "content-encoding" in request.headers):
                raise HTTPException(415,"JSON required")
            try:
                points = (model_board.Submission.model_validate_json(raw).rows if models
                          else Submission.model_validate_json(raw).points)
            except ValueError:
                raise HTTPException(422,"Invalid points") from None
        else:
            async for part in request.stream():
                if part:
                    raise HTTPException(400,"Unexpected body")
        return await run_in_threadpool(model_transaction if models else transact,path,method,member,points)

    return app


app = create_app(Path(__file__).resolve().parents[1]/"data"/"leaderboard.db")
if __name__=="__main__":
    uvicorn.run(app,host="127.0.0.1",port=18762,proxy_headers=False,access_log=False,
                limit_concurrency=64,timeout_keep_alive=5)
