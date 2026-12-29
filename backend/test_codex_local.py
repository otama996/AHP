import json
import sqlite3
from contextlib import closing

import pytest

from codex_local import import_once


def sql(path, statement, args=()):
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(statement, args).fetchall()


@pytest.fixture
def setup(tmp_path):
    target = tmp_path / "ahp.db"
    sql(target, "create table schema_version as select 1 as version")
    roots = [tmp_path / "a", tmp_path / "b"]
    for root in roots:
        root.mkdir()
        sql(root / "state_5.sqlite", "create table threads as select 't' id,'vscode' source "
            "union all select 'other','exec'")
        sql(root / "thread_history_1.sqlite",
            "create table thread_items(thread_id,item_id,created_at_ms,item_type,item_json)")
    return roots, target


def add(root, text, item="i", thread="t", role="userMessage"):
    payload = {"content": [{"type": "text", "text": text}, {"type": "image", "text": "omit"}]}
    sql(root / "thread_history_1.sqlite", "insert into thread_items values(?,?,1,?,?)",
        (thread, item, role, json.dumps(payload)))


def test_consent_before_read(tmp_path):
    with pytest.raises(PermissionError):
        import_once([], tmp_path / "missing")


def test_filters_replay_and_revision(setup):
    roots, target = setup
    for root in roots:
        add(root, "hello")
    add(roots[0], "omit", role="agentMessage")
    add(roots[0], "omit", thread="other")
    add(roots[0], "<codex_internal_context>omit", item="x")
    add(roots[0], '<send_user_message_question_reply>[{"answer":"yes","question":"omit"}]'
        '</send_user_message_question_reply>', thread="uncatalogued")
    stats = import_once(roots, target, authorized=True)
    assert stats["inserted"] == 2 and stats["overlap"] == 1
    assert stats["missing_catalog"] == 1 and stats["answers"] == 1
    assert import_once(roots, target, authorized=True)["inserted"] == 0
    assert sql(target, "select body,source_mask from codex_user_revision order by body") == [
        ("hello", 3), ("yes", 1)]
    for root in roots:
        sql(root / "thread_history_1.sqlite", "update thread_items set item_json="
            "replace(item_json,'hello','edited')")
    assert import_once(roots, target, authorized=True)["inserted"] == 1
    assert sql(target, "select count(*) from codex_user_revision") == [(3,)]


def test_conflicting_copies_and_invalid_target(setup):
    roots, target = setup
    add(roots[0], "a")
    add(roots[1], "b")
    with pytest.raises(ValueError, match="disagree"):
        import_once(roots, target, authorized=True)
    assert not sql(target, "select name from sqlite_master where name like 'codex%'")
    with pytest.raises(ValueError, match="target"):
        import_once(roots, roots[0] / "state_5.sqlite", authorized=True)
