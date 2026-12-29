import json
import os
from hashlib import sha256
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from dimensions import DIMENSIONS
from report_view import ViewProof, read_reports
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from history import metadata as history_metadata
from analysis_queue import metadata as analysis_metadata
from workflow import Workflow
import local_review
import unified
import coach
import ai_scores
import model_stats
import leaderboard
import context_store
import task_history
import codex_sync
from storage_paths import writable_root
import runtime_status
import dot_demo
import sqlite3
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config/local.json").read_text(encoding="utf-8-sig"))
if CFG["host"] != "127.0.0.1":
    raise ValueError("Only loopback is supported")
metadata = MetaData()
schema = Table("schema_version", metadata, Column("version", Integer, primary_key=True))
dist = str((ROOT / "extension/dist").resolve())
fingerprint = sha256(dist.encode("utf-16-le" if os.name == "nt" else "utf-8")).hexdigest()[:32]
EXTENSION_ORIGIN = "chrome-extension://" + "".join(chr(97 + int(x, 16)) for x in fingerprint)


def portrait_summary(report):
    """Project only the two public metrics of the verified local pair."""
    try:
        joint=report["joint"]
        score=joint["overall"]["score"]
        level=joint["confidence"]["level"]
    except (KeyError, TypeError):
        return None
    if score is not None and (type(score) not in (int,float) or not 0 <= score <= 100):
        return None
    if level not in ("低","中","高","不足"):
        return None
    return {"score":score, "confidence":level}


def create_app(url=None, *, test_fixture=None, coach_store=None):
    if test_fixture and not url:
        raise ValueError("Test database required")
    @asynccontextmanager
    async def lifespan(app):
        db = writable_root(ROOT) / CFG["database"]
        if not url:
            db.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url or f"sqlite:///{db.as_posix()}")
        try:
            with engine.begin() as conn:
                metadata.create_all(conn)
                version = conn.execute(select(schema)).scalar_one_or_none()
                if version is None:
                    conn.execute(schema.insert().values(version=1))
                if version in (None, 1):
                    history_metadata.create_all(conn)
                    analysis_metadata.create_all(conn)
            app.state.engine = engine
            app.state.workflow = Workflow(engine, test_fixture)
            worker=None if url else codex_sync.Worker(lambda:coach.local_store(ROOT))
            if worker:
                worker.thread.start()
                app.state.sync_worker=worker
            try:
                yield
            finally:
                if worker:
                    worker.stop.set()
                    worker.thread.join(timeout=5)
                app.state.workflow.close()
        finally:
            engine.dispose()

    api = FastAPI(title="AI Human Profile", lifespan=lifespan)
    api.state.codex_path = None if url else local_review.CODEX
    api.state.view_proof = ViewProof(Path(dist) / "local-view.bin")
    api.state.coach = coach_store
    api.state.sync_worker = None
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=[CFG["host"]])

    @api.get(f"/api/{CFG['apiVersion']}/health")
    def health(request: Request, instance: str | None = None):
        origin = request.headers.get("origin", "")
        if ((instance is not None and "chrome-extension://"+instance != EXTENSION_ORIGIN)
                or (origin.startswith("chrome-extension://") and origin != EXTENSION_ORIGIN)):
            raise HTTPException(409, "Different AHP installation")
        try:
            with api.state.engine.connect() as conn:
                if conn.execute(select(schema.c.version)).scalar_one() != 1:
                    raise HTTPException(503, "Unsupported schema")
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable") from None
        result = {"service": "ahp", "status": "ok", "apiVersion": CFG["apiVersion"]}
        if instance is not None:
            result["matched"] = True
        return result

    def extension_only(request, action):
        if request.headers.getlist("origin") != [EXTENSION_ORIGIN] or request.headers.get("x-ahp") != action:
            raise HTTPException(403, "Extension origin required")

    async def signed_body(request,response,action):
        extension_only(request,action)
        response.headers["Cache-Control"]="no-store"
        raw=bytearray()
        async for part in request.stream():
            if len(raw)+len(part)>4096:
                raise HTTPException(413,"Too large")
            raw.extend(part)
        purpose=action+":"+sha256(raw).hexdigest()
        if not api.state.view_proof.accept(request.headers.get("x-ahp-proof",""),purpose):
            raise HTTPException(403,"Invalid proof")
        if url and api.state.coach is None:
            raise HTTPException(404,"No test store")
        return raw

    @api.post(f"/api/{CFG['apiVersion']}/local/context")
    async def local_context(request: Request, response: Response):
        raw = await signed_body(request,response,"context")
        try:
            return await run_in_threadpool(context_store.execute, api.state.coach or coach.local_store(ROOT), raw)
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(422,"Invalid context request") from None
        except Exception:
            raise HTTPException(503,"Local context unavailable") from None

    @api.post(f"/api/{CFG['apiVersion']}/local/leaderboard")
    async def local_leaderboard(request: Request, response: Response):
        raw=await signed_body(request,response,"leaderboard")
        try:
            cmd=leaderboard.parse(raw)
            store=api.state.coach or coach.local_store(ROOT)
            return await run_in_threadpool(leaderboard.execute,store,cmd)
        except (ValueError,OverflowError,TypeError):
            raise HTTPException(422,"Invalid board request") from None
        except Exception:
            raise HTTPException(503,"Leaderboard unavailable") from None

    @api.post(f"/api/{CFG['apiVersion']}/local/models")
    async def local_models(request: Request, response: Response):
        raw=await signed_body(request,response,"models")
        try:
            ai_scores.Request.model_validate_json(raw)  # Only {"action":"view"}.
        except ValueError:
            raise HTTPException(422,"Model reports are read-only") from None
        try:
            return await run_in_threadpool(model_stats.view,api.state.coach or coach.local_store(ROOT))
        except Exception:
            raise HTTPException(503,"Model report unavailable") from None

    @api.post(f"/api/{CFG['apiVersion']}/local/score")
    async def local_score(request: Request, response: Response):
        raw=await signed_body(request,response,"score")
        try:
            cmd=ai_scores.Request.model_validate_json(raw)
            store=api.state.coach or coach.local_store(ROOT)
            return await run_in_threadpool(ai_scores.execute,store,cmd)
        except PermissionError:
            raise HTTPException(403,"Growth consent required") from None
        except (ValueError,OverflowError,TypeError):
            raise HTTPException(422,"Score API is read-only") from None
        except Exception:
            raise HTTPException(503,"Scoring unavailable") from None

    @api.post(f"/api/{CFG['apiVersion']}/local/coach")
    async def coaching(request: Request, response: Response):
        extension_only(request,"coach")
        response.headers["Cache-Control"]="no-store"
        raw=await request.body()
        if len(raw)>4096:
            raise HTTPException(413,"Too large")
        purpose="coach:"+sha256(raw).hexdigest()
        if not api.state.view_proof.accept(request.headers.get("x-ahp-proof",""),purpose):
            raise HTTPException(403,"Invalid proof")
        try:
            cmd=coach.Command.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(422,"Invalid request") from None
        return await run_in_threadpool(coach_command,cmd)

    def coach_command(cmd):
        try:
            store=api.state.coach
            if cmd.action in ("first_quick","first_quick_directory","first_directory","first_start"):
                external = bool(cmd.task)
                # Fixture servers use simulated MCP events and never inspect the real user profile.
                preflight = (dict(ready=True,issues=[]) if store is not None or url
                             else runtime_status.trial_check(external))
                if not preflight["ready"]:
                    raise HTTPException(409,dict(reason="setup",external=external,issues=preflight["issues"]))
            if cmd.action.startswith("dot_"):
                if url and store is None:
                    raise HTTPException(404,"No test store")
                path = store.path.parent / "dot-demo.db" if store else dot_demo.DEFAULT_DB
                return dot_demo.control(path, cmd, coach.now)
            if cmd.action in ("runtime_status","runtime_probe","runtime_watch"):
                watching=cmd.action=="runtime_watch"
                if cmd.task or cmd.title or (cmd.value and not watching) or cmd.rev or cmd.plan or cmd.criterion:
                    raise ValueError("Unexpected diagnostic fields")
                if store is None and url:
                    raise HTTPException(404,"No test store")
                return runtime_status.snapshot(store or coach.local_store(ROOT),api.state.sync_worker,
                    coach.now(),test=cmd.action=="runtime_probe",isolated=bool(url or store),
                    since=cmd.value if watching else None)
            plans=None
            summary=None
            if store is None:
                if url:
                    raise HTTPException(404,"No test store")
                store=coach.local_store(ROOT)
                if (cmd.action not in ("erase","disable","weekly","monthly","task_history","companion_poll","scene_report","first_preview")
                        and unified.PAIR.is_file()
                        and (cmd.action in ("enable","first_quick","first_quick_directory") or store.enabled())):
                    try:
                        report=unified.read_joint(api.state.engine)
                        plans=coach.recommendations(report)
                        summary=portrait_summary(report)
                    except (ValueError,KeyError,OSError,SQLAlchemyError,TypeError,IndexError):
                        plans=None  # generic practice only, no personal inference
            result=store.execute(cmd,plans=plans)
            if "tasks" in result and "enabled" in result:
                task_history.compact(result)
            if result.get("enabled") and summary:
                result["portraitSummary"]=summary
            return result
        except PermissionError:
            raise HTTPException(403,"Growth consent required") from None
        except (ValueError,KeyError):
            raise HTTPException(409,"Stale or invalid operation") from None
        except (sqlite3.Error,OSError):
            raise HTTPException(503,"Growth storage unavailable") from None

    @api.post(f"/api/{CFG['apiVersion']}/local/reports")
    def local_reports(request: Request, response: Response):
        codex = request.headers.get("x-ahp") == "codex-reports"
        joint = request.headers.get("x-ahp") == "unified-reports"
        purpose = "unified-reports" if joint else "codex-reports" if codex else "reports"
        extension_only(request, purpose)
        if not api.state.view_proof.accept(request.headers.get("x-ahp-proof",""), purpose):
            raise HTTPException(403, "Invalid local proof")
        response.headers["Cache-Control"] = "no-store"
        return report_rows(codex, joint)

    def report_rows(codex, joint):
        if joint:
            if url or not unified.PAIR.is_file() or not local_review.CODEX.is_file():
                raise HTTPException(404, "No paired review")
            try:
                return [unified.read_joint(api.state.engine)]
            except (OSError, ValueError, KeyError, IndexError, TypeError, SQLAlchemyError):
                raise HTTPException(409, "Check paired snapshots") from None
        if codex:
            path = api.state.codex_path
            if path is None or not path.is_file():
                raise HTTPException(404, "No published review")
            return [local_review.read_codex(path)]
        with api.state.engine.connect() as conn:
            rows = read_reports(conn, None if url else local_review.labels(),
                                None if url else local_review.annotations("ChatGPT"))
            if test_fixture:
                for row in rows:
                    row["model"] = "离线合成样本（未调用 GPT）"
            return rows

    @api.post(f"/api/{CFG['apiVersion']}/local/analysis/{{action:path}}")
    def analysis(action: str, request: Request, response: Response):
        purpose = "analysis/" + action
        extension_only(request, purpose)
        if not api.state.view_proof.accept(request.headers.get("x-ahp-proof", ""), purpose):
            raise HTTPException(403, "Invalid local proof")
        response.headers["Cache-Control"] = "no-store"
        try:
            state = api.state.workflow.command(action)
        except ValueError:
            raise HTTPException(409, "Invalid task or input") from None
        if state["status"] == "disabled" and action != "status":
            raise HTTPException(403, "Analysis disabled")
        return state

    @api.post(f"/api/{CFG['apiVersion']}/local/check")
    def check(request: Request):
        extension_only(request, "check")
        return StreamingResponse(check_events(), media_type="application/x-ndjson",
                                 headers={"Cache-Control":"no-store"})

    def check_events():
        with api.state.engine.connect() as conn:
            if conn.execute(select(schema.c.version)).scalar_one() != 1:
                yield '{"error":true}\n'
                return
            result = conn.execute(text("""
                SELECT body,digest,count(*) over() AS total FROM (
                    SELECT body,digest,row_number() OVER (
                        PARTITION BY account,workspace,conversation,message
                        ORDER BY revision DESC) AS rank_no
                    FROM chatgpt_message_revision
                ) latest WHERE rank_no=1
            """))
            checked = invalid = total = 0
            for row in result:
                total = row.total
                invalid += int(not row.body.strip() or sha256(row.body.encode()).hexdigest() != row.digest)
                checked += 1
                if checked % 32 == 0:
                    yield json.dumps(dict(checked=checked,total=total,invalid=invalid,done=False)) + "\n"
            yield json.dumps(dict(checked=checked,total=total,invalid=invalid,done=True)) + "\n"

    @api.post(f"/api/{CFG['apiVersion']}/local/summary")
    def summary(request: Request, response: Response):
        extension_only(request, "summary")
        response.headers["Cache-Control"] = "no-store"
        return read_summary(request.headers.get("x-ahp-view") == "dashboard")

    def read_summary(dashboard):
        try:
            with api.state.engine.connect() as conn:
                if conn.execute(select(schema.c.version)).scalar_one() != 1:
                    raise HTTPException(503, "Unsupported schema")
                chatgpt = dict(conn.execute(text("""
                    SELECT coalesce(sum(n), 0) AS messages, count(*) AS threads
                    FROM (
                        SELECT count(DISTINCT message) AS n
                        FROM chatgpt_message_revision
                        GROUP BY account, workspace, conversation
                    ) grouped_chats
                """)).mappings().one())
                if dashboard:
                    if test_fixture:
                        chatgpt["fixture"] = True
                    chatgpt["codexReview"] = bool(api.state.codex_path and api.state.codex_path.is_file())
                    chatgpt["jointReview"] = bool(not url and chatgpt["codexReview"] and unified.PAIR.is_file())
                    chatgpt["distribution"] = list(conn.scalars(text("""
                        SELECT count(DISTINCT message) AS n FROM chatgpt_message_revision
                        GROUP BY account,workspace,conversation ORDER BY n DESC LIMIT 100
                    """)))
                    chatgpt["dimensions"] = {name: d.indicators for name,d in DIMENSIONS.items()}
                if not inspect(conn).has_table("codex_user_revision"):
                    return {"messages": 0, "threads": 0, "unknown": 0, "chatgpt": chatgpt}
                row = conn.execute(text("""
                    SELECT count(*) AS messages, count(DISTINCT thread_id) AS threads,
                           count(CASE WHEN origin='unknown' THEN 1 END) AS unknown
                    FROM (
                        SELECT thread_id, origin, row_number() OVER (
                            PARTITION BY thread_id, item_id ORDER BY revision DESC
                        ) AS position_in_item FROM codex_user_revision
                    ) current_items WHERE position_in_item=1
                """)).mappings().one()
                return {**row, "chatgpt": chatgpt}
        except SQLAlchemyError:
            raise HTTPException(503, "Summary unavailable") from None

    # In-process handlers for the desktop pipe. HTTP endpoints still require
    # the installed extension's origin and the same proofs as before.
    api.state.read_summary = read_summary
    api.state.report_rows = report_rows
    api.state.check_events = check_events
    api.state.coach_command = coach_command
    return api


app = create_app(os.getenv("AHP_DATABASE_URL"))
if __name__ == "__main__":
    uvicorn.run(app, host=CFG["host"], port=CFG["port"])

