"""Join two explicitly paired, previously reviewed local snapshots. No provider calls."""
import json
import unicodedata
from collections import defaultdict
from dataclasses import asdict
from statistics import mean

from sqlalchemy import text

from analysis_queue import digest
from behavior import assess, key
from dimensions import DIMENSIONS
from local_review import DATA, CODEX, annotations, labels, read_codex
from portrait import synthesize
from preferences import preferences, questions
from report_view import read_reports
from strength import evaluate
from workflow import snapshot

PAIR = DATA / "joint-review.json"
SOURCES = ("ChatGPT", "Codex")


def fingerprint(value):
    return key(" ".join(unicodedata.normalize("NFKC", value).casefold().split()))


def balanced(name, evidence):
    groups = {s:[e for e in evidence if e["source"]==s] for s in SOURCES}
    parts = {s:evaluate(name, rows) for s,rows in groups.items()}
    valid = [s for s,p in parts.items() if p["index"] is not None]
    stats = evaluate(name, evidence)
    stats["index"] = round(mean(parts[s]["index"] for s in valid),1) if valid else None
    stats["level"] = "不足"
    if valid:
        stats["level"] = "低" if len(valid)==1 else min(
            (parts[s]["level"] for s in valid),key=["低","中","高"].index)
    # Leave one conversation out, holding the eligible set of sources fixed.
    samples = []
    lost = 0
    for s in valid:
        for chat in {e["chat"] for e in groups[s]}:
            reduced = evaluate(name,[e for e in groups[s] if e["chat"]!=chat])["index"]
            if reduced is None:
                lost += 1
            else:
                samples.append(round(mean([reduced]+[parts[t]["index"] for t in valid if s!=t]),1))
    stats["sensitivity"] = dict(low=min(samples,default=None),high=max(samples,default=None),lost=lost)
    for k,row in stats["rows"].items():
        scores = [p["rows"][k]["points"] for p in parts.values() if p["rows"][k]["n"]]
        row["points"] = round(mean(scores),1) if scores else None
    return dict(strength=stats, parts=parts, evidence=evidence, score=None,
                confidence=stats["level"], conversations=stats["n"], covered=stats["covered"],
                indicators=len(stats["rows"]),conflicts=sum(r["mixed"] for r in stats["rows"].values()))


def overall(dimensions):
    scores = [m["strength"]["index"] for m in dimensions.values()]
    valid = [v for v in scores if v is not None]
    return dict(score=round(mean(valid),1) if valid else None, count=len(valid))


def analysis_confidence(dimensions):
    """Conservative majority of coverage grades, independent of the score values."""
    levels = [dimensions[name]["strength"]["level"] for name in DIMENSIONS]
    counts = {level:levels.count(level) for level in ("高", "中", "低", "不足")}
    majority = len(levels)//2 + 1
    supported = counts["高"] + counts["中"]
    if counts["高"] >= majority:
        level = "高"
    elif supported >= majority:
        level = "中"
    elif counts["不足"] == len(levels):
        level = "不足"
    else:
        level = "低"
    return dict(level=level, counts=counts, supported=supported, majority=majority)


def combine(reviews, bodies, clues, coverage):
    if reviews[0]["rubric"] != reviews[1]["rubric"]:
        raise ValueError("Incompatible reviews")
    rows = defaultdict(list)
    owners, excerpts, duplicates = {}, {}, {}
    for source,prefix,report in zip(SOURCES,("G","C"),reviews,strict=True):
        marks = {c["quote"]:{k:c[k] for k in ("context","action","facts")}
                 for c in report["behavior"]["cases"]}
        for name,metric in report["dimensions"].items():
            for entry in metric["evidence"]:
                chat, item = prefix+str(entry["chat"]), prefix+str(entry["item"])
                e = dict(entry, chat=chat, item=item, source=source)
                token = fingerprint(e["quote"])
                body = bodies[item]
                primary = owners.setdefault(body,item)
                previous = excerpts.setdefault(token,item) if primary==item else primary
                if primary!=item or previous!=item:
                    duplicates[item,token] = dict(source=source,chat=chat,item=item,quote=e["quote"],
                                                   kept=previous if previous!=item else primary)
                    continue
                if e["quote"] in marks:
                    e["mark"] = marks[e["quote"]]
                rows[name].append(e)
    dimensions = {name:balanced(name,rows[name]) for name in DIMENSIONS}
    report = dict(source="ChatGPT + Codex",version="5.1",method="balanced-5.0",
                  model="本地联合复核",rubric=reviews[0]["rubric"],profile=[],
                  created=max(r["created"] for r in reviews),dimensions=dimensions)
    synthesize(assess(report))
    cases = report["behavior"]["cases"]
    actions = defaultdict(lambda:[{},{}])
    counters = {e["quote"] for group in rows.values() for e in group if e["direction"]=="反例"}
    for i,c in enumerate(cases):
        if c["action"]!="其他" and c["quote"] not in counters:
            actions[c["action"]][int(c["chat"].startswith("C"))].setdefault(c["chat"],i)
    patterns = [dict(action=k,refs=[list(g.values()),list(c.values())],shared=min(len(g),len(c))>=2)
                for k,(g,c) in actions.items()]
    patterns.sort(key=lambda p:(not p["shared"],-min(map(len,p["refs"])),-sum(map(len,p["refs"]))))
    prefs = preferences([e for group in rows.values() for e in group],clues)
    report["joint"] = dict(coverage=coverage, duplicates=list(duplicates.values()),patterns=patterns,
                           preferences=prefs,overall=overall(dimensions),
                           confidence=analysis_confidence(dimensions),
                           questions=questions(prefs,dimensions["人格与心理"]["strength"]["rows"]))
    return report


def codex_rows(conn):
    return conn.execute(text("""
        SELECT thread_id,item_id,revision,digest,body FROM (
            SELECT *,row_number() OVER (PARTITION BY thread_id,item_id ORDER BY revision DESC) AS rn
            FROM codex_user_revision
        ) WHERE rn=1 AND origin='vscode' AND kind='text'
        ORDER BY thread_id,created_ms,item_id
    """)).all()


def codex_id(rows):
    return digest([(r.thread_id,r.item_id,r.revision,r.digest) for r in rows])


def read_joint(engine):
    binding = json.loads(PAIR.read_text(encoding="utf8"))
    scope, sources = snapshot(engine)
    stamp = digest([asdict(s) for s in sources])
    if stamp!=binding["g"] or digest(asdict(scope))!=binding["scope"]:
        raise ValueError("Changed ChatGPT snapshot")
    originals = {(s.conversation,s.message):s for s in sources}
    bodies, verified = {}, {}

    def check(e, body, revision):
        if (revision!=e["revision"] or not 0<=e["start"]<e["end"]<=len(body)
                or body[e["start"]:e["end"]]!=e["quote"]):
            raise ValueError("Invalid local citation")

    def verify(identity,e):
        src = originals[e["conversation"],e["message"]]
        if identity!=stamp or key(src.text)!=e["digest"]:
            raise ValueError("Invalid report")
        check(e,src.text,src.revision)
        verified[id(e)] = fingerprint(src.text)

    with engine.connect() as conn:
        codex = codex_rows(conn)
        if codex_id(codex)!=binding["c"] or any(key(r.body)!=r.digest for r in codex):
            raise ValueError("Changed Codex snapshot")
        g = read_reports(conn,labels(),annotations("ChatGPT"),verify=verify)[0]
    c = read_codex(CODEX)
    if digest(c["dimensions"])!=binding["reviewC"] or digest(g["dimensions"])!=binding["reviewG"]:
        raise ValueError("Review changed")
    for metric in g["dimensions"].values():
        for e in metric["evidence"]:
            bodies["G"+str(e["item"])] = verified[id(e)]
    sample = set(binding["sample"])
    if len(sample)!=c["sample"] or not sample<=set(range(1,len(codex)+1)):
        raise ValueError("Sample changed")
    for metric in c["dimensions"].values():
        for e in metric["evidence"]:
            if e["item"] not in sample:
                raise ValueError("Not reviewed")
            row = codex[e["item"]-1]
            check(e,row.body,row.revision)
            bodies["C"+str(e["item"])] = fingerprint(row.body)
    ga = {fingerprint(s.text) for s in sources}
    ca = {fingerprint(r.body) for r in codex}
    reviewed = ga | {fingerprint(codex[i-1].body) for i in sample}
    coverage = dict(g=len(sources),c=len(codex),sample=len(sample),unique=len(ga|ca),
                    overlap=len(ga&ca),reviewed=len(reviewed),periods=c["periods"])
    return combine([g,c],bodies,binding["clues"],coverage)
