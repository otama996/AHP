"""Local controls for the Dot trial. No cloud, private ledger, or live host."""
import json

import pytest

import contextual
import global_bridge
from test_coach import ledger
from test_companion import enabled
from test_contextual import REDO, history, panel
from test_fieldwork import clock, user
from test_global_access import grant


def request(store, method, **params):
    message = dict(jsonrpc="2.0", id=1, method=method, params=params)
    return global_bridge.handle(message, store)["result"]


@pytest.mark.parametrize("count", [4, 5])
def test_simulated_external_client(enabled, clock, tmp_path, count):
    project = tmp_path / "synthetic-paper-boat"
    history(enabled, clock, REDO, count=count, path=project)
    public = request(enabled, "tools/list")["tools"]
    assert {t["name"] for t in public} == {"work_ready", "work_start", "work_step"}
    assert all("session" in t["inputSchema"]["required"] for t in public)
    for name in ("work_ready", "coach_status", "work_guide", "read_summary"):
        assert request(enabled, "tools/call", name=name, arguments={})["isError"]
    assert not panel(enabled)["history"]

    # Positive control: a simulated, approved host session in the temporary ledger.
    session = grant(enabled, project)

    def call(name, **kwargs):
        result = request(enabled, "tools/call", name=name, arguments=dict(session=session, **kwargs))
        assert not result["isError"]
        text = result["content"][0]["text"]
        assert all(s not in text for s in (session, project.name, "private name", '"refs"'))
        return json.loads(text)

    ticket = call("work_ready")["ticket"]
    draft = call("work_start", ticket=ticket, kind="fix")
    expected = contextual.advice("request", "fix") if count == 5 else None
    assert draft.get("suggestion") == expected
    done = call("work_step", handle=draft["handle"], rev=draft["rev"], event="deliver")
    assert "suggestion" not in done
    records = panel(enabled)["history"]
    assert len(records) == int(count == 5)
    if records:
        assert len(records[0]["refs"]) == count
    print(json.dumps(dict(samples=count, suggestion=expected, offers=len(records)), ensure_ascii=False))
