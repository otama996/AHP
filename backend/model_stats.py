"""Local Codex comparisons. Only an explicit CLI refresh reads turn metadata."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime
import io
import json
from pathlib import Path
import re

import codex_sync as sync
import global_access as hub

SCANS = """CREATE TABLE IF NOT EXISTS model_scans(
    scope TEXT, thread TEXT, project TEXT, version TEXT, scanned TEXT, skipped INTEGER,
    PRIMARY KEY(scope,thread),
    FOREIGN KEY(scope,thread) REFERENCES hub_threads(scope,thread) ON DELETE CASCADE)"""
TURNS = """CREATE TABLE IF NOT EXISTS model_turns(
    scope TEXT, thread TEXT, turn TEXT, position INTEGER, started INTEGER,
    model TEXT, effort TEXT, ms INTEGER, fingerprint TEXT, verdict TEXT,
    PRIMARY KEY(scope,thread,turn),
    FOREIGN KEY(scope,thread) REFERENCES model_scans(scope,thread) ON DELETE CASCADE)"""
EFFORTS = ("none","minimal","low","medium","high","xhigh","ultra")
UNKNOWN = "未知"
# One independent assessment per completed response. Never inferred from silence.
FIRST = ("solved","wrong","partial")
CHECKED = ("solved","wrong","correct","error")
VERDICTS = (*CHECKED,"partial","unknown")


def scope_state(store, db):
    scope = store.scope
    cfg = hub.policy(db,scope)
    if not store.settings(db)["enabled"] or cfg["paused"] or not hub.exists(db,"hub_runs"):
        raise PermissionError
    run = db.execute("SELECT owner,status FROM hub_runs WHERE scope=?",(scope,)).fetchone()
    if not run or not run[0] or run[1] != "ok":
        raise PermissionError
    allowed = {thread:(project,version) for thread,project,version in db.execute("""
        SELECT thread,project,version FROM hub_threads JOIN hub_projects USING(scope,project)
        WHERE scope=? AND excluded=0""",(scope,))}
    return cfg["tag"],run[0],allowed


def sources(stack, store, state, *, matched_only=False):
    """Match the newest local index to previously synchronized, visible projects."""
    _,owner,allowed = state
    chosen = {}
    for home in sync.local_sources():
        src = stack.enter_context(sync.LocalIndex(home))
        for tid,cwd,stamp,archived,_,who in src.threads():
            key = hub.key(store.scope,tid)
            if key not in allowed:
                continue
            if who != owner:
                raise PermissionError
            if key not in chosen or stamp > chosen[key][0]:
                chosen[key] = stamp,src,tid,cwd,archived
    for key,(stamp,src,tid,cwd,archived) in chosen.items():
        project,version = allowed[key]
        if hub.project(cwd,store.scope)[0]!=project:
            continue
        if matched_only and not any(sync.thread_version(stamp,project,archived,adapter)==version
                                    for adapter in ("index","rpc")):
            continue
        yield key,src,tid


def rollout(home, filename, tid):
    # Old catalog paths may retain the Windows extended path prefix, or omit .zst.
    path = Path(filename.removeprefix("\\\\?\\"))
    if not path.is_absolute() or str(path).startswith(("\\\\","//")):
        return None
    if path.suffix == ".jsonl" and not path.is_file():
        path = path.with_suffix(".jsonl.zst")
    if not re.fullmatch(r"rollout-[\w.-]+-"+re.escape(tid)+r"\.jsonl(?:\.zst)?",path.name):
        return None
    if not any(path.resolve().is_relative_to((home/folder).resolve())
               for folder in ("sessions","archived_sessions")):
        return None
    return path


def contexts(src,tid):
    import zstandard as zstd
    filename = src.db.execute("SELECT rollout_path FROM threads WHERE id=?",(tid,)).fetchone()[0]
    found = {}
    try:
        path = rollout(src.home,filename or "",tid)
        if not path:
            return {}
        with ExitStack() as stack:
            raw = stack.enter_context(path.open("rb"))
            if path.suffix == ".zst":
                raw = stack.enter_context(io.BufferedReader(zstd.ZstdDecompressor().stream_reader(raw)))
            for line in raw:
                if b'"turn_context"' not in line[:128]:
                    continue
                event = json.loads(line)
                if event.get("type") != "turn_context":
                    continue
                data = event["payload"]
                turn = data.get("turn_id")
                model = data.get("model")
                effort = data.get("effort")
                if not isinstance(model,str) or not re.fullmatch(r"[\w.-]{1,64}",model):
                    model = UNKNOWN
                pair = model,effort if effort in EFFORTS else UNKNOWN
                if turn and found.setdefault(turn,pair) != pair:
                    found[turn] = UNKNOWN,UNKNOWN
    except (OSError,ValueError,AttributeError,TypeError,KeyError,zstd.ZstdError):
        return {}
    return found


def _final_text(raw):
    # A final item ID can outlive the message it references.
    if not raw:
        return None
    try:
        item = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    text = item.get("text") if isinstance(item,dict) else None
    return text if isinstance(text,str) and text.strip() else None


def responses(src,tid,key,messages):
    """Keep the next user request adjacent, including failed/interrupted boundaries."""
    records = list(src.db.execute("""SELECT t.turn_id,t.rollout_ordinal,t.started_at,t.duration_ms,
        t.status,t.first_user_item_id,t.final_agent_item_id,i.item_json
        FROM hist.thread_turns t LEFT JOIN hist.thread_items i ON i.thread_id=t.thread_id
          AND i.item_id=t.final_agent_item_id AND i.turn_id=t.turn_id AND i.item_type='agentMessage'
        WHERE t.thread_id=? ORDER BY t.rollout_ordinal""",(tid,)))
    def prompt(index):
        if not 0<=index<len(records) or not records[index][5]:
            return ""
        return messages.get(hub.key(key,records[index][5]),"")
    for i,(turn,pos,start,ms,status,user,final,raw) in enumerate(records):
        if not user:
            continue
        answer = _final_text(raw) if status=="completed" and final else None
        if answer is None:
            yield None
            continue
        question,following = prompt(i),prompt(i+1)
        fingerprint = hub.key("v1",turn,question,answer,following)
        yield (hub.key(key,turn),pos,start,ms if type(ms) is int and ms>=0 else None,
               fingerprint,turn,question,answer,following)


def messages(db,scope,key):
    return dict(db.execute("SELECT item,body FROM hub_messages WHERE scope=? AND thread=?",(scope,key)))


def refresh(store):
    if not store.path.is_file():
        raise PermissionError
    with store.tx(readonly=True) as db:
        auto = hub.policy(db,store.scope)["sync"]==1
    if auto:
        sync.synchronize(store,None)
    scope = store.scope
    scans,rows = [],[]
    stamp = sync.stamp()
    with ExitStack() as stack:
        db = stack.enter_context(store.tx(readonly=True))
        state = scope_state(store,db)
        for key,src,tid in sources(stack,store,state,matched_only=True):
            meta = contexts(src,tid)
            skipped = 0
            for response in responses(src,tid,key,messages(db,scope,key)):
                if response is None:
                    skipped += 1
                    continue
                turn,pos,start,ms,fingerprint,identity = response[:6]
                model,effort = meta.get(identity,(UNKNOWN,UNKNOWN))
                rows.append((scope,key,turn,pos,start,model,effort,ms,fingerprint))
            scans.append((scope,key,*state[2][key],stamp,skipped))
    if not scans:
        raise PermissionError
    with store.tx() as db:
        if scope_state(store,db)!=state:
            raise PermissionError
        db.execute(SCANS)
        db.execute(TURNS)
        prior = {(k,t,d):v for k,t,d,v in db.execute("""SELECT thread,turn,fingerprint,verdict
            FROM model_turns WHERE scope=? AND verdict IS NOT NULL""",(scope,))}
        db.executemany("DELETE FROM model_scans WHERE scope=? AND thread=?",
                       ((scope,k) for _,k,*_ in scans))
        db.executemany("INSERT INTO model_scans VALUES(?,?,?,?,?,?)",scans)
        db.executemany("INSERT INTO model_turns VALUES(?,?,?,?,?,?,?,?,?,?)",
                       ((*r,prior.get((r[1],r[2],r[8]))) for r in rows))


def summarize(rows):
    votes = Counter(v for _,v in rows)
    timing = [ms for ms,_ in rows if ms is not None]
    checked = sum(votes[k] for k in CHECKED)
    first = sum(votes[k] for k in FIRST)
    errors = votes["wrong"]+votes["error"]
    return dict(turns=len(rows),timed=len(timing),checked=checked,errors=errors,
                first=first,solved=votes["solved"],partial=votes["partial"],pending=votes[None],unclear=votes["unknown"],
                errorRate=round(100*errors/checked,1) if checked else None,
                firstRate=round(100*votes["solved"]/first,1) if first else None,
                seconds=round(sum(timing)/len(timing)/1000,1) if timing else None)


def view(store, *, db=None):
    if not store.path.is_file() or not store.path.stat().st_size:
        return dict(status="disabled")
    if db is None:
        with store.tx(readonly=True) as reader:
            return _snapshot(store, reader)
    return _snapshot(store, db)


def _snapshot(store, db):
    scope = store.scope
    if not store.settings(db)["enabled"] or hub.policy(db,scope)["paused"]:
        return dict(status="disabled")
    if not hub.exists(db,"model_scans"):
        return dict(status="empty")
    visible = """ FROM model_scans s JOIN hub_threads h USING(scope,thread,project)
        JOIN hub_projects p USING(scope,project) WHERE scope=? AND excluded=0"""
    scans = db.execute("SELECT s.scanned,s.skipped,s.version!=h.version"+visible,(scope,)).fetchall()
    if not scans:
        return dict(status="empty")
    groups = defaultdict(list)
    all_rows,dates = [],[]
    for model,effort,ms,verdict,started in db.execute("""SELECT model,effort,ms,verdict,started
            FROM model_turns JOIN (SELECT scope,thread"""+visible+") USING(scope,thread)",(scope,)):
        groups[model,effort].append((ms,verdict))
        all_rows.append((ms,verdict))
        if started:
            dates.append(datetime.fromtimestamp(started).date().isoformat())
    order = (*EFFORTS,UNKNOWN)
    rows = [dict(model=m,effort=e,**summarize(groups[m,e]))
            for m,e in sorted(groups,key=lambda x:(x[0],order.index(x[1])))]
    models = defaultdict(list)
    for (model,_), turns in groups.items():
        if model != UNKNOWN:
            models[model].extend(turns)
    by_model = [dict(model=name, **summarize(items),
                     ms=sum(ms for ms,_ in items if ms is not None))
                for name,items in sorted(models.items())]
    count = db.execute("""SELECT count(*) FROM hub_threads JOIN hub_projects USING(scope,project)
                          WHERE scope=? AND excluded=0""",(scope,)).fetchone()[0]
    return dict(status="ok",scanned=max(r[0] for r in scans),threads=len(scans),rows=rows,byModel=by_model,
                start=min(dates,default=None),end=max(dates,default=None),total=summarize(all_rows),
                skipped=sum(r[1] for r in scans),stale=count-len(scans)+sum(r[2] for r in scans))


def render(data):
    if data["status"]!="ok":
        return ("本机报告已关闭或暂停。" if data["status"]=="disabled" else
                "暂无模型统计。请先同步 Codex 对话，再运行 .\\open-ahp.ps1 -Report models -Refresh。")
    total = data["total"]
    lines = ["# Codex 模型表现 · 对话复核估计","",
             f'{data["start"] or "—"} 至 {data["end"] or "—"} · {data["threads"]} 个会话 · '
             f'{total["turns"]} 轮完成 · 跳过 {data["skipped"]} 轮未完成或缺最终回复。','',
             '| 模型 | 档位 | 完成轮数 | 出错率（错/可判） | 一次解决率（解决/首轮） | 平均耗时（计时轮数） |',
             '|---|---|---:|---:|---:|---:|']
    def rate(value,n,d):
        return "—" if not d else f"{value:g}%（{n}/{d}）"
    for r in [*data["rows"],dict(model="合计",effort="",**total)]:
        seconds = f'{r["seconds"]:g} 秒（{r["timed"]}）' if r["timed"] else "—"
        lines.append(f'| {r["model"]} | {r["effort"]} | {r["turns"]} | '
                     f'{rate(r["errorRate"],r["errors"],r["checked"])} | '
                     f'{rate(r["firstRate"],r["solved"],r["first"])} | {seconds} |')
    lines.extend(["",f'待复核 {total["pending"]} 轮，证据不足 {total["unclear"]} 轮，首轮部分完成或受阻 {total["partial"]} 轮。'
        f'有 {data["stale"]} 个同步会话新增、变更或未匹配，数据截至本次扫描。',
        "出错率按可判断对错的回答计算，含后续修复。一次解决率按可判定的新需求首轮计算，部分完成计未解决。"
        "无后续反馈不等于成功。耗时为已完成用户轮次的实际总耗时，含工具与等待。"
        "复核依据为筛选后的提问、最终回复和后续反馈，包含助手自述的测试结果，未经用户逐项验收。"
        "小样本和任务难度差异会影响比较。0% 仅表示可判样本中未发现错误，— 表示没有分母。"])
    return "\n".join(lines)


if __name__=="__main__":
    import coach
    import sys
    try:
        data = view(coach.local_store(Path(__file__).resolve().parents[1]))
        if data["status"]!="ok":
            raise PermissionError
        print(json.dumps(data))
    except Exception:
        sys.exit("No model report available")
