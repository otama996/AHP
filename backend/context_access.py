"""Version-pinned grants for local stdio. Management never returns stored secrets."""
from hashlib import sha256
import json
import re
import secrets
import time

import context_store as notes

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS context_grants_v1(
        scope TEXT NOT NULL, id TEXT NOT NULL, label TEXT NOT NULL,
        digest TEXT NOT NULL, expires INTEGER NOT NULL, propose INTEGER NOT NULL,
        refs TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(scope,id), UNIQUE(scope,digest))""",
    """CREATE TABLE IF NOT EXISTS context_audit_v1(
        seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, stamp INTEGER NOT NULL,
        client TEXT NOT NULL, action TEXT NOT NULL, result TEXT NOT NULL, count INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS context_recent_v1 ON context_audit_v1(scope,seq)",
)


def audit(db, scope, uid, action, result, count=0):
    db.execute("""INSERT INTO context_audit_v1(scope,stamp,client,action,result,count)
                  VALUES(?,?,?,?,?,?)""",(scope,int(time.time()),uid,action,result,count))
    db.execute("""DELETE FROM context_audit_v1 WHERE scope=? AND seq IN
                  (SELECT seq FROM context_audit_v1 WHERE scope=? ORDER BY seq DESC LIMIT -1 OFFSET 100)""",
               (scope,scope))


def overview(db, scope):
    if db is None or not notes.exists(db,"context_grants_v1"):
        return {"grants":[],"audit":[]}
    grants = []
    for row in db.execute("""SELECT id,label,expires,propose,refs,attempts FROM context_grants_v1
                             WHERE scope=? ORDER BY expires DESC""",(scope,)):
        grants.append(dict(id=row["id"],label=row["label"],expires=row["expires"],propose=bool(row["propose"]),
                           selected=json.loads(row["refs"]),attempts=row["attempts"]))
    events = db.execute("""SELECT stamp,client,action,result,count FROM context_audit_v1
                           WHERE scope=? ORDER BY seq DESC""",(scope,))
    return {"grants":grants,"audit":[dict(row) for row in events]}


def manage(db, scope, cmd):
    if cmd.action=="connections":
        return overview(db,scope)
    for statement in SCHEMA:
        db.execute(statement)
    if cmd.action=="revoke":
        deleted=db.execute("DELETE FROM context_grants_v1 WHERE scope=? AND id=?",(scope,cmd.id))
        if not deleted.rowcount:
            return {"error":"stale"}
        audit(db,scope,cmd.id,"revoke","ok")
        return overview(db,scope)
    if not notes.selected_notes(db,scope,cmd.selected):
        return {"error":"stale"}
    if db.execute("SELECT count(*) FROM context_grants_v1 WHERE scope=?",(scope,)).fetchone()[0]>=16:
        return {"error":"full"}
    token=secrets.token_hex(32)
    uid=secrets.token_hex(16)
    refs=json.dumps([ref.model_dump() for ref in cmd.selected])
    db.execute("""INSERT INTO context_grants_v1(scope,id,label,digest,expires,propose,refs)
                  VALUES(?,?,?,?,?,?,?)""",(scope,uid,cmd.label,sha256(token.encode()).hexdigest(),
                                            int(time.time())+cmd.hours*3600,cmd.propose,refs))
    audit(db,scope,uid,"grant","ok",len(cmd.selected))
    return dict(**overview(db,scope),token=token)


def call(store, token, action, arguments):
    """Validate access and perform the operation in one serialized transaction."""
    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{64}", token) or not store.path.is_file():
        return None
    scope=store.scope
    if not store.path.stat().st_size:
        return None
    with store.tx() as db:
        if not notes.exists(db,"context_grants_v1"):
            return None
        row=db.execute("SELECT * FROM context_grants_v1 WHERE scope=? AND digest=?",
                       (scope,sha256(token.encode()).hexdigest())).fetchone()
        if not row:
            # An unknown bearer must not create events in an erased scope.
            return None
        uid=row["id"]
        def deny():
            audit(db,scope,uid,action if action in ("read","propose","list") else "unknown","denied")
            return None
        if row["expires"]<=time.time() or not isinstance(arguments,dict):
            return deny()
        if action=="list":
            return {"propose":bool(row["propose"])}
        if action=="read" and set(arguments)=={"kind"} and arguments["kind"] in notes.KINDS:
            entries=[]
            for entry in json.loads(row["refs"]):
                item=notes.lookup(db,scope,notes.Ref.model_validate(entry))
                if not item or not item["approved"]:
                    continue
                note=notes.unpack(item)["note"]
                if note["kind"]==arguments["kind"]:
                    entries.append({k:note[k] for k in ("kind","project","text")})
            audit(db,scope,uid,"read","ok",len(entries))
            return {"entries":entries}
        if action!="propose" or not row["propose"] or row["attempts"]>=8:
            return deny()
        if set(arguments)-{"kind","project","text"} or arguments.get("kind") not in notes.PROPOSALS:
            return deny()
        try:
            note=notes.Note.model_validate(dict(**arguments,source="MCP · "+row["label"]))
        except (ValueError,TypeError):
            return deny()
        db.execute("UPDATE context_grants_v1 SET attempts=attempts+1 WHERE scope=? AND id=?",(scope,uid))
        created="id" in notes.insert(db,scope,note)
        audit(db,scope,uid,"propose","pending" if created else "ignored",int(created))
        # Do not expose duplicate detection or whether private storage is full.
        return {"received":True,"approved":False}
