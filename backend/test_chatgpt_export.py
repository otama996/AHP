import json
from zipfile import ZipFile

import pytest
from sqlalchemy import create_engine, select

from chatgpt_export import import_snapshot, inspect_snapshot
from history import Scope, metadata, revisions, checkpoints

scope = Scope("test", "personal")


def fixture(text):
    def node(role, hidden=False):
        return {"message": {"id": role, "author": {"role": role},
                            "metadata": {"is_visually_hidden_from_conversation": hidden},
                            "content": {"content_type": "multimodal_text",
                                        "parts": [text, {"asset_pointer": "excluded"}]}}}
    return json.dumps([{"id":"c", "mapping": {"root":{"message":None},
        "a":node("assistant"), "b":node("user"), "hidden":node("user",True)}}])


@pytest.fixture
def local(tmp_path):
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    yield engine, tmp_path / "test.zip"
    engine.dispose()


def archive(path, files):
    with ZipFile(path,"w") as z:
        z.writestr("index.html","excluded")
        for name, data in files.items():
            z.writestr(name,data)


def test_snapshot(local):
    db, path = local
    archive(path, {"conversations-001.json":fixture("原文"), "conversations-002.json":fixture("原文")})
    for expected in (1,0,0):
        assert ingest(db, path) == expected
    archive(path, {"conversations.json":fixture("修改")})
    assert ingest(db, path) == 1
    with db.connect() as conn:
        assert conn.execute(select(revisions.c.body).order_by(revisions.c.revision)).scalars().all() == ["原文","修改"]


@pytest.mark.parametrize("files",[
    {"conversations-1.json":fixture("first"),"conversations-2.json":"invalid"},
    {"conversations_0.json":"[]","conversations_2.json":"[]"},
    {"conversations.json":"[]","conversations-1.json":"[]"},
    {"unrelated.json":"[]"},
    {"conversations1.json":fixture("first"),"conversations2.json":fixture("conflict")},
])
def test_reject_and_rollback(local,files):
    db,path=local
    archive(path,files)
    with pytest.raises(ValueError):
        ingest(db, path)
    with db.connect() as conn:
        assert conn.scalar(select(revisions.c.body)) is None
        assert conn.scalar(select(checkpoints.c.cursor)) is None


def test_denied_before_open(local):
    db,path=local
    with pytest.raises(PermissionError):
        inspect_snapshot(path,scope,lambda _:False)


def ingest(db, path):
    snapshot = inspect_snapshot(path, scope, lambda current: current == scope)
    return import_snapshot(db, snapshot, scope, lambda candidate: candidate == snapshot)


@pytest.mark.parametrize("other", [Scope("test", "other"), Scope("other", "personal")])
def test_scope_before_reopen(local, other):
    db, path = local
    archive(path, {"conversations.json":fixture("one")})
    snap = inspect_snapshot(path, scope, lambda _: True)
    path.rename(path.with_suffix(".moved"))
    with pytest.raises(PermissionError):
        import_snapshot(db, snap, other, lambda _: True)
    with pytest.raises(PermissionError):
        import_snapshot(db, snap, scope, lambda _: False)


def test_changed_second_part_rolls_back(local):
    db, path = local
    files = {"conversations1.json":fixture("one"),"conversations2.json":"[]"}
    archive(path, files)
    snap = inspect_snapshot(path, scope, lambda _: True)
    files["conversations2.json"] = fixture("two")
    archive(path, files)
    with pytest.raises(PermissionError, match="snapshot changed"):
        import_snapshot(db, snap, scope, lambda candidate: candidate == snap)
    with db.connect() as conn:
        assert conn.scalar(select(revisions.c.body)) is None
        assert conn.scalar(select(checkpoints.c.cursor)) is None


def test_revoked_after_first_write(local):
    from sqlalchemy import event
    db, path = local
    archive(path, {"conversations.json":fixture("one")})
    snap = inspect_snapshot(path, scope, lambda _: True)
    revoked = False

    @event.listens_for(db, "after_cursor_execute")
    def revoke(conn, cursor, statement, *args):
        nonlocal revoked
        if statement.startswith("INSERT INTO chatgpt_message_revision"):
            revoked = True

    with pytest.raises(PermissionError):
        import_snapshot(db, snap, scope, lambda _: not revoked)
    assert revoked
    with db.connect() as conn:
        assert conn.scalar(select(revisions.c.body)) is None
        assert conn.scalar(select(checkpoints.c.cursor)) is None
