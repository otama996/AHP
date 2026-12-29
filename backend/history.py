"""Local history repository. No HTTP endpoints or browser access."""
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from hashlib import sha256

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, func, select
from sqlalchemy.engine import Engine

metadata = MetaData()


def scope_columns():
    return [Column(name, String, primary_key=True) for name in ("account", "workspace")]


revisions = Table(
    "chatgpt_message_revision", metadata, *scope_columns(),
    Column("conversation", String, primary_key=True),
    Column("message", String, primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("digest", String(64), nullable=False),
    Column("body", Text, nullable=False),
    Column("recorded_at", DateTime, nullable=False, server_default=func.now()),
)
checkpoints = Table(
    "chatgpt_checkpoint", metadata, *scope_columns(),
    Column("cursor", String, nullable=False),
)


@dataclass(frozen=True)
class Scope:
    account: str
    workspace: str


@dataclass(frozen=True)
class Message:
    conversation: str
    message: str
    role: str
    body: str


@dataclass(frozen=True)
class Page:
    scope: Scope
    cursor: str
    messages: tuple[Message, ...]


def require_ids(*values):
    if not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError("Missing source identity")


def scan(engine: Engine, scope: Scope, allowed: Callable[[Scope], bool],
         pages: Callable[[str | None], Iterable[Page]]) -> int:
    """Consume ordered pages with unique, resumable source cursors atomically."""
    def check():
        if allowed(scope) is not True:
            raise PermissionError("History access unavailable")

    require_ids(scope.account, scope.workspace)
    check()
    changes = 0
    with engine.begin() as conn:
        where = (checkpoints.c.account == scope.account) & (
            checkpoints.c.workspace == scope.workspace)
        start = conn.scalar(select(checkpoints.c.cursor).where(where))
        cursor = start
        visited = {start}
        seen = {}
        check()
        iterator = iter(pages(start))
        end = object()
        while True:
            check()
            page = next(iterator, end)
            check()
            if page is end:
                break
            if not isinstance(page, Page):
                raise ValueError('Invalid source page')
            if page.scope != scope:
                raise PermissionError("Account or workspace changed")
            require_ids(page.cursor)
            if page.cursor in visited:
                raise ValueError("Cursor loop")
            cursor = page.cursor
            visited.add(cursor)
            for item in page.messages:
                if item.role != "user":
                    continue
                require_ids(item.conversation, item.message)
                if not isinstance(item.body, str) or not item.body.strip():
                    raise ValueError("Incomplete user message")
                digest = sha256(item.body.encode()).hexdigest()
                identity = (item.conversation, item.message)
                if identity in seen:
                    if seen[identity] != digest:
                        raise ValueError("Conflicting snapshots")
                    continue
                seen[identity] = digest
                key = dict(**asdict(scope), conversation=item.conversation, message=item.message)
                latest = conn.execute(
                    select(revisions.c.revision, revisions.c.digest).filter_by(**key)
                    .order_by(revisions.c.revision.desc()).limit(1)
                ).first()
                if latest and latest.digest == digest:
                    continue
                conn.execute(revisions.insert().values(
                    **key, revision=latest.revision + 1 if latest else 1,
                    digest=digest, body=item.body))
                changes += 1
        if cursor != start:
            if start is None:
                conn.execute(checkpoints.insert().values(**asdict(scope), cursor=cursor))
            else:
                result = conn.execute(checkpoints.update().where(
                    where, checkpoints.c.cursor == start).values(cursor=cursor))
                if result.rowcount != 1:
                    raise RuntimeError("Concurrent scan")
        check()
    return changes

