"""Standalone D73 MCP endpoint. Never mount the private AHP API here."""
import argparse
import json
import sqlite3
import sys

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

import dot_demo

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
TOOL = {
    "name": "ahp_demo_summary",
    "description": ("Read only a fictional AHP work summary with the current demo code. "
                    "Return the receipt verbatim. Only if intervention is true, offer one "
                    "concrete next action and a measurable target. Never infer personal traits."),
    "inputSchema": {"type": "object", "properties": {
        "code": {"type": "string", "pattern": "^[0-9a-f]{32}$"}},
        "required": ["code"], "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False,
                    "idempotentHint": False, "openWorldHint": False}
}
LIMIT = 8192


def error(code, rid=None):
    return dict(jsonrpc="2.0", id=rid, error=dict(code=code, message="Invalid demo request"))


def rpc(message, path):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error(-32600)
    rid, method = message.get("id"), message.get("method")
    if not isinstance(method, str):
        return error(-32600)
    if "id" not in message:
        return None
    if type(rid) not in (str, int):
        return error(-32600)
    params = message.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, rid)
    if method == "initialize":
        version = params.get("protocolVersion")
        result = dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                      capabilities={"tools": {"listChanged": False}},
                      serverInfo={"name": "ahp-demo", "version": "1.0"})
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        args = params.get("arguments")
        if params.get("name") != TOOL["name"] or not isinstance(args, dict) or set(args) != {"code"}:
            return error(-32602, rid)
        try:
            data = dot_demo.read_summary(path, args["code"])
        except (ValueError, sqlite3.Error, OSError):
            result = dict(isError=True, content=[dict(type="text", text="Demo unavailable.")])
        else:
            result = dict(isError=False, content=[dict(type="text", text=json.dumps(data))])
    else:
        return error(-32601, rid)
    return dict(jsonrpc="2.0", id=rid, result=result)


def parse(raw, path):
    try:
        message = json.loads(raw)
    except (ValueError, RecursionError):
        return error(-32700)
    return rpc(message, path)


def create_server(path=dot_demo.DEFAULT_DB):
    return transport(lambda raw: parse(raw, path), ["127.0.0.1"])


def transport(handler, hosts):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.post("/mcp")
    async def post(request: Request):
        if "origin" in request.headers:
            return Response(status_code=403)
        if request.headers.get("mcp-protocol-version", VERSIONS[0]) not in VERSIONS:
            return Response(status_code=400)
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return Response(status_code=415)
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > LIMIT:
                return Response(status_code=413)
            raw.extend(part)
        response = await run_in_threadpool(handler, raw)
        if response is None:
            return Response(status_code=202)
        return JSONResponse(response, headers={"Cache-Control": "no-store"})
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true", help="Loopback HTTP instead of stdio")
    if parser.parse_args().http:
        uvicorn.run(create_server(), host="127.0.0.1", port=18762, access_log=False)
    else:
        for line in sys.stdin.buffer:
            reply = parse(line, dot_demo.DEFAULT_DB) if len(line) <= LIMIT else error(-32600)
            if reply is not None:
                print(json.dumps(reply), flush=True)
