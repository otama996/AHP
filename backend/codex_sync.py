"""Consent-gated mirror. Source credentials and transcripts never enter the app UI."""
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime,timezone,timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Event,Thread

import codex_local
import global_access as hub

TABLES=(
"""CREATE TABLE IF NOT EXISTS hub_threads(
 scope TEXT,thread TEXT,project TEXT,version TEXT,archived INTEGER,assistant INTEGER,
 skipped INTEGER,PRIMARY KEY(scope,thread))""",
"""CREATE TABLE IF NOT EXISTS hub_messages(
 scope TEXT,thread TEXT,item TEXT,revision INTEGER,created INTEGER,body TEXT,digest TEXT,
 PRIMARY KEY(scope,thread,item),FOREIGN KEY(scope,thread) REFERENCES hub_threads(scope,thread) ON DELETE CASCADE)""",
"""CREATE TABLE IF NOT EXISTS hub_activity_days(
 scope TEXT,thread TEXT,day TEXT,messages INTEGER NOT NULL,
 PRIMARY KEY(scope,thread,day),FOREIGN KEY(scope,thread) REFERENCES hub_threads(scope,thread) ON DELETE CASCADE)""",
"""CREATE TABLE IF NOT EXISTS hub_runs(
 scope TEXT PRIMARY KEY,run TEXT,started TEXT,finished TEXT,status TEXT,summary TEXT,owner TEXT)""")
INTERACTIVE=("cli","vscode","appServer")
SECRET=re.compile(r"(?i)(?:\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[a-z0-9_-]{8,}|"
                  r"(?:api[_ -]?key|token|passwd|passphrase|password|secret|authorization|cookie|session[_ -]?id|私钥|密码|验证码|助记词|密钥)"
                  r"""["' \t]*(?:[:=：]|是|为|\s)\s*\S+|bearer\s+\S+|-----BEGIN|://\S+:\S+@|"""
                  r"\b[A-Za-z0-9_-]{32,}\b|\b\d{13,19}[xX]?\b|<environment_context|<codex_internal|<system|"
                  r"身份证|银行卡|病历|家庭住址|家庭地址|医保卡|护照号|信用卡号|私钥|密码|验证码|助记词|密钥|\x60{3})")
PRIVATE=re.compile(r"(?i)(?:[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:\+?86[- ]?)?1[3-9]\d{9}|"
                   r"(?:[a-z]:[\\/]|/(?:home|users|private|mnt)/)[^\s，。；]+|https?://\S+|"
                   r"(?<!\d)(?:\d[ -]?){10,18}(?!\d))")


def filtered(parts):
    if not isinstance(parts,list) or any(not isinstance(p,dict) for p in parts):
        raise ValueError("Invalid content")
    if any(p.get("type")!="text" for p in parts):
        return None
    parsed=codex_local.extract([p.get("text") for p in parts])
    if not parsed or parsed[0]!="text":
        return None
    body=parsed[1].strip()
    if len(body)>6000 or SECRET.search(body) or "\x00" in body:
        return None
    return PRIVATE.sub("[已隐藏]",body)


def pages(ask,method,params):
    cursor=None
    seen=set()
    while True:
        result=ask(method,dict(params,cursor=cursor,limit=80))
        if not isinstance(result.get("data"),list):
            raise ValueError("Unexpected page")
        yield from result["data"]
        cursor=result.get("nextCursor")
        if cursor is None:
            break
        if not isinstance(cursor,str) or not cursor or cursor in seen:
            raise ValueError("Broken cursor")
        seen.add(cursor)


class AppServer:
    """History only. Never start or resume threads here."""
    def __init__(self,ask):
        self.ask=ask

    def threads(self):
        for archived in (False,True):
            for t in pages(self.ask,"thread/list",dict(archived=archived,currentAccountOnly=True,
                         sourceKinds=list(INTERACTIVE),modelProviders=[])):
                if not t.get("ephemeral") and t.get("source") in INTERACTIVE and not t.get("parentThreadId"):
                    yield t["id"],t["cwd"],int(t["updatedAt"])*1000,archived,"rpc",None

    def items(self,tid):
        for record in pages(self.ask,"thread/items/list",dict(threadId=tid,sortDirection="asc")):
            item=record["item"]
            if item["type"] in ("userMessage","agentMessage"):
                yield item["id"],item["type"],item.get("startedAtMs") or record.get("startedAtMs") or 0,item.get("content")


class LocalIndex:
    """Read-only view of the local indexes without running any user configuration."""
    def __init__(self,home):
        self.home=home

    def __enter__(self):
        db=self.db=sqlite3.connect((self.home/"state_5.sqlite").as_uri()+"?mode=ro",uri=True,timeout=4)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            db.execute("ATTACH DATABASE ? AS hist",((self.home/"thread_history_1.sqlite").as_uri()+"?mode=ro",))
            db.execute("BEGIN")
            db.execute("SELECT 1 FROM hist.thread_items LIMIT 1")
            return self
        except Exception:
            db.close()
            raise

    def __exit__(self,*_):
        self.db.close()

    def threads(self):
        query="""SELECT id,cwd,coalesce(updated_at_ms,updated_at*1000),archived,
                   creator_account_id,creator_user_id FROM threads
                   WHERE source IN ('cli','vscode','appServer') AND attached_thread_parent_id IS NULL"""
        for tid,path,stamp,archived,account,owner in self.db.execute(query):
            if not account or not owner:
                continue
            yield tid,path,stamp,archived,"index",hub.key(str(account),str(owner))

    def items(self,tid):
        rows=self.db.execute("""SELECT item_id,item_type,created_at_ms,
            CASE WHEN item_type='userMessage' THEN item_json END
            FROM hist.thread_items WHERE thread_id=? AND item_type IN ('userMessage','agentMessage')""",(tid,))
        for iid,role,stamp,data in rows:
            yield iid,role,stamp,json.loads(data)["content"] if data else None


def stamp():
    return datetime.now(timezone.utc).isoformat()


def status(db,scope):
    if not hub.exists(db,"hub_runs"):
        return None
    row=db.execute("SELECT * FROM hub_runs WHERE scope=?",(scope,)).fetchone()
    if not row:
        return None
    threads,archived,assistant,skipped=db.execute("""SELECT count(*),coalesce(sum(archived),0),
        coalesce(sum(assistant),0),coalesce(sum(skipped),0) FROM hub_threads WHERE scope=?""",(scope,)).fetchone()
    sizes={project:count for project,count in db.execute("""SELECT t.project,count(*) FROM hub_messages m
        JOIN hub_threads t USING(scope,thread) WHERE m.scope=? GROUP BY t.project""",(scope,))}
    return dict(status=row["status"],at=row["finished"] or row["started"],last=json.loads(row["summary"]),
                messages=sum(sizes.values()),threads=threads,archived=archived,assistant=assistant,
                filtered=skipped,sizes=sizes)


def healthy(store,db,tag,run,direct):
    cfg=hub.policy(db,store.scope)
    if cfg["tag"]!=tag or cfg["paused"] or (not direct and
            (not cfg["sync"] or not store.settings(db)["enabled"])):
        raise PermissionError
    if not db.execute("SELECT 1 FROM hub_runs WHERE scope=? AND run=? AND status='running'",
                      (store.scope,run)).fetchone():
        raise PermissionError


def thread_version(modified,pid,archive,adapter):
    return hub.key("filter-v2-days",str(modified),pid,str(int(archive)),adapter)


def collect(store,providers,guard,versions,excluded,full,owner,progress=None):
    unique={}
    blocked=set()
    stats=dict(new=0,edited=0,removed=0,unchanged=0,scanned=0,excluded=0,overlap=0)
    for source in providers:
        guard()
        for tid,path,modified,archive,adapter,who in source.threads():
            guard()
            if who and owner and owner!=who:
                raise PermissionError("Multiple owners")
            owner=who or owner
            if not isinstance(tid,str) or not tid or not isinstance(modified,int):
                raise ValueError("Invalid thread key")
            if not isinstance(path,str) or not path:
                raise ValueError("Missing project")
            path=path.removeprefix("\\\\?\\")
            if path.startswith(("\\\\","//")):
                stats["excluded"]+=1
                continue
            pid,label=hub.project(path,store.scope)
            key=hub.key(store.scope,tid)
            if pid in excluded:
                blocked.add(key)
            if key in unique:
                stats["overlap"]+=1
                if unique[key][0]>=modified:
                    continue
            unique[key]=(modified,pid,label,tid,archive,adapter,source)
    changes=[]
    for index,(key,(modified,pid,label,tid,archive,adapter,source)) in enumerate(unique.items()):
        if progress:
            progress("scanning",index,len(unique))
        # Do not reassign a retained, excluded conversation if its source reports a new cwd.
        if key in blocked or (key in versions and versions[key] is None):
            stats["excluded"]+=1
            continue
        guard()
        version=thread_version(modified,pid,archive,adapter)
        if not full and versions.get(key)==version:
            stats["unchanged"]+=1
            continue
        accepted={}
        input_times={}
        agent=set()
        skipped=set()
        for i,(iid,role,at,parts) in enumerate(source.items(tid)):
            if i%80==0:
                guard()
            if not isinstance(iid,str) or not iid or type(at) is not int:
                raise ValueError("Invalid message")
            item=hub.key(key,iid)
            if role=="agentMessage":
                agent.add(item)
                continue
            if role!="userMessage":
                raise ValueError("Unknown role")
            if input_times.setdefault(item,at)!=at:
                raise ValueError("Conflicting message timestamp")
            text=filtered(parts)
            if not text:
                skipped.add(item)
                continue
            if item in accepted and accepted[item][1]!=text:
                raise ValueError("Conflicting item")
            accepted[item]=(at,text,hub.key(text))
        if skipped.intersection(accepted) or agent.intersection(input_times):
            raise ValueError("Conflicting role or text")
        # Count a user's turn even when the text filter refuses to retain its body.
        # Unknown RPC timestamps cannot be assigned to a calendar day.
        days=Counter(datetime.fromtimestamp(at/1000,timezone.utc).astimezone().date().isoformat()
                     for at in input_times.values() if at>0)
        changes.append((key,pid,label,version,int(archive),len(agent),len(skipped),accepted,days))
    if progress:
        progress("saving",len(unique),len(unique))
    stats["scanned"]=len(changes)
    return changes,stats,owner


def commit(db,scope,changes,stats):
    for key,pid,label,version,archived,agents,skips,items,days in changes:
        if not hub.remember(db,scope,pid,label):
            raise PermissionError
        db.execute("""INSERT INTO hub_threads VALUES(?,?,?,?,?,?,?) ON CONFLICT(scope,thread)
            DO UPDATE SET project=excluded.project,version=excluded.version,archived=excluded.archived,
            assistant=excluded.assistant,skipped=excluded.skipped""",(scope,key,pid,version,archived,agents,skips))
        db.execute("DELETE FROM hub_activity_days WHERE scope=? AND thread=?",(scope,key))
        db.executemany("INSERT INTO hub_activity_days VALUES(?,?,?,?)",
                       ((scope,key,day,n) for day,n in days.items()))
        old={i:(digest,created) for i,digest,created in db.execute(
            "SELECT item,digest,created FROM hub_messages WHERE scope=? AND thread=?",(scope,key))}
        for item,(at,body,digest) in items.items():
            if old.get(item)==(digest,at):
                continue
            stats["edited" if item in old else "new"]+=1
            db.execute("""INSERT INTO hub_messages VALUES(?,?,?,1,?,?,?) ON CONFLICT(scope,thread,item)
               DO UPDATE SET revision=revision+1,body=excluded.body,digest=excluded.digest,created=excluded.created""",
               (scope,key,item,at,body,digest))
        for removed in old.keys()-items.keys():
            stats["removed"]+=1
            db.execute("DELETE FROM hub_messages WHERE scope=? AND thread=? AND item=?",(scope,key,removed))


@contextmanager
def sync_lock(store):
    """An empty, per-database/scope OS lock. Process exit releases it even after a hard kill."""
    path = store.path.with_name(store.path.name+"."+hub.key(store.scope)+".sync-lock")
    # Never unlink an unlocked file: another worker might already have opened it.
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            acquire = lambda: msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(stream,fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            stream.seek(0)
            acquire()
        except (PermissionError,BlockingIOError) as exc:
            raise RuntimeError("Already running") from exc
        yield


def synchronize(store,providers,*,direct=False,full=False,progress=None):
    store.path.parent.mkdir(parents=True,exist_ok=True)
    with sync_lock(store):
        return _synchronize(store,providers,direct=direct,full=full,progress=progress)


def _synchronize(store,providers,*,direct,full,progress):
    scope=store.scope
    run=hub.uid()
    with store.tx() as db:
        cfg=hub.policy(db,scope)
        if cfg["paused"] or (not direct and (not cfg["sync"] or not store.settings(db)["enabled"])):
            raise PermissionError
        if not cfg["tag"]:
            for stmt in (hub.companion.DRAFTS,*hub.DDL):
                db.execute(stmt)
            cfg["tag"]=hub.uid()
            db.execute("INSERT INTO hub_policy VALUES(?,?,0,0,0)",(scope,cfg["tag"]))
        for stmt in TABLES:
            db.execute(stmt)
        old=db.execute("SELECT * FROM hub_runs WHERE scope=?",(scope,)).fetchone()
        owner=old["owner"] if old else None
        db.execute("INSERT OR REPLACE INTO hub_runs VALUES(?,?,?,NULL,'running','{}',?)",(scope,run,stamp(),owner))
        excluded={r[0] for r in db.execute("SELECT project FROM hub_projects WHERE scope=? AND excluded=1",(scope,))}
        versions={thread:None if pid in excluded else version for thread,pid,version in db.execute(
            "SELECT thread,project,version FROM hub_threads WHERE scope=?", (scope,))}
    tag=cfg["tag"]
    def report(phase,done=0,total=0):
        if progress:
            progress(scope,run,phase,done,total)
    def guard():
        with store.tx(readonly=True) as db:
            healthy(store,db,tag,run,direct)
    try:
        report("listing")
        with ExitStack() as stack:
            sources=providers if providers is not None else configured_sources(stack)
            if not sources:
                raise ValueError("No source")
            changes,stats,owner=collect(store,sources,guard,versions,excluded,full,owner,report)
        with store.tx() as db:
            healthy(store,db,tag,run,direct)
            commit(db,scope,changes,stats)
            db.execute("UPDATE hub_runs SET finished=?,status='ok',summary=?,owner=? WHERE scope=?",
                       (stamp(),json.dumps(stats),owner,scope))
            if cfg["sync"]==2:
                db.execute("UPDATE hub_policy SET sync=0,tag=? WHERE scope=?",(hub.uid(),scope))
            return status(db,scope)
    except Exception:
        with store.tx() as db:
            db.execute("UPDATE hub_runs SET finished=?,status='failed' WHERE scope=? AND run=?",(stamp(),scope,run))
            if cfg["sync"]==2:
                db.execute("UPDATE hub_policy SET sync=0,tag=? WHERE scope=? AND tag=?",(hub.uid(),scope,tag))
        raise


def local_sources():
    return codex_local.local_sources()


def due(store):
    if not store.path.is_file():
        return False
    with store.tx(readonly=True) as db:
        cfg=hub.policy(db,store.scope)
        if not cfg["sync"] or cfg["paused"] or not store.settings(db)["enabled"]:
            return False
        if not hub.exists(db,"hub_runs"):
            return True
        prev=db.execute("SELECT status,started,finished FROM hub_runs WHERE scope=?",(store.scope,)).fetchone()
        if not prev:
            return True
        if prev["status"]=="running":
            # A stale row is immediately retryable. synchronize re-acquires the
            # same lock and rechecks consent before touching any source.
            try:
                with sync_lock(store):
                    return True
            except RuntimeError:
                return False
        return cfg["sync"]==2 or datetime.now(timezone.utc)-datetime.fromisoformat(prev["finished"])>=timedelta(minutes=5)


class VerifiedServer:
    """Use the same account and project checks when reading message items via App Server."""
    def __init__(self,index,server):
        self.index=index
        self.server=server

    def threads(self):
        catalog={t[0]:t for t in self.index.threads()}
        for tid,path,modified,archived,adapter,_ in self.server.threads():
            if tid not in catalog:
                continue
            _,known,changed,_,_,owner=catalog[tid]
            if hub.project(path,"check")[0]!=hub.project(known,"check")[0]:
                raise ValueError("Project changed")
            yield tid,path,max(changed,modified),archived,adapter,owner

    def items(self,tid):
        return self.server.items(tid)


def configured_sources(stack):
    mode=os.environ.get("AHP_CODEX_SOURCE","index")
    if mode not in ("index","app-server"):
        raise ValueError("Unsupported history source")
    sources=[]
    for home in local_sources():
        index=stack.enter_context(LocalIndex(home))
        if mode=="app-server":
            from codex_rpc import connect
            ask=stack.enter_context(connect(home,Path(__file__).resolve().parent))
            sources.append(VerifiedServer(index,AppServer(ask)))
        else:
            sources.append(index)
    return sources


class Worker:
    def __init__(self,store):
        self.store=store
        self.stop=Event()
        self.thread=Thread(target=self.loop,daemon=True)
        self.current=None

    def progress(self,scope,run,phase,done,total):
        self.current=(scope,run,dict(phase=phase,done=done,total=total,at=stamp()))

    def snapshot(self,scope,run):
        current=self.current
        if self.thread.is_alive() and current and current[:2]==(scope,run):
            return current[2].copy()
        return None

    def loop(self):
        while not self.stop.wait(4):
            try:
                store=self.store()
                if due(store):
                    try:
                        synchronize(store,None,progress=self.progress)
                    finally:
                        self.current=None
            except Exception:
                # Never log private source data. A failed run is visible in the local settings.
                continue


if __name__=="__main__":
    import coach
    import sys
    if sys.argv[1:]!=["--once-local"]:
        raise SystemExit("Use --once-local only after explicit authorization.")
    result=synchronize(coach.local_store(Path(__file__).resolve().parents[1]),None,direct=True,full=True)
    print(json.dumps({k:v for k,v in result.items() if k!="sizes"}|{"projects":len(result["sizes"])}))
