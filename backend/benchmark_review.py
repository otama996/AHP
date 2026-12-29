"""Opt-in offline load checks. Uses only generated content and disposable SQLite."""
import argparse
import json
import math
from pathlib import Path
import tempfile
import time

import ai_scores
import coach
import codex_sync
import desktop_review as desktop
import sample_review as review
from test_coach import send
from test_global_access import action

LABELS = [(name,side) for name in sorted(review.INDICATORS) for side in ("支持","反例")]
SCALES = (10_000,100_000,1_000_000)


def report(kind,start,**stats):
    try:
        import resource
        stats["process_maxrss"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except ImportError:
        pass
    print(json.dumps(dict(check=kind,seconds=round(time.monotonic()-start,3),**stats)),flush=True)


class Synthetic:
    def __init__(self,root,count,width):
        self.root,self.count,self.width = root,count,width
        self.reads = 0

    def threads(self):
        for i in range(0,self.count,self.width):
            yield str(i),str(self.root),1,False,"index","fixture"

    def items(self,tid):
        self.reads += 1
        for i in range(int(tid),min(int(tid)+self.width,self.count)):
            yield str(i),"userMessage",1750000000000+i,[dict(type="text",text=f"Synthetic input line number {i}")]


def synchronize(root,count,width):
    store = coach.Ledger(root/"fixture.db",coach.scoped("fake","lab","load"))
    send(store,"enable")
    action(store,"sync","on")
    src = Synthetic(root,count,width)
    start = time.monotonic()
    state = codex_sync.synchronize(store,[src])
    assert state["messages"]==count and state["last"]["new"]==count
    sync_seconds = round(time.monotonic()-start,3)
    reads = src.reads
    repeated = codex_sync.synchronize(store,[src])
    assert repeated["last"]["unchanged"]==reads==src.reads and repeated["messages"]==count
    report("sync_and_retry",start,messages=count,threads=reads,sync_seconds=sync_seconds)
    return store


def reply(req,remaining):
    votes = []
    for i in range(1,req.total+1):
        for name,side in LABELS[:max(0,remaining-len(votes))]:
            votes.append([i,name,side])
    marked = {row[0] for row in votes}
    raw = json.dumps(dict(review=req.key,total=req.total,votes=votes,
                          skipped=[i for i in range(1,req.total+1) if i not in marked]))
    assert len(raw.encode())<=desktop.MAX_REPLY
    return raw,len(votes)


def submit(store,req,raw):
    inbox = desktop.Inbox()
    inbox.active = req
    inbox.finish(store,req,"answered",raw)
    assert inbox.status=="saved"
    inbox.finish(store,req,"answered",raw)
    assert inbox.active is None and inbox.status=="saved"


def mirror(root,count):
    store = synchronize(root,count,1000)
    start = time.monotonic()
    req = desktop.prepare(store,root,(),True)
    assert req.total==min(review.BATCH_SIZE,3*math.ceil(count/1000))
    raw,_ = reply(req,req.total*len(LABELS))
    submit(store,req,raw)
    following = review.preview(store)
    assert bool(following["total"])==req.more
    with store.tx(readonly=True) as db:
        covered = db.execute("SELECT count(*) FROM codex_review_seen").fetchone()[0]
        assert covered==min(count,1000*(req.total//3))
    report("mirror_first_page_and_next",start,messages=count,covered=covered,excerpts=req.total)


def publish_all(root,count):
    items = math.ceil(count/len(LABELS))
    store = synchronize(root,items,3)
    start = time.monotonic()
    pages = written = size = 0
    while written<count:
        req = desktop.prepare(store,root,(),True)
        assert req and 0<req.total<=review.BATCH_SIZE
        raw,n = reply(req,count-written)
        assert n>0
        size = max(size,len(raw.encode()))
        submit(store,req,raw)
        written += n
        pages += 1
        assert req.more==(written<count)
    assert not review.preview(store)["total"]
    with store.tx(readonly=True) as db:
        assert db.execute("SELECT count(*),sum(json_array_length(votes)) FROM codex_sample_votes").fetchone()[:]==(items,count)
        assert db.execute("SELECT count(*) FROM codex_review_seen").fetchone()[0]==items
        assert db.execute("SELECT count(*) FROM ai_history").fetchone()[0]==pages
        assert ai_scores.view(db,store.scope)["current"]["sample"]==items
    report("desktop_saved_all",start,labels=written,pages=pages,excerpts=items,max_bytes=size)


def aggregate(count):
    start = time.monotonic()
    rows = {}
    remaining = count
    pages = 0
    while remaining:
        total = min(review.BATCH_SIZE,math.ceil(remaining/len(LABELS)))
        req = desktop.Request("fixture","","snapshot",total,(),0)
        raw,n = reply(req,remaining)
        decision = desktop.decision(req,raw)
        assert len(decision["votes"])==n>0
        for i,name,side in decision["votes"]:
            key = ("review",pages*review.BATCH_SIZE+i)
            rows.setdefault(key,("",{"d":[[]]}))[1]["d"][0].append((name,side))
        pages += 1
        remaining -= n
    summary = ai_scores.summarize(rows)
    assert summary["sample"]==math.ceil(count/len(LABELS))
    assert summary==ai_scores.summarize(dict(reversed(rows.items())))
    report("parse_and_aggregate_twice",start,labels=count,pages=pages,excerpts=len(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=["mirror","publish","aggregate"])
    parser.add_argument("size",type=int,choices=SCALES)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="ahp-load-") as folder:
        if args.mode=="aggregate":
            aggregate(args.size)
        elif args.mode=="mirror":
            mirror(Path(folder),args.size)
        else:
            publish_all(Path(folder),args.size)
