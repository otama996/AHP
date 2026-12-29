"""Explicit Codex review of filtered excerpts. Never persist assistant text."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import sys

import coach
import codex_sync as sync
import global_access as hub
import model_stats as stats


def excerpt(text,width):
    text = re.split(r"<(?:oai-mem-citation|environment_context|system|codex_internal_context)",text)[0]
    text = re.sub(r"\x60{3}.*?(?:\x60{3}|\Z)"," ",text,flags=re.S)
    text = re.sub(r"!?\[([^\]\n]{0,120})\]\([^)\n]*\)",r"\1",text)
    text = sync.PRIVATE.sub("[已隐藏]",text)
    text = " ".join(line.strip() for line in text.splitlines()
                    if line.strip() and not sync.SECRET.search(line))
    text = re.sub(r"[*#\x60]+","",text)
    return text[:width]+("…" if len(text)>width else "")


def pending(db,store):
    if not hub.exists(db,"model_turns"):
        raise PermissionError
    return {(r[0],r[1]):r[2] for r in db.execute("""SELECT t.thread,t.turn,t.fingerprint
        FROM model_turns t JOIN model_scans s USING(scope,thread)
        JOIN hub_threads h USING(scope,thread,project) JOIN hub_projects p USING(scope,project)
        WHERE scope=? AND excluded=0 AND t.verdict IS NULL""",(store.scope,))}


def batch(store):
    if not store.path.is_file():
        raise PermissionError
    rows = []
    with ExitStack() as stack:
        db = stack.enter_context(store.tx(readonly=True))
        state = stats.scope_state(store,db)
        todo = pending(db,store)
        threads = {k for k,_ in todo}
        for key,src,tid in stats.sources(stack,store,state):
            if key not in threads:
                continue
            msgs = stats.messages(db,store.scope,key)
            for response in stats.responses(src,tid,key,msgs):
                if response is None:
                    continue
                turn,pos,_,_,fingerprint,_,question,answer,following = response
                if todo.get((key,turn))!=fingerprint:
                    continue
                rows.append((key,pos,turn,fingerprint,question,answer,following))
    if len(rows)!=len(todo):
        raise ValueError("Refresh changed history before reviewing")
    rows.sort(key=lambda r:(r[0],r[1]))
    token = hub.key("review-v1",store.scope,state[0],*(r[3] for r in rows))
    return state,token,rows


def sample(store,start=1,limit=50,width=160):
    if not (1<=limit<=200 and 1<=start and 12<=width<=800):
        raise ValueError
    state,token,rows = batch(store)
    groups = {}
    items = []
    for i,(key,_,_,_,question,answer,following) in enumerate(rows,1):
        group = groups.setdefault(key,len(groups)+1)
        if start<=i<start+limit:
            q,a = excerpt(question,width),excerpt(answer,width)
            items.append([i,group,q,a,excerpt(following,width)] if q and a else [i,group,"","",""])
    with store.tx(readonly=True) as db:
        if stats.scope_state(store,db)!=state:
            raise PermissionError
    return dict(snapshot=token,total=len(rows),items=items)


def publish(store,decision):
    if not isinstance(decision,dict) or set(decision)!={"snapshot","total","votes"}:
        raise ValueError
    state,token,rows = batch(store)
    votes = decision["votes"]
    if (decision["snapshot"]!=token or type(decision["total"]) is not int or
        decision["total"]!=len(rows) or not isinstance(votes,dict) or not votes):
        raise ValueError
    updates = {}
    for label,indices in votes.items():
        if label not in stats.VERDICTS or not isinstance(indices,list):
            raise ValueError
        for i in indices:
            if type(i) is not int or not 1<=i<=len(rows) or i in updates:
                raise ValueError
            key,_,turn,digest,question,answer,_ = rows[i-1]
            if label!="unknown" and not (excerpt(question,160) and excerpt(answer,160)):
                raise ValueError
            updates[i] = (label,store.scope,key,turn,digest)
    if not updates:
        raise ValueError
    with store.tx() as db:
        if stats.scope_state(store,db)!=state or pending(db,store)!={(k,t):d for k,_,t,d,*_ in rows}:
            raise PermissionError
        db.executemany("""UPDATE model_turns SET verdict=? WHERE scope=? AND thread=?
                       AND turn=? AND fingerprint=? AND verdict IS NULL""",updates.values())
    return dict(reviewed=len(updates),pending=len(rows)-len(updates))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["sample","publish"])
    parser.add_argument("--start",type=int,default=1)
    parser.add_argument("--limit",type=int,default=50)
    parser.add_argument("--width",type=int,default=160)
    args = parser.parse_args()
    store = coach.local_store(Path(__file__).resolve().parents[1])
    try:
        result = (sample(store,args.start,args.limit,args.width) if args.action=="sample"
                  else publish(store,json.load(sys.stdin)))
        print(json.dumps(result,ensure_ascii=False))
    except Exception:
        print("无法复核。请检查授权，刷新模型统计后重新核对批次和编号。")
        return 1
    return 0


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf8")
    raise SystemExit(main())
