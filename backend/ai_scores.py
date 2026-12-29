"""Score only Codex-reviewed excerpts. Legacy snapshots are read-only and isolated."""
from collections import defaultdict
from datetime import datetime
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

import global_access as hub
from dimensions import DIMENSIONS, GROWTH_TAGS
import sample_review
from strength import evaluate
from math import fsum

FORMULA = 'dimension-performance-1'
COVERAGE_TARGET = 6

HISTORY = """CREATE TABLE IF NOT EXISTS ai_history(
    seq INTEGER PRIMARY KEY,scope TEXT,source TEXT,created TEXT,projects TEXT,
    digest TEXT,scores TEXT)"""
# Names on disk distinguish today's reviewed data from the old automatic scores.
SOURCES = {"review":("codex",sample_review.METHOD),"file_review":("chatgpt","Codex 复核 · ChatGPT 文件")}
TIPS = {
    "认知行为":"下次把问题拆成两个可测试的步骤，记下预期结果和实际差异。",
    "情绪与沟通":"下次沟通时，先复述对方的顾虑，再说明自己的感受和具体诉求。",
    "知识结构":"挑一个用过的方法，解释它为什么有效，再举出一个失效条件。",
    "金融素养":"选一个虚构的预算方案，分别说明现金流变化和最坏情况下的损失。",
    "逻辑表现":"为一个结论找出另一种解释，再记录能区分两者的证据。",
    "人格与心理":"做下一次选择时，记下备选方案和取舍理由，事后回看落实情况。",
}


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["view"]


def init(db):
    db.execute(HISTORY)


def erase(db,scope,*,all_sources=False,project=None):
    """Respect explicit erasure requests even for upgraded databases."""
    if hub.exists(db,"codex_sample_votes"):
        db.execute("DELETE FROM codex_sample_votes WHERE scope=? AND (? IS NULL OR project=?)",
                   (scope,project,project))
    if hub.exists(db,"codex_review_seen"):
        db.execute("DELETE FROM codex_review_seen WHERE scope=? AND (? IS NULL OR project=?)",
                   (scope,project,project))
    if all_sources and hub.exists(db,"file_sample_votes"):
        db.execute("DELETE FROM file_sample_votes WHERE scope=?",(scope,))
    if all_sources and hub.exists(db,"leaderboard_membership"):
        db.execute("DELETE FROM leaderboard_membership WHERE scope=?",(scope,))
    if all_sources and hub.exists(db,"model_membership"):
        db.execute("DELETE FROM model_membership WHERE scope=?",(scope,))
    if not project and hub.exists(db,"ai_auto"):
        db.execute("DELETE FROM ai_auto WHERE scope=?",(scope,))
    if hub.exists(db,"ai_threads"):
        db.execute("""DELETE FROM ai_threads WHERE scope=? AND (source='codex' OR ?)
                      AND (? IS NULL OR project=?)""",(scope,all_sources,project,project))
    if hub.exists(db,"ai_history"):
        db.execute("""DELETE FROM ai_history WHERE scope=? AND (source IN ('codex','review','joint_review') OR ?)
                      AND (? IS NULL OR EXISTS (SELECT 1 FROM json_each(projects) WHERE value=?))""",
                   (scope,all_sources,project,project))


def visible(db,scope):
    seen = set()
    return sample_review.visible(db,scope,seen) | sample_review.file_visible(db,scope,seen)


def summarize(rows):
    votes = defaultdict(list)
    samples = 0
    chats = set()
    growth = defaultdict(int)
    labelled = 0
    methods = set()
    for key,(_,days) in rows.items():
        if key[0] not in SOURCES:
            raise ValueError("Expected Codex-reviewed votes")
        indicators = defaultdict(set)
        awards = {}
        for labels in days.values():
            methods.add(key[0])
            samples += len(labels)
            chats.add(key)
            for group in labels:
                for indicator,direction in group:
                    if indicator in GROWTH_TAGS:
                        base,points,_ = GROWTH_TAGS[indicator]
                        awards[base] = max(points,awards.get(base,0))
                        continue
                    if direction not in indicators[indicator]:
                        indicators[indicator].add(direction)
                        votes[indicator].append(dict(chat=key,indicator=indicator,direction=direction))
        if indicators:
            labelled += 1
        # Count once per chat and indicator across all excerpts and days.
        for indicator,sides in indicators.items():
            if len(sides)==1:
                growth[indicator] += awards.get(indicator,1) if "支持" in sides else -1
    dimensions = {}
    performance = []
    covered = 0
    capacity = 0
    for name,dim in DIMENSIONS.items():
        metric = evaluate(name,[e for indicator in dim.indicators for e in votes[indicator]])
        counts = {k:d["n"] for k,d in metric["rows"].items() if d["n"]}
        counter = {k:d["no"]+d["mixed"] for k,d in metric["rows"].items() if d["no"] or d["mixed"]}
        # One observation on a second indicator only unlocks a provisional dimension.
        included = metric["index"] is not None and sum(n>=2 for n in counts.values())>=2
        if included:
            performance.append(metric["index"])
        clear = sum(min(COVERAGE_TARGET,r["yes"]+r["no"]) for r in metric["rows"].values())
        target = COVERAGE_TARGET*len(dim.indicators)
        covered += clear
        capacity += target
        dimensions[name] = dict(score=metric["index"],chats=metric["n"],counts=counts,
                                counter=counter,confidence=metric["level"],included=included,
                                growth=sum(growth[k] for k in dim.indicators),credibility=round(100*clear/target,1))
    score = round(fsum(performance)/len(performance),1) if performance else None
    return dict(score=score,formula=FORMULA,dimensions=dimensions,
                growth=sum(d["growth"] for d in dimensions.values()),labelled=labelled,
                credibility=round(100*covered/capacity,1),covered=covered,capacity=capacity,
                sample=samples,reviewed=len(chats),methods=sorted(methods))


def archive(db,scope,source,rows,stamp,*,summary=None):
    if not rows:
        return
    evidence = sorted((key,record) for key,record in rows.items() if record[1])
    if source not in SOURCES and source!="joint_review":
        raise ValueError("Expected Codex review")
    version = sample_review.VERSION
    digest = hub.key(version,json.dumps(evidence,sort_keys=True))
    previous = db.execute("""SELECT digest FROM ai_history WHERE scope=? AND source=?
                             ORDER BY seq DESC LIMIT 1""",(scope,source)).fetchone()
    if not previous or previous[0]!=digest:
        projects = sorted({project for _,(project,_) in evidence if project})
        db.execute("""INSERT INTO ai_history(scope,source,created,projects,digest,scores)
                      VALUES(?,?,?,?,?,?)""",(scope,source,stamp,json.dumps(projects),digest,
                                             json.dumps(summary if summary is not None else summarize(rows))))


def describe(current,previous=None):
    dims = current["dimensions"]
    old = previous["dimensions"] if previous and previous.get("methods")==current.get("methods") else {}
    changes = {k:round(dim["score"]-old[k]["score"],1) for k,dim in dims.items()
               if dim["score"] is not None and old.get(k,{}).get("score") is not None}
    # Changing coverage can move an average even if every shared dimension is flat.
    def included(metrics):
        return {k for k,d in metrics.items() if d.get("included",d["score"] is not None)}
    same_method = bool(old) and current.get("formula")==previous.get("formula")
    comparable = (same_method and current["score"] is not None and previous["score"] is not None
                  and included(dims)==included(old) and len(changes)==sum(d["score"] is not None for d in dims.values())
                  ==sum(d["score"] is not None for d in old.values()))
    delta = round(current["score"]-previous["score"],1) if comparable else None
    target = max(dims,key=lambda k:(dims[k]["score"] or 0,dims[k]["chats"]))
    if changes:
        target = min(changes,key=changes.get) if min(changes.values()) < 0 else max(changes,key=changes.get)
    observed = dims[target]
    if not observed["counts"]:
        note = "未找到足够明确的本人行为描述。下次可以记录自己采取的步骤和验证结果。"
    else:
        counts = observed["counts"]
        if changes:
            prior = old[target]["counts"]
            affected = {k:counts.get(k,0)-prior.get(k,0) for k in DIMENSIONS[target].indicators}
            indicator = max(affected,key=lambda k:abs(affected[k]))
            diff = changes[target]
            note = f"{target}的累计证据强度变化 {diff:+g} 分。" if diff else "可比维度的证据强度持平。"
            if affected[indicator]:
                note += f"提及「{indicator}」的会话从 {prior.get(indicator,0)} 个变为 {counts.get(indicator,0)} 个。"
            else:
                note += f'「{max(counts,key=counts.get)}」仍出现在 {max(counts.values())} 个会话中。'
        else:
            indicator = max(counts,key=counts.get)
            note = f'{target}的「{indicator}」出现在 {counts[indicator]} 个会话中。'
        if current["score"] is None:
            note += "能力表现需要至少 3 个会话，且同一维度至少 2 项指标各有 2 个会话。"
        note += TIPS[target]
    growth_delta = (current["growth"]-previous["growth"]
                    if same_method and "growth" in current and "growth" in previous else None)
    return dict(**current,delta=delta,growthDelta=growth_delta,changes=changes,analysis=note)


def timeline(db,scope,rows,stamp):
    """Read saved cumulative versions in local publication order, within the visible scope."""
    if not rows or not hub.exists(db,"ai_history"):
        return []
    until = datetime.fromisoformat(stamp).astimezone()
    projects = {project for project,_ in rows.values() if project}
    methods = {source for source,_ in rows}
    versions = []
    active = set()
    for source,created,included,raw in db.execute("""SELECT source,created,projects,scores
            FROM ai_history WHERE scope=? AND source IN ('review','file_review','joint_review')
            ORDER BY seq""",(scope,)):
        at = datetime.fromisoformat(created).astimezone()
        if at>until or not set(json.loads(included))<=projects:
            continue
        if source=="joint_review":
            if methods!=set(SOURCES):
                continue
        elif source in methods:
            active.add(source)
            # Publication also saves the combined result when both sources are present.
            if len(active)>1:
                continue
        else:
            continue
        scores = json.loads(raw)
        if not set(scores.get("methods",[]))<=methods:
            continue
        versions.append((at,scores))
    return sorted(versions,key=lambda v:v[0])


def period(rows,report,versions):
    """Carry the last cumulative score forward. Never score a slice of message dates."""
    start,end = report["start"],report["end"]
    upto = [(at,s) for at,s in versions if at.date().isoformat()<=end]
    earlier = [s for at,s in upto if at.date().isoformat()<start]
    updates = [(at,s) for at,s in upto if at.date().isoformat()>=start]
    last,current = upto[-1] if upto else (None,None)
    # Deleted, edited or excluded evidence can shrink the current authorized scope
    # without publishing a new score. Match the profile and never show stale votes.
    adjusted = False
    if not report["closed"]:
        live = summarize(rows)
        if current!=live:
            last,current,adjusted = None,live,True
    previous = None
    basis = ""
    if current is None:
        current = summarize({})
        note = "截至本期末尚无累计评分。之后的复核不会回填到本期。"
    elif adjusted:
        note = "按当前可见的累计复核记录展示，缺少同范围的历史版本。"
    elif not updates:
        note = "本期没有新评分，沿用期初的累计评分。"
    elif earlier:
        previous,basis = earlier[-1],"期初"
        note = f"本期更新 {len(updates)} 次。"
    elif len(updates)>1:
        previous,basis = updates[0][1],"本期首次"
        note = f"期初尚无评分，本期共保存 {len(updates)} 个版本。"
    else:
        note = "本期首次建立累计评分，暂无更早的记录可比较。"
    summary = describe(current,previous)
    old = previous and previous["score"]
    if previous is not None:
        if summary["delta"] is not None:
            diff = summary["delta"]
            movement = f'变化 {diff:+g} 分' if diff else "持平"
            endpoint = "期末" if report["closed"] else "当前"
            note += f'{basis} {old:g} 分 → {endpoint} {current["score"]:g} 分，{movement}。'
        else:
            note += "评分方法、来源或可计分维度不同，或证据不足，不比较总分。"
    if last:
        note += last.strftime(" 最近复核 %Y-%m-%d %H:%M。")
    if current["sample"]:
        pending = report["output"]["pending"]
        if pending and not report["closed"]:
            summary["analysis"] += f"本期还有 {pending} 项交付待验收。可先选一项，对照原要求复测并记下结果。"
    else:
        summary["analysis"] = ""
    return dict(**summary,previous=old,basis=basis,updates=len(updates),progress=note,
                model=sample_review.METHOD,updated=last.isoformat() if last else None,
                sources=["ChatGPT 文件" if s=="file_review" else "Codex 对话" for s in current["methods"]])


def archived(db,scope):
    """Existing pre-review model scores can be read as history, never as active votes."""
    if not hub.exists(db,"ai_history"):
        return []
    allowed = set()
    if not hub.policy(db,scope)["paused"] and hub.exists(db,"hub_projects"):
        allowed = {row[0] for row in db.execute(
            "SELECT project FROM hub_projects WHERE scope=? AND excluded=0",(scope,))}
    items = []
    for source,stamp,projects,raw in db.execute("""SELECT source,created,projects,scores FROM ai_history
            WHERE scope=? AND source IN ('codex','chatgpt') ORDER BY seq DESC""",(scope,)):
        if source=="codex" and (not allowed or not set(json.loads(projects))<=allowed):
            continue
        summary = json.loads(raw)
        items.append(dict(source=source,created=stamp,score=summary["score"],dimensions=summary["dimensions"]))
        if len(items)==50:
            break
    return items


def view(db,scope):
    rows = visible(db,scope)
    history = {}
    overall = None
    projects = {project for project,_ in rows.values() if project}
    for source,(key,label) in SOURCES.items():
        selected = {k:v for k,v in rows.items() if k[0]==source}
        if not selected:
            continue
        snapshots = []
        for stamp,included,raw in db.execute("""SELECT created,projects,scores FROM ai_history
                WHERE scope=? AND source=? ORDER BY seq DESC""",(scope,source)):
            if set(json.loads(included)).issubset(projects):
                snapshots.append(dict(created=stamp,**json.loads(raw)))
            if len(snapshots)==50:
                break
        current = summarize(selected)
        if len(selected)==len(rows):
            overall = current
        if not snapshots or any(snapshots[0].get(k)!=v for k,v in current.items()):
            snapshots.insert(0,dict(created=None,**current))
        history[key] = dict(label=label,items=snapshots)
    synced = not hub.policy(db,scope)["paused"] and hub.exists(db,"hub_messages") and bool(db.execute("""
        SELECT 1 FROM hub_messages JOIN hub_threads USING(scope,thread)
        JOIN hub_projects USING(scope,project) WHERE scope=? AND excluded=0 LIMIT 1""",(scope,)).fetchone())
    return dict(enabled=True,model=sample_review.METHOD,history=history,synced=synced,
                archived=archived(db,scope),current=describe(overall or summarize(rows)) if rows else None)


def execute(store,cmd,*,include_readiness=False):
    if cmd.action!="view":
        raise ValueError("Read-only score API")
    if not store.path.is_file() or not store.path.stat().st_size:
        return dict(enabled=False)
    with store.tx(readonly=True) as db:
        if not store.settings(db)["enabled"]:
            return dict(enabled=False)
        state = view(db,store.scope)
        if include_readiness:
            state["review"] = sample_review.readiness(store,db)
        return state
