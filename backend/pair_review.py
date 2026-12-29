"""Explicitly pair two authorized archives with the matching local reviews."""
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import create_engine
from analysis_queue import digest
from behavior import key
from local_review import CODEX, DATA, annotations, codex_report, labels, read_codex
from report_view import read_reports
from unified import PAIR, codex_id, codex_rows
from workflow import snapshot


def register(engine, full, sample, clues, target):
    scope, sources = snapshot(engine)
    stamp = digest([asdict(s) for s in sources])
    if full["snapshot"]!=stamp or len(sources)!=full["messages"]:
        raise ValueError("Archive does not cover this snapshot")
    with engine.connect() as conn:
        rows = codex_rows(conn)
        c = codex_report(conn,sample,labels())
        g = read_reports(conn,labels(),annotations("ChatGPT"))[0]
    if c["dimensions"]!=json.loads(CODEX.read_text(encoding="utf8"))["dimensions"]:
        raise ValueError("Different Codex review")
    c = read_codex(CODEX)
    for source,review in zip(("ChatGPT","Codex"),(g,c)):
        available = {key(e["quote"]) for m in review["dimensions"].values() for e in m["evidence"]}
        if not set(clues.get(source,{}))<=available:
            raise ValueError("Unknown excerpt")
    binding = dict(g=stamp,scope=digest(asdict(scope)),c=codex_id(rows),clues=clues,
                   sample=[int(r["message"][1:]) for r in sample["sampleIndex"]],
                   reviewG=digest(g["dimensions"]),reviewC=digest(c["dimensions"]))
    with target.open("x",encoding="utf8") as out:
        json.dump(binding,out,ensure_ascii=False)


if __name__=="__main__":
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("full",type=Path)
    cli.add_argument("sample",type=Path)
    cli.add_argument("--clues",type=Path)
    args = cli.parse_args()
    db = create_engine("sqlite://", creator=lambda: sqlite3.connect(
        (DATA/"ahp.db").as_uri()+"?mode=ro",uri=True))
    def read(p):
        return json.loads(p.read_text(encoding="utf8"))
    register(db,read(args.full),read(args.sample),read(args.clues) if args.clues else {},PAIR)
