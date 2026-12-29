"""Explicit Codex excerpt review. The browser and sync worker never send excerpts."""
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from itertools import groupby
import unicodedata
import json
from pathlib import Path
import re
import sys

from dimensions import DIMENSIONS, GROWTH_TAGS, GROWTH_GUIDE
import global_access as hub

METHOD = "Codex 抽样复核"
VERSION = "codex-sample-5"
# A complete, even fully escaped reply with both polarities of every indicator
# must fit the 1 MiB transport. Keep each conversation in one request.
BATCH_SIZE = 96
PRIVATE_REVIEW = re.compile(
    r"已隐藏|[<>]|(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9_-]{24,}|账号|手机号|身份证|住址|邮箱|病历|诊断书|私钥|验证码|令牌"
    r"|\b(?:SSN|social security|home address|medical record|passport|credit card|bank account|"
    r"private key|recovery phrase|seed phrase|verification code|one[- ]time code|date of birth)\b"
    r"|AHP-REVIEW|://|\x60|(?:^|\s)(?:[A-Za-z0-9_]+\s*=\s*\S+)",
    re.IGNORECASE | re.ASCII)


def eligible_line(line):
    if not 6 <= len(line) <= 160 or line.startswith(('#','>','{','[','//','--','$ ')):
        return False
    if len(re.findall(r'[\u4e00-\u9fff]',line)) >= 6:
        return True
    words = re.findall(r"[a-zA-Z]+",line)
    return len(words) >= 3 and sum(map(len,words)) >= 8
INDICATORS = {k for d in DIMENSIONS.values() for k in d.indicators}
DDL = """CREATE TABLE IF NOT EXISTS codex_sample_votes(
    scope TEXT,project TEXT,thread TEXT,item TEXT,digest TEXT,created INTEGER,votes TEXT,
    PRIMARY KEY(scope,thread,item),
    FOREIGN KEY(scope,thread,item) REFERENCES hub_messages(scope,thread,item) ON DELETE CASCADE)"""


# A published batch also covers unselected messages in its sampling frame.
# Revisions let an edit re-enter review without redisclosing prior unchanged text.
SEEN_DDL = """CREATE TABLE IF NOT EXISTS codex_review_seen(
    scope TEXT,thread TEXT,item TEXT,revision INTEGER,project TEXT,
    PRIMARY KEY(scope,thread,item),
    FOREIGN KEY(scope,thread,item) REFERENCES hub_messages(scope,thread,item) ON DELETE CASCADE)"""


FILE_DDL = """CREATE TABLE IF NOT EXISTS file_sample_votes(
    scope TEXT,thread TEXT,item TEXT,created INTEGER,votes TEXT,
    PRIMARY KEY(scope,thread,item))"""


FILE_KEYS = """CREATE TABLE IF NOT EXISTS file_sample_keys(
    scope TEXT, thread TEXT, item TEXT, fingerprint TEXT NOT NULL,
    PRIMARY KEY(scope,thread,item),
    FOREIGN KEY(scope,thread,item) REFERENCES file_sample_votes(scope,thread,item) ON DELETE CASCADE)"""


def strict_json(raw):
    def fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate field")
        return result

    def invalid(_):
        raise ValueError("Invalid number")

    return json.loads(raw,object_pairs_hook=fields,parse_constant=invalid)


def fingerprint(scope, text):
    normalized = unicodedata.normalize("NFKC",text).casefold()
    return hub.key(scope,"excerpt-v1","".join(c for c in normalized if c.isalnum()))


def excerpt(body):
    lines = (s for s in map(str.strip,body.splitlines()) if eligible_line(s))
    return max(lines,key=len,default="")


def file_rows(scope, paths, frame):
    """Read only the explicitly named export files. Never persist user text or paths."""
    from chatgpt_export import timed_messages
    remaining = 64 * 1024 * 1024
    rows = {}
    for path in paths:
        if path.suffix.lower() != ".json" or not path.is_file() or path.stat().st_size > remaining:
            raise ValueError("Invalid export file")
        with path.open("rb") as stream:
            raw = stream.read(remaining + 1)
        frame.update(sha256(raw).digest())
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Oversized export")
        for msg, timestamp in timed_messages(strict_json(raw.decode("utf-8-sig"))):
            thread = hub.key(scope, "chatgpt-export", msg.conversation)
            if type(timestamp) not in (int, float) or not 0 < timestamp <= 32_503_680_000:
                timestamp = 0
            created = int(timestamp * 1000)
            digest = hub.key(msg.body)
            item = hub.key(thread, msg.message or hub.key(str(created),digest))
            row = ("",thread,item,digest,created,msg.body)
            if rows.setdefault((thread,item),row) != row:
                raise ValueError("Conflicting messages")
    groups = defaultdict(list)
    for row in sorted(rows.values(), key=lambda row:(row[4],row[1],row[2])):
        groups[row[1]].append(row)
    return (row for group in groups.values() for row in group)


def check(store, db):
    scope = store.scope
    if not store.settings(db)["enabled"] or hub.policy(db,scope)["paused"] or not hub.exists(db,"hub_runs"):
        raise PermissionError
    run = db.execute("SELECT status,owner FROM hub_runs WHERE scope=?", (scope,)).fetchone()
    if not run or run[0]!="ok" or not run[1]:
        raise PermissionError
    return run[1]


def pending(db,scope):
    # Walk the existing (scope,thread,item) index. Do not materialize the
    # complete history or one Python tuple per previously reviewed message.
    skip = ""
    if hub.exists(db,"codex_review_seen"):
        skip = """AND NOT EXISTS (SELECT 1 FROM codex_review_seen s
            WHERE s.scope=m.scope AND s.thread=m.thread AND s.item=m.item
            AND s.revision=m.revision AND s.project=t.project)"""
    cutoff = None
    old_chats = set()
    if hub.exists(db,"codex_sample_votes"):
        legacy = "SELECT DISTINCT thread FROM codex_sample_votes WHERE scope=?"
        if skip:
            legacy += """ AND NOT EXISTS (SELECT 1 FROM codex_review_seen s
                WHERE s.scope=codex_sample_votes.scope AND s.thread=codex_sample_votes.thread)"""
        old_chats = {r[0] for r in db.execute(legacy,(scope,))}
        if old_chats and hub.exists(db,"ai_history"):
            prior = db.execute("""SELECT created FROM ai_history WHERE scope=? AND source='review'
                                  ORDER BY seq DESC LIMIT 1""",(scope,)).fetchone()
            if prior:
                cutoff = int(datetime.fromisoformat(prior[0]).timestamp()*1000)
    for row in db.execute(f"""SELECT t.project,m.thread,m.item,m.digest,m.created,m.body,m.revision
            FROM hub_messages m CROSS JOIN hub_threads t USING(scope,thread)
            CROSS JOIN hub_projects p USING(scope,project)
            WHERE m.scope=? AND p.excluded=0 AND m.created>0 {skip}
            ORDER BY m.thread,m.created,m.item""",(scope,)):
        if row[1] in old_chats and cutoff is not None and row[4]<=cutoff and row[6]==1:
            continue
        yield row


def codex_votes(db,scope):
    if hub.exists(db,"codex_sample_votes") and not hub.policy(db,scope)["paused"]:
        yield from db.execute("""SELECT v.thread,v.project,v.created,v.votes,m.body
            FROM codex_sample_votes v JOIN hub_messages m USING(scope,thread,item)
            JOIN hub_threads t USING(scope,thread) JOIN hub_projects p ON p.scope=t.scope AND p.project=t.project
            WHERE v.scope=? AND v.digest=m.digest AND v.created=m.created AND v.project=t.project
              AND p.excluded=0 ORDER BY v.thread,v.created,v.item""",(scope,))


def sample(store, db, files=(), *, counts=None):
    """Bind the exact authorized page. Only complete chat groups are consumed."""
    from codex_sync import SECRET, PRIVATE
    scope = store.scope
    frame = sha256()
    if files:
        if not store.settings(db)["enabled"]:
            raise PermissionError
        owner = "file-review"
        rows = file_rows(scope,files,frame)
    else:
        owner = check(store,db)
        rows = pending(db,scope)
    seen = {fingerprint(scope,excerpt(r[4])) for r in codex_votes(db,scope)}
    if hub.exists(db,"file_sample_keys"):
        seen.update(r[0] for r in db.execute("SELECT fingerprint FROM file_sample_keys WHERE scope=?",(scope,)))
    selected = []
    first = last = None
    more = False
    for thread, group in groupby(rows,key=lambda r:r[1]):
        if first is None:
            first = thread
        candidates = []
        unique = set()
        for row in group:
            project, _, item, digest, created, body = row[:6]
            if counts is not None:
                counts["pending"] += 1
            if hub.key(body)!=digest:
                raise ValueError("Message changed")
            if not files:
                frame.update(hub.key(project,thread,item,digest,str(created),str(row[6])).encode())
            if SECRET.search(body) or PRIVATE.search(body) or PRIVATE_REVIEW.search(body):
                continue
            line = excerpt(body)
            if not line:
                continue
            key = fingerprint(scope,line)
            if key in unique:
                continue
            unique.add(key)
            candidates.append((project,thread,item,digest,created,line))
        candidates.sort(key=lambda row:(row[4],row[2]))
        n = len(candidates)
        size = min(3,n)
        choices = []
        for i in range(size):
            segment = candidates[i*n//size:(i+1)*n//size]
            choice = max(segment,key=lambda row:len(row[-1]))
            # For copied chats, select the same three candidates before
            # removing reviewed ones. This avoids paging into unselected rows.
            key = fingerprint(scope,choice[-1])
            if key not in seen:
                choices.append(choice)
                seen.add(key)
        if len(selected)+len(choices)>BATCH_SIZE:
            more = True
            break
        selected.extend(choices)
        last = thread
    if counts is not None:
        counts.update(first=first,last=last,more=more)
    token = hub.key(VERSION,scope,owner,store.settings(db)["mode"],
                    db.execute("SELECT since FROM permissions WHERE scope=?",(scope,)).fetchone()[0],
                    "chatgpt" if files else hub.policy(db,scope)["tag"],
                    frame.hexdigest(),json.dumps(selected,ensure_ascii=False))
    return token,selected


def readiness(store, db):
    """Desktop-only local check. Never expose excerpts, paths, IDs or a publish token."""
    scope = store.scope
    policy = hub.policy(db,scope)
    if policy["paused"]:
        return dict(status="paused")
    if policy["sync"] == 2:
        return dict(status="running")
    run = hub.exists(db,"hub_runs") and db.execute(
        "SELECT status,owner FROM hub_runs WHERE scope=?", (scope,)).fetchone()
    if not run:
        return dict(status="unsynced")
    if run[0] != "ok":
        return dict(status="running" if run[0]=="running" else "failed")
    if not run[1]:
        return dict(status="empty")
    counts = dict(pending=0)
    _, selected = sample(store,db,counts=counts)
    if selected:
        return dict(status="ready",total=len(selected),threads=len({row[1] for row in selected}), **({"more":True} if counts["more"] else {}))
    if counts["pending"]:
        return dict(status="filtered")
    row = db.execute("""SELECT count(*),count(CASE WHEN created>0 THEN 1 END) FROM hub_messages
        JOIN hub_threads USING(scope,thread) JOIN hub_projects USING(scope,project)
        WHERE scope=? AND excluded=0""",(scope,)).fetchone()
    return dict(status="caughtUp" if row[1] else "filtered" if row[0] else "empty")


def preview(store, files=()):
    if not store.path.is_file():
        raise PermissionError
    with store.tx(readonly=True) as db:
        page = dict(pending=0)
        token, selected = sample(store,db,files,counts=page)
    chats = {}
    items = []
    for i,(_,thread,_,_,_,text) in enumerate(selected,1):
        items.append([i,chats.setdefault(thread,len(chats)+1),text])
    result = dict(snapshot=token,total=len(items),threads=len(chats),items=items)
    if page["more"]:
        result["more"] = True
    if not items:
        result["reason"] = "no_eligible_file_excerpts" if files else "no_new_eligible_excerpts"
    return result


def publish(store, decision, stamp, files=()):
    """Merge a complete, current review into the existing authorized evidence."""
    import ai_scores
    if not store.path.is_file():
        raise PermissionError
    with store.tx() as db:
        page = dict(pending=0)
        token, selected = sample(store,db,files,counts=page)
        if (not selected or not isinstance(decision,dict) or set(decision)!={"snapshot","total","votes"}
                or decision["snapshot"]!=token or type(decision["total"]) is not int or decision["total"]!=len(selected)
                or not isinstance(decision["votes"],list)):
            raise ValueError("Stale review")
        votes = defaultdict(set)
        for entry in decision["votes"]:
            if not isinstance(entry,list) or len(entry)!=3:
                raise ValueError("Invalid vote")
            i,indicator,direction = entry
            if (type(i) is not int or not 1<=i<=len(selected) or not isinstance(indicator,str) or (indicator not in INDICATORS and indicator not in GROWTH_TAGS)
                    or direction not in ("支持","反例") or (indicator,direction) in votes[i]):
                raise ValueError("Invalid annotation")
            votes[i].add((indicator,direction))
        for group in votes.values():
            for tag,side in group:
                if tag in GROWTH_TAGS and (side!="支持" or (GROWTH_TAGS[tag][0],"支持") not in group):
                    raise ValueError("Growth evidence requires matching support")
        ai_scores.init(db)
        if files:
            db.execute(FILE_DDL)
            # Repeated exports update a matching message without losing earlier evidence.
            db.executemany("INSERT OR REPLACE INTO file_sample_votes VALUES(?,?,?,?,?)",(
                (store.scope,row[1],row[2],row[4],json.dumps(sorted(votes[i])))
                for i,row in enumerate(selected,1)))
            db.execute(FILE_KEYS)
            db.executemany("INSERT OR REPLACE INTO file_sample_keys VALUES(?,?,?,?)",(
                (store.scope,row[1],row[2],fingerprint(store.scope,row[-1])) for row in selected))
            rows = file_visible(db,store.scope)
            source = "file_review"
        else:
            db.execute(DDL)
            db.execute(SEEN_DDL)
            # Do not rewrite the entire prefix of the mirror on each page.
            # Only the range covered in this transaction may advance.
            db.execute("""INSERT INTO codex_review_seen(scope,thread,item,revision,project)
                       SELECT scope,thread,item,revision,project FROM hub_messages
                       JOIN hub_threads USING(scope,thread) JOIN hub_projects USING(scope,project)
                       WHERE scope=? AND excluded=0 AND created>0 AND thread BETWEEN ? AND ?
                       ON CONFLICT(scope,thread,item) DO UPDATE SET
                           revision=excluded.revision,project=excluded.project
                       WHERE revision<>excluded.revision OR project<>excluded.project""",
                       (store.scope,page["first"],page["last"]))
            db.executemany("INSERT OR REPLACE INTO codex_sample_votes VALUES(?,?,?,?,?,?,?)",(
                (store.scope,*row[:5],json.dumps(sorted(votes[i])))
                for i,row in enumerate(selected,1)))
            rows = visible(db,store.scope)
            if sum(len(group) for _,days in rows.values() for group in days.values())<len(selected):
                raise ValueError("Incomplete review")
            source = "review"
        summary = ai_scores.summarize(rows)
        ai_scores.archive(db,store.scope,source,rows,stamp,summary=summary)
        other = "codex_sample_votes" if files else "file_sample_keys"
        if hub.exists(db,other):
            combined = ai_scores.visible(db,store.scope)
            if len(combined)>len(rows):
                ai_scores.archive(db,store.scope,"joint_review",combined,stamp)
        return ai_scores.describe(summary)


def file_visible(db,scope,seen=None):
    rows = {}
    seen = set() if seen is None else seen
    # Pre-v4 files never stored text or a fingerprint. Keep their published
    # snapshots, but do not pass unverifiable evidence to the current ranking.
    if hub.exists(db,"file_sample_keys"):
        for thread,created,votes,key in db.execute("""SELECT thread,created,votes,fingerprint
                FROM file_sample_votes JOIN file_sample_keys USING(scope,thread,item)
                WHERE scope=? ORDER BY thread,created,item""",(scope,)):
            if key in seen:
                continue
            seen.add(key)
            day = datetime.fromtimestamp(created/1000).date().isoformat() if created else ""
            days = rows.setdefault(("file_review",thread),("",{}))[1]
            days.setdefault(day,[]).append(json.loads(votes))
    return rows


def visible(db,scope,seen=None):
    rows = {}
    seen = set() if seen is None else seen
    for thread,project,created,votes,body in codex_votes(db,scope):
        key = fingerprint(scope,excerpt(body))
        if key in seen:
            continue
        seen.add(key)
        day = datetime.fromtimestamp(created/1000).date().isoformat()
        days = rows.setdefault(("review",thread),(project,{}))[1]
        days.setdefault(day,[]).append(json.loads(votes))
    return rows


def main():
    import coach
    import codex_sync
    store = coach.local_store(Path(__file__).resolve().parents[1])
    if not store.path.is_file():
        raise PermissionError
    import argparse
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action",choices=["sample","publish"])
    parser.add_argument("--chatgpt",type=Path,nargs="+",default=())
    parser.add_argument("--desktop-snapshot")
    args = parser.parse_args()
    if args.desktop_snapshot is not None:
        # A desktop request only reads the exact sample approved at copy time.
        # Never refresh the sync mirror or write labels from the Codex process.
        if args.action!="sample":
            raise ValueError("Read only")
        result = preview(store,args.chatgpt)
        if result["snapshot"]!=args.desktop_snapshot:
            sys.exit("AHP sample changed. Copy a new request from AHP.")
        from dimensions import GUIDE
        result = dict(rubric=GUIDE+"\n"+GROWTH_GUIDE,total=result["total"],items=result["items"])
    elif args.action=="sample":
        if not args.chatgpt:
            # Honor the existing automatic sync interval. Never grant access on a read.
            with store.tx(readonly=True) as db:
                automatic=hub.policy(db,store.scope)["sync"]==1
            if automatic and codex_sync.due(store):
                codex_sync.synchronize(store,None)
        result = preview(store,args.chatgpt)
    else:
        raw = sys.stdin.buffer.read(1024*1024+1)
        if len(raw)>1024*1024:
            raise ValueError("Oversized decision")
        result = publish(store,strict_json(raw.decode("utf-8-sig")),coach.now(),args.chatgpt)
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except PermissionError:
        sys.exit("请先检查本机报告授权、同步状态和账号。")
    except Exception:
        sys.exit("抽样不可用、记录已变化或标注无效。请重新检查同步并抽样，未发布本次评分。")
