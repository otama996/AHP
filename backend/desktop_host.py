"""Private stdin/stdout transport for the bundled dashboard. No HTTP listener."""
import asyncio
import json
import sys
from pathlib import Path

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

import ai_scores
import coach
import leaderboard
import context_store
import main
import model_stats
import desktop_review
from sample_review import strict_json
import card_summary
from storage_paths import writable_root


SETTINGS = frozenset({
    "view", "weekly", "monthly", "enable", "disable", "erase",
    "first_stop", "companion_disable", "context_mode", "bridge",
    "global_live", "global_paused", "global_exclude", "global_include",
    "global_remove", "global_restore", "global_drop_copy", "global_purge",
    "global_once", "global_sync",
})


def dispatch(state, action, body=None):
    if body is None:
        if action == "data-folder":
            return str(writable_root(main.ROOT) / "data")
        if action == "summary":
            return state.read_summary(True)
        if action == "check":
            return "".join(state.check_events())
        if action in ("reports", "codex-reports", "unified-reports"):
            return state.report_rows(action == "codex-reports", action == "unified-reports")
        raise ValueError
    if not isinstance(body, str) or len(body.encode()) > 4096:
        raise ValueError
    if action == "coach":
        cmd = coach.Command.model_validate_json(body)
        if cmd.action not in SETTINGS:
            raise ValueError
        if cmd.action in ("global_live", "context_mode", "bridge") and cmd.value != "off":
            raise ValueError
        if cmd.action in ("disable","erase","global_paused","global_purge","global_exclude","global_remove"):
            if inbox := getattr(state,"review_inbox",None):
                inbox.cancel()
        if cmd.action=="erase" and (inbox := getattr(state,"card_inbox",None)):
            inbox.cancel()
        return state.coach_command(cmd)
    store = state.coach or coach.local_store(main.ROOT)
    if action=="card-summary":
        if not hasattr(state,"card_inbox"):
            state.card_inbox = card_summary.Inbox()
        inbox = state.card_inbox
        data = strict_json(body)
        if data=={"action":"cancel"}:
            inbox.cancel()
        elif data!={"action":"status"}:
            if (not isinstance(data,dict) or set(data)!={"action","english"}
                    or data["action"]!="begin" or type(data["english"]) is not bool):
                raise ValueError
            return inbox.start(store,card_summary.prepare(data["english"]))
        with inbox.lock:
            return dict(status=inbox.status,prompt=inbox.active.prompt if inbox.active else "")
    if action=="desktop-review":
        data = strict_json(body)
        if not hasattr(state,"review_inbox"):
            state.review_inbox = desktop_review.Inbox()
        inbox = state.review_inbox
        if data=={"action":"cancel"}:
            inbox.cancel()
        elif data!={"action":"status"}:
            if (not isinstance(data,dict) or set(data)!={"action","files","english"}
                    or data["action"]!="begin" or type(data["english"]) is not bool
                    or not isinstance(data["files"],list)
                    or any(not isinstance(path,str) or not Path(path).is_absolute() for path in data["files"])):
                raise ValueError
            return inbox.begin(store,main.ROOT,tuple(map(Path,data["files"])),data["english"])
        with inbox.lock:
            return dict(status=inbox.status,**({"more":True} if inbox.more else {}))
    if action == "context":
        if (inbox := getattr(state,"card_inbox",None)) and isinstance(context_store.parse(body),context_store.Clear):
            inbox.cancel()
        return context_store.execute(store, body)
    if action == "leaderboard":
        return leaderboard.execute(store, leaderboard.parse(body))
    if action in ("score", "models"):
        request = ai_scores.Request.model_validate_json(body)
        return model_stats.view(store) if action == "models" else ai_scores.execute(store, request, include_readiness=True)
    raise ValueError


def reply(state, line):
    # Never send traceback text, paths, original requests or database errors to the view.
    try:
        result = dispatch(state, **strict_json(line))
        return json.dumps({"status": 200, "data": jsonable_encoder(result)}, ensure_ascii=False,
                          allow_nan=False, separators=(",", ":"))
    except HTTPException as exc:
        return json.dumps({"status": exc.status_code, "data": {"detail": exc.detail}})
    except (ValueError, TypeError):
        return '{"status":422}'
    except Exception:
        return '{"status":503}'


async def serve():
    app = main.create_app()
    async with app.router.lifespan_context(app):
        while line := sys.stdin.buffer.readline(32769):
            if not line.endswith(b"\n") or len(line) > 32768:
                break
            print(reply(app.state, line), flush=True)
        if inbox := getattr(app.state,"review_inbox",None):
            inbox.cancel()
        if inbox := getattr(app.state,"card_inbox",None):
            inbox.cancel()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    asyncio.run(serve())
