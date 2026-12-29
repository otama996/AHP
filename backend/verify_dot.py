"""Run via uv run --no-project --with mcp==1.30.0 --with fastapi verify_dot.py."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import uvicorn

import dot_demo
import dot_trial
from dot_mcp import create_server


async def check(path, url):
    def control(action, code="", value=""):
        cmd = SimpleNamespace(action="dot_"+action, nonce=uuid4().hex, task=code,
                              value=value, rev=0, title="", criterion="", plan="")
        return dot_demo.control(path, cmd, lambda: datetime.now(timezone.utc).isoformat())

    async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                catalog = await session.list_tools()
                assert [t.name for t in catalog.tools] == ["ahp_demo_summary"]
                print(init.serverInfo.name, init.protocolVersion, catalog.tools[0].name)
                for case in "ABCD":
                    code = control("start", value=case)["code"]
                    async def call():
                        return await session.call_tool("ahp_demo_summary", {"code":code})
                    output = await call()
                    assert not output.isError
                    result = json.loads(output.content[0].text)
                    assert result["synthetic"] and result["case"] == case
                    assert result["intervention"] == (case in "BC")
                    seen = control("status")
                    assert seen["state"] == "queried" and not seen["checked"]
                    receipt = result["receipt"]
                    assert seen["calls"] == [dict(source="mcp", at=result["queriedAt"], suffix=receipt[-6:])]
                    matched = control("match", code, receipt)
                    assert matched["source"] == "mcp" and matched["state"] == "matched"
                    control("clear", code)
                    assert (await call()).isError
                    print(case, result["reason"], "receipt matched, revoked")


async def check_trial(trial, url):
    async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tool, = (await session.list_tools()).tools
                assert tool.name == "ahp_demo_summary" and tool.inputSchema["required"] == ["order"]
                for order, case in trial.orders.items():
                    reply = await session.call_tool(tool.name, {"order": order})
                    assert not reply.isError
                    data = json.loads(reply.content[0].text)
                    assert data["synthetic"] and data["case"] == case
                    assert data["intervention"] == (case in "BC")
                    assert dot_trial.match(trial.log, order, data["receipt"], data["queriedAt"])
                    print("M38", case, "order, receipt and time matched")


async def exercise(app, check_client, fixture):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(30):
                while not server.started:
                    if task.done():
                        raise RuntimeError("Server did not start")
                    await asyncio.sleep(.02)
                await check_client(fixture, f"http://127.0.0.1:{port}/mcp")
        finally:
            server.should_exit = True
            await task


async def main():
    with TemporaryDirectory() as temp:
        path = Path(temp)/"test.db"
        await exercise(create_server(path), check, path)
        trial = dot_trial.Trial(Path(temp)/"trial")
        await exercise(trial.app(), check_trial, trial)


if __name__ == "__main__":
    asyncio.run(main())
