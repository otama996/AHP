"""Evidence-bound behavioral anchors, independent of frequency scores."""
from collections import Counter, defaultdict
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VERSION = "anchors-1.0"
MIN_CHATS = 3
Context = Literal["数据分析", "软件开发", "游戏设计", "视觉设计", "产品设计", "故事创作",
                  "工程设计", "财务规划", "服务使用", "其他"]
Action = Literal["提出检验", "明确约束", "修正方案", "解释机制", "比较选择", "核对结果", "其他"]
Feature = Literal["条件", "机制", "边界", "检验", "提出方案", "亲自执行", "本人复核",
                  "主张", "依据", "推理连接", "适用限制"]


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    context: Context
    action: Action
    facts: list[Feature] = Field(max_length=11)

    @model_validator(mode="after")
    def coherent(self):
        facts = set(self.facts)
        if len(facts) != len(self.facts):
            raise ValueError("Duplicate fact")
        if "推理连接" in facts and not {"主张", "依据"} <= facts:
            raise ValueError("Missing premise or claim")
        return self


GUIDE = (
    "每条引文填写 mark，无法判断时用 null。context 为使用场景，action 为主要动作，"
    "facts 只列同一条引文直接支持的事实。条件是具体约束，机制是输入与结果间的规则，"
    "边界是例外或分支，检验是明确的核对方法。提出方案必须给出具体办法；"
    "亲自执行和本人复核必须有本人已经操作或自行检查结果的明确陈述，要求助手执行不算。"
    "主张必须有明确立场，依据是给出的理由，推理连接须解释为何依据支持主张，"
    "适用限制须明确结论成立的范围。问题、转述和粘贴内容不能当作本人论证。"
    "后两阶段必须原样保留 mark。"
)

SCALES = {
    "行为复杂度": ["具体约束或规则", "机制与条件相连", "还交代边界或检验"],
    "独立解决问题": ["明确提出办法", "另有本人执行记录", "还有本人复核结果"],
    "论证完整性": ["明确主张", "主张附有依据", "解释依据如何支持主张", "说明结论适用范围"],
}


def levels(facts):
    f = set(facts)
    complexity = int(bool(f & {"条件", "机制"}))
    if {"条件", "机制"} <= f:
        complexity = 2 + int(bool(f & {"边界", "检验"}))

    def chain(*keys):
        return next((i for i,k in enumerate(keys) if k not in f), len(keys))

    return (complexity, chain("提出方案", "亲自执行", "本人复核"),
            chain("主张", "依据", "推理连接", "适用限制"))


def key(quote):
    return sha256(quote.encode()).hexdigest()


def collection_id(report):
    tokens = sorted({key(e["quote"]) for m in report["dimensions"].values() for e in m["evidence"]})
    return key("".join(tokens))


def cross_cases(cases):
    # Within each action require separate conversations AND different contexts.
    grouped = defaultdict(list)
    for i, c in enumerate(cases):
        if c["action"] != "其他" and c["context"] != "其他":
            grouped[c["action"]].append(i)
    out = []
    for action, refs in grouped.items():
        chats = {cases[i]["chat"] for i in refs}
        contexts = {cases[i]["context"] for i in refs}
        if len(chats) < 2 or len(contexts) < 2:
            continue
        counts = Counter()
        for context in contexts:
            owners = {cases[i]["chat"] for i in refs if cases[i]["context"] == context}
            if len(owners) == 1:
                counts[next(iter(owners))] += 1
        lost = sum(len(chats) < 3 or len(contexts)-counts[chat] < 2 for chat in chats)
        out.append(dict(action=action, chats=len(chats), contexts=sorted(contexts),
                        repeatable=len(chats) >= MIN_CHATS and lost == 0,
                        lost=lost, refs=refs))
    return sorted(out, key=lambda x:(x["lost"]>0,-len(x["contexts"]),-x["chats"],x["action"]))


def assess(report, annotations=None):
    # Only exact quotes qualify. Duplicated excerpts must not turn into new contexts.
    seen, ambiguous, all_quotes = {}, set(), set()
    owners = {}
    annotations = (annotations or {}).get(collection_id(report), {})
    for metric in report["dimensions"].values():
        for e in metric["evidence"]:
            token = key(e["quote"])
            all_quotes.add(token)
            if owners.setdefault(token, e["chat"]) != e["chat"]:
                ambiguous.add(token)
            data = e.get("mark")
            if data is None and annotations:
                data = annotations.get(token)
            if data is None:
                continue
            mark = Mark.model_validate(data).model_dump()
            mark["facts"].sort()
            if token in seen:
                if seen[token]["mark"] != mark or seen[token]["chat"] != e["chat"]:
                    ambiguous.add(token)
                continue
            seen[token] = dict(mark=mark, chat=e["chat"], item=e["item"], quote=e["quote"],
                               start=e["start"], end=e["end"], revision=e["revision"])
    cases = []
    for token, row in seen.items():
        if token not in ambiguous:
            cases.append({**row.pop("mark"), **row})
    scales = []
    for axis, (name, anchors) in enumerate(SCALES.items()):
        best = {}
        for i,c in enumerate(cases):
            stage = levels(c["facts"])[axis]
            if stage and stage > best.get(c["chat"], (0,))[0]:
                best[c["chat"]] = (stage, i)
        bins = [[idx for stage,idx in best.values() if stage == level]
                for level in range(1,len(anchors)+1)]
        cumulative = [sum(len(b) for b in bins[i:]) for i in range(len(bins))]
        repeat = [max((i for i,n in enumerate(cumulative,1) if n>=threshold),default=None)
                  for threshold in (2,3,4)]
        scales.append(dict(name=name, anchors=anchors, bins=bins, total=len(best),
                           cumulative=cumulative, repeated=repeat))
    cross = cross_cases(cases)
    checks = []
    for cutoff in (2,3,4):
        candidates = [x for x in cross if x["chats"] >= cutoff]
        checks.append(dict(minimum=cutoff, candidates=len(candidates),
                           fragile=sum(x["lost"] > 0 for x in candidates)))
    report["behavior"] = dict(version=VERSION, minimum=MIN_CHATS, cases=cases, scales=scales, cross=cross, checks=checks,
                              unique=len(all_quotes), ambiguous=len(ambiguous),
                              chats=len({c["chat"] for c in cases}))
    return report

