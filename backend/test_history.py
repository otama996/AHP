from dataclasses import replace

import pytest
from sqlalchemy import create_engine, select

from history import Message, Page, Scope, checkpoints, metadata, revisions, scan

scope = Scope("account", "workspace")
message = Message("chat", "id", "user", " 示例\n内容 ")
page = Page(scope, "1", (message, replace(message, role="assistant", body="excluded")))


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'history.db').as_posix()}")
    metadata.create_all(engine)
    yield engine
    engine.dispose()


def run(db, *batch):
    return scan(db, scope, lambda s: s == scope, lambda _: batch)


def test_versions_restart_and_overlap(db):
    assert run(db, page, replace(page, cursor="2")) == 1
    db.dispose()
    def resume(cursor):
        assert cursor == "2"
        yield replace(page, cursor="3")
    assert scan(db, scope, lambda _: True, resume) == 0
    assert run(db, Page(scope, "4", (replace(message, body="edited"),))) == 1
    assert run(db, replace(page, cursor="5")) == 1
    with db.connect() as conn:
        assert conn.execute(select(revisions.c.revision, revisions.c.body)
                            .order_by(revisions.c.revision)).all() == [
            (1, message.body), (2, "edited"), (3, message.body)]


@pytest.mark.parametrize("other", [Scope("other", "workspace"), Scope("account", "other")])
def test_scope(db, other):
    with pytest.raises(PermissionError):
        run(db, page, replace(page, scope=other, cursor="2"))
    assert run(db, page) == 1
    assert scan(db, other, lambda s: s == other, lambda _: [replace(page, scope=other)]) == 1


def test_revoked_during_fetch(db):
    granted = True
    def fetch(_):
        nonlocal granted
        yield page
        granted = False
    with pytest.raises(PermissionError):
        scan(db, scope, lambda _: granted, fetch)
    with pytest.raises(PermissionError):
        scan(db, scope, lambda _: False, lambda _: pytest.fail("access before consent"))
    with db.connect() as conn:
        assert conn.scalar(select(checkpoints.c.cursor)) is None
        assert conn.scalar(select(revisions.c.body)) is None


@pytest.mark.parametrize("invalid", [
    page, Page(scope, "2", (replace(message, message=""),)),
    Page(scope, "2", (replace(message, body="conflict"),)),
])
def test_invalid_page_rolls_back(db, invalid):
    with pytest.raises(ValueError):
        run(db, page, invalid)
    assert run(db, page) == 1
