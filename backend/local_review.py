"""Offline compatibility reader for an explicitly selected Codex evidence archive."""
import json
import sqlite3
from hashlib import sha256
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from dimensions import DIMENSIONS
from scoring import RUBRIC
from strength import enrich

DATA = Path(__file__).resolve().parents[1] / "data"
CODEX = DATA / "codex-review.json"


def annotations(source):
    path = DATA / "behavior-labels.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf8")).get(source, {})


def read_codex(path):
    from behavior import assess
    from portrait import synthesize
    review = json.loads(path.read_text(encoding="utf8"))
    if "dimensions" in review:
        synthesize(assess(review, annotations("Codex") if path == CODEX else None))
    return review


def labels():
    path = DATA / "domain-labels.json"
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


def codex_report(conn, archive, topics):
    if archive["source"] != "Codex" or archive["rubric"] != RUBRIC:
        raise ValueError("Incompatible archive")
    # Match the order of the one-time review. Never infer a date from a file timestamp.
    rows = conn.execute(text("""
        SELECT thread_id,item_id,revision,digest,created_ms FROM (
            SELECT *,row_number() OVER (PARTITION BY thread_id,item_id ORDER BY revision DESC) AS rn
            FROM codex_user_revision
        ) WHERE rn=1 AND origin='vscode' AND kind='text'
        ORDER BY thread_id,created_ms,item_id
    """)).all()
    if len(rows) != archive["stats"]["n"]:
        raise ValueError("Different Codex snapshot")
    chats = list(dict.fromkeys(row.thread_id for row in rows))
    sample = {}
    periods = Counter()
    for ref in archive["sampleIndex"]:
        idx = int(ref["message"][1:])
        if not 1 <= idx <= len(rows) or idx in sample:
            raise ValueError("Invalid sample index")
        row = rows[idx-1]
        chat = chats.index(row.thread_id)+1
        if (ref["thread"] != f"C{chat:02}" or ref["digest"] != row.digest
                or ref["revision"] != row.revision):
            raise ValueError("Mismatched source")
        month = datetime.fromtimestamp(row.created_ms/1000).strftime("%Y-%m")
        sample[idx] = (row, chat, month)
        periods[month] += 1
    dims = {}
    for name in DIMENSIONS:
        metric = archive["dimensions"][name]
        evidence = []
        for e in metric["evidence"]:
            idx = int(e["message"][1:])
            row, chat, month = sample[idx]
            if (e["digest"] != row.digest or e["revision"] != row.revision
                    or e["conversation"] != f"C{chat:02}" or e["start"] < 0
                    or not 1 <= e["end"]-e["start"] <= 160):
                raise ValueError("Invalid source reference")
            actual = conn.scalar(text("""
                SELECT body FROM codex_user_revision
                WHERE thread_id=:thread AND item_id=:item AND revision=:revision
            """), dict(thread=row.thread_id,item=row.item_id,revision=row.revision))
            if (not actual or sha256(actual.encode()).hexdigest()!=row.digest
                    or actual[e["start"]:e["end"]] != e["quote"]):
                raise ValueError("Unverified excerpt")
            evidence.append(dict(chat=chat,item=idx,month=month,revision=row.revision,
                                 indicator=e["indicator"],direction=e["direction"],quote=e["quote"],
                                 start=e["start"],end=e["end"],
                                 domains=topics.get(row.digest,[]) if name=="知识结构" else []))
        dims[name] = {k:metric[k] for k in ("score","confidence","conversations","covered","indicators","conflicts")}
        dims[name]["evidence"] = evidence
    if len(sample) != archive["sampleSize"]:
        raise ValueError("Incomplete review")
    return enrich(dict(source="Codex",created=datetime.now(timezone.utc).isoformat(),
                       model="Codex 抽样复核", version="sample-1.0",rubric=RUBRIC,
                       periods=dict(sorted(periods.items())),sample=len(sample),total=len(rows),
                       threads=len(chats),reviewed=len(set(v[1] for v in sample.values())),
                       dimensions=dims,profile=[]))


def publish(path):
    from sqlalchemy import create_engine
    archive = json.loads(path.read_text(encoding="utf8"))
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(
        (DATA / "ahp.db").as_uri()+"?mode=ro",uri=True))
    with engine.connect() as conn:
        report = codex_report(conn, archive, labels())
    engine.dispose()
    with CODEX.open("x",encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    publish(parser.parse_args().archive)

