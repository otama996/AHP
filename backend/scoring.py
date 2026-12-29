"""Deterministic, sample-bound evidence support. No psychometric interpretation."""
from collections import defaultdict
from hashlib import sha256

from dimensions import DIMENSIONS

RUBRIC = "support-1.0"


def score(findings, lookup):
    evidence = {name:{} for name in DIMENSIONS}
    for item in findings:
        name = item["dimension"]
        indicator = item["indicator"]
        direction = item["direction"]
        if indicator not in DIMENSIONS[name].indicators or direction not in ("支持", "反例"):
            raise ValueError("Invalid classification")
        for ref in item["evidence"]:
            src, offset = lookup[ref["id"]]
            quote = ref["quote"]
            if not quote.strip() or "█" in quote:
                raise ValueError("Invalid evidence")
            start = src.text.index(quote, offset, offset + 3000)
            end = start + len(quote)
            key = (indicator,direction,src.conversation,src.message,src.revision,start,end)
            evidence[name][key] = dict(indicator=indicator,direction=direction,
                conversation=src.conversation,message=src.message,revision=src.revision,
                start=start,end=end,quote=quote,digest=sha256(src.text.encode()).hexdigest())
            if ref.get("domains"):
                evidence[name][key]["domains"] = ref["domains"]
            if ref.get("mark"):
                evidence[name][key]["mark"] = ref["mark"]
            if ref.get("preference"):
                evidence[name][key]["preference"] = ref["preference"]

    output = {}
    for name, dimension in DIMENSIONS.items():
        refs = list(evidence[name].values())
        votes = defaultdict(set)
        for ref in refs:
            votes[ref["conversation"],ref["indicator"]].add(ref["direction"])
        by_conversation = defaultdict(list)
        for (cid, _), directions in votes.items():
            by_conversation[cid].append(0.5 if len(directions)>1 else float("支持" in directions))
        n = len(by_conversation)
        covered = len({indicator for _,indicator in votes})
        conflicts = sum(len(v)>1 for v in votes.values())
        enough = n >= 3 and covered >= 2
        value = None
        confidence = "不足"
        if enough:
            value = round(100 * sum(sum(v)/len(v) for v in by_conversation.values()) / n, 1)
            confidence = "低"
            if n >= 6 and covered*2 >= len(dimension.indicators) and conflicts*4 <= len(votes):
                confidence = "中"
            if n >= 12 and covered == len(dimension.indicators) and conflicts*10 <= len(votes):
                confidence = "高"
        output[name] = dict(score=value,confidence=confidence,conversations=n,
                            covered=covered,indicators=len(dimension.indicators),
                            conflicts=conflicts,evidence=refs)
    return output
