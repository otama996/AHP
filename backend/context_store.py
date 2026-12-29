"""Personal card, versioned notes and reviewed sharing. No background chat access."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import secrets
from typing import Annotated, Literal, get_args
import unicodedata

import identity_export

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Note(Strict):
    kind: Literal["project","decision","lesson","preference","profile","stack","goal","collaboration","memory","habit"]
    project: str = Field(default="", max_length=60)
    text: str = Field(min_length=1, max_length=500)
    source: str = Field(min_length=1, max_length=80)
    evidence: str = Field(default="", max_length=200)

    @field_validator("project", "text", "source", "evidence")
    @classmethod
    def plain(cls, value):
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value):
            raise ValueError("Single line required")
        return value

    @model_validator(mode="after")
    def check_scope(self):
        if (self.kind=="habit" and not self.project) or (self.kind=="memory" and self.project):
            raise ValueError("Invalid summary scope")
        return self

    def key(self):
        values = [self.kind, self.project, self.text]
        parts = [" ".join(unicodedata.normalize("NFKC", v).casefold().split()) for v in values]
        return sha256(json.dumps(parts).encode()).hexdigest()


KINDS = get_args(Note.model_fields["kind"].annotation)
PROPOSALS = ("project","decision","lesson","goal","memory","habit")


class Ref(Strict):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    rev: int = Field(ge=1, le=2**31-1)


class View(Strict):
    action: Literal["view"]


class CardField(Strict):
    kind: Literal["profile","stack","preference","collaboration"]
    text: str = Field(min_length=1,max_length=500)
    previous: Ref | None = None

    @field_validator("text")
    @classmethod
    def plain(cls, value):
        return Note.plain(value)


class Card(Strict):
    action: Literal["card"]
    changes: list[CardField] = Field(min_length=1,max_length=4)


class Prompt(Strict):
    action: Literal["summary_prompt"]
    english: bool


class Summary(Strict):
    action: Literal["summary"]
    reply: str


class Add(Strict):
    action: Literal["add"]
    note: Note


class Edit(Ref):
    action: Literal["edit"]
    note: Note


class Change(Ref):
    action: Literal["history","approve","unapprove","delete"]


class Clear(Strict):
    action: Literal["clear"]
    confirm: Literal["clear-context"]


class Selection(Strict):
    selected: list[Ref] = Field(min_length=1,max_length=24)

    @field_validator("selected")
    @classmethod
    def unique(cls, refs):
        if len({ref.id for ref in refs}) != len(refs):
            raise ValueError("Duplicate selection")
        return refs


class Preview(Selection):
    action: Literal["preview"]
    format: identity_export.Format


class Release(Selection):
    action: Literal["export"]
    format: identity_export.Format
    reviewed: str = Field(pattern=r"^[a-f0-9]{64}$")


class GitHubTask(Strict):
    repo: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}$")
    english: bool

    @field_validator("repo")
    @classmethod
    def plain_name(cls,value):
        if value.lower().endswith(".git"):
            raise ValueError("Use a repository name")
        return value


class GitHubPush(GitHubTask,Selection):
    action: Literal["github_push"]
    reviewed: str = Field(pattern=r"^[a-f0-9]{64}$")


class GitHubRead(GitHubTask):
    action: Literal["github_pull","github_history","github_create"]
    commit: str = Field(default="", pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})?$")


class GitHubStatus(Strict):
    action: Literal["github_status"]


class GitHubCancel(Strict):
    action: Literal["github_cancel"]
    key: str = Field(pattern=r"^[a-f0-9]{32}$")


class Connections(Strict):
    action: Literal["connections"]


class Grant(Selection):
    action: Literal["grant"]
    label: str = Field(min_length=1,max_length=40)
    hours: int = Field(ge=1,le=168)
    propose: bool = False

    @field_validator("label")
    @classmethod
    def plain(cls, value):
        return Note.plain(value)


class Revoke(Strict):
    action: Literal["revoke"]
    id: str = Field(pattern=r"^[0-9a-f]{32}$")


Command = (View | Card | Prompt | Summary | Add | Edit | Change | Clear | Preview | Release | Grant | Revoke
           | Connections | GitHubPush | GitHubRead | GitHubStatus | GitHubCancel)
parse = TypeAdapter(Annotated[Command, Field(discriminator="action")]).validate_json

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS context_items_v1(
        scope TEXT NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL,
        approved INTEGER NOT NULL CHECK(approved IN (0,1)), stamp TEXT NOT NULL,
        dedup TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(scope,id), UNIQUE(scope,dedup))""",
    """CREATE TABLE IF NOT EXISTS context_history_v1(
        scope TEXT NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL,
        approved INTEGER NOT NULL, stamp TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(scope,id,rev),
        FOREIGN KEY(scope,id) REFERENCES context_items_v1(scope,id) ON DELETE CASCADE)""",
)


def exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def erase(db, scope):
    for table in ("github_jobs_v1","github_sync_v1","context_audit_v1", "context_grants_v1", "context_history_v1", "context_items_v1"):
        if exists(db, table):
            db.execute(f"DELETE FROM {table} WHERE scope=?", (scope,))


def unpack(row):
    return dict(id=row["id"], rev=row["rev"], approved=bool(row["approved"]),
                stamp=row["stamp"], note=json.loads(row["payload"]))


def view(db, scope):
    if db is None or not exists(db, "context_items_v1"):
        return {"items":[]}
    rows = db.execute("SELECT * FROM context_items_v1 WHERE scope=? ORDER BY stamp DESC,id", (scope,))
    return {"items":[unpack(row) for row in rows]}


def lookup(db, scope, ref):
    if db is not None and exists(db, "context_items_v1"):
        return db.execute("SELECT * FROM context_items_v1 WHERE scope=? AND id=? AND rev=?",
                          (scope,ref.id,ref.rev)).fetchone()


def insert(db, scope, note):
    if db.execute("SELECT 1 FROM context_items_v1 WHERE scope=? AND dedup=?", (scope,note.key())).fetchone():
        return {"error":"duplicate"}
    if db.execute("SELECT count(*) FROM context_items_v1 WHERE scope=?", (scope,)).fetchone()[0] >= 128:
        return {"error":"full"}
    uid = secrets.token_hex(16)
    db.execute("INSERT INTO context_items_v1 VALUES(?,?,1,0,?,?,?)",
               (scope, uid, datetime.now(timezone.utc).isoformat(), note.key(), note.model_dump_json()))
    return {"id":uid}


def selected_notes(db, scope, selected):
    notes = []
    for ref in selected:
        row = lookup(db,scope,ref)
        if not row or not row["approved"]:
            return None
        notes.append(unpack(row)["note"])
    return notes


def save_card(db, scope, changes):
    # Check the entire patch before writing. Old versions and additional notes stay intact.
    items = view(db,scope)["items"]
    keys = {row["dedup"]:row["id"] for row in db.execute(
        "SELECT id,dedup FROM context_items_v1 WHERE scope=?",(scope,))}
    planned = {}
    for field in changes:
        current = next((i for i in items if i["note"]["kind"]==field.kind
                        and not i["note"]["project"] and not i["note"]["source"].startswith("MCP · ")
                        and (i["approved"] or not i["note"]["source"].startswith("GitHub · "))),None)
        expected = Ref(id=current["id"],rev=current["rev"]) if current else None
        if field.kind in planned or field.previous != expected:
            return {"error":"stale"}
        note = Note(kind=field.kind,text=field.text,source="AHP")
        other = keys.get(note.key())
        if other and (not expected or other!=expected.id):
            return {"error":"duplicate"}
        planned[field.kind] = Edit(action="edit",note=note,**expected.model_dump()) if expected else Add(action="add",note=note)
    if len(items)+sum(isinstance(c,Add) for c in planned.values())>128:
        return {"error":"full"}
    for change in planned.values():
        result = apply(db,scope,change)
        if "error" in result:
            raise ValueError("Card update failed")
    return result


def apply(db, scope, cmd):
    if isinstance(cmd,Card):
        return save_card(db,scope,cmd.changes)
    if isinstance(cmd,Summary):
        from card_summary import save
        return save(db,scope,cmd.reply)
    if isinstance(cmd,(Grant, Revoke, Connections)):
        from context_access import manage
        return manage(db,scope,cmd)
    if isinstance(cmd,(Preview, Release)):
        notes = selected_notes(db, scope, cmd.selected)
        if not notes:
            return {"error":"stale"}
        artifact = identity_export.render(notes,cmd.format)
        if isinstance(cmd, Release) and cmd.reviewed != artifact["digest"]:
            return {"error":"stale"}
        return artifact
    if isinstance(cmd, View):
        return view(db, scope)
    if isinstance(cmd, Clear):
        erase(db, scope)
        return {"items":[]}
    if isinstance(cmd, Add):
        result = insert(db, scope, cmd.note)
        return result if "error" in result else view(db, scope)
    row = lookup(db, scope, cmd)
    if not row:
        return {"error":"stale"}
    key = (scope, cmd.id)
    if cmd.action == "history":
        old = db.execute("""SELECT * FROM context_history_v1 WHERE scope=? AND id=?
                            ORDER BY rev DESC LIMIT 49""",key)
        return {"versions":[unpack(row), *map(unpack,old)]}
    if cmd.action == "delete":
        db.execute("DELETE FROM context_items_v1 WHERE scope=? AND id=?",key)
        return view(db,scope)
    note = cmd.note if isinstance(cmd, Edit) else Note.model_validate_json(row["payload"])
    if isinstance(cmd, Edit) and db.execute(
        "SELECT 1 FROM context_items_v1 WHERE scope=? AND dedup=? AND id<>?",
        (scope,note.key(),cmd.id)).fetchone():
        return {"error":"duplicate"}
    if not isinstance(cmd, Edit) and (cmd.action == "approve") == bool(row["approved"]):
        return {"error":"stale"}
    db.execute("""INSERT INTO context_history_v1
                  SELECT scope,id,rev,approved,stamp,payload FROM context_items_v1 WHERE scope=? AND id=?""",key)
    db.execute("""UPDATE context_items_v1 SET rev=rev+1,approved=?,stamp=?,dedup=?,payload=?
                  WHERE scope=? AND id=?""",
               (cmd.action=="approve",datetime.now(timezone.utc).isoformat(),note.key(),note.model_dump_json(),*key))
    return view(db,scope)


def execute(store, raw):
    if len(raw if isinstance(raw,(bytes,bytearray)) else raw.encode()) > 4096:
        raise ValueError("Too large")
    cmd = parse(raw)
    if isinstance(cmd,(GitHubTask,GitHubStatus,GitHubCancel)):
        from github_agent import manage
        return manage(store,cmd)
    if isinstance(cmd,Prompt):
        from card_summary import prepare
        return {"prompt":prepare(cmd.english).prompt}
    readonly = cmd.action in ("view","history","preview","export","connections")
    if (readonly or cmd.action=="clear") and (not store.path.is_file() or not store.path.stat().st_size):
        if isinstance(cmd, Connections):
            return apply(None,store.scope,cmd)
        return {"error":"stale"} if cmd.action not in ("view","clear") else {"items":[]}
    with store.tx(readonly=readonly) as db:
        if not readonly:
            for statement in SCHEMA:
                db.execute(statement)
        return apply(db, store.scope, cmd)
