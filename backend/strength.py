"""Descriptive recurrence of supporting evidence. No population calibration."""
from collections import defaultdict

from dimensions import DIMENSIONS

VERSION = "recurrence-2.0"
DISCOUNT = 2


def _value(parts):
    if not parts:
        return None
    return round(100 * sum(parts) / len(parts), 1)


def evaluate(name, evidence):
    # One vote per conversation and indicator, even with overlapping quotations.
    bins = {key: defaultdict(set) for key in DIMENSIONS[name].indicators}
    for e in evidence:
        direction = e["direction"]
        if direction not in ("支持", "反例") or e["indicator"] not in bins:
            raise ValueError("Unexpected vote")
        bins[e["indicator"]][e["chat"]].add(direction)
    chats = set()
    rows = {}
    for key, votes in bins.items():
        chats.update(votes)
        positive = sum(v == {"支持"} for v in votes.values())
        negative = sum(v == {"反例"} for v in votes.values())
        mixed = len(votes) - positive - negative
        rows[key] = dict(n=len(votes), yes=positive, no=negative, mixed=mixed)
    n = len(chats)
    covered = sum(bool(v) for v in bins.values())

    def estimate(skip=None):
        parts = []
        for k, votes in bins.items():
            if not votes:
                continue
            r = rows[k]
            weight = r["yes"] + .5*r["mixed"]
            excluded = votes.get(skip)
            count = r["n"]
            if excluded:
                count -= 1
                weight -= 0.5 if len(excluded) == 2 else float("支持" in excluded)
            if count:
                parts.append(weight / (count + DISCOUNT))
        if n - int(skip is not None) < 3 or len(parts) < 2:
            return None
        return _value(parts)

    index = estimate()
    samples = [estimate(chat) for chat in chats] if index is not None else []
    valid = [v for v in samples if v is not None]
    # Report the actual range, never call a leave-one-out check a confidence interval.
    risk = dict(low=min(valid, default=None), high=max(valid, default=None),
                lost=len(samples)-len(valid))
    for key, votes in bins.items():
        r = rows[key]
        r["points"] = _value([(r["yes"]+.5*r["mixed"])/(len(votes)+DISCOUNT)]) if votes else None
    counts = [x["n"] for x in rows.values() if x["n"]]
    level = "不足"
    if index is not None:
        level = "低"
        disagreements = sum(x["mixed"] for x in rows.values())
        if n >= 6 and covered*2 >= len(rows) and disagreements*4 <= sum(counts) and not risk["lost"]:
            level = "中"
            if n >= 12 and min(counts) >= 3 and covered == len(rows) and disagreements*10 <= sum(counts):
                level = "高"
    return dict(index=index, n=n, covered=covered, level=level, rows=rows, sensitivity=risk)


def enrich(report):
    for name, metric in report["dimensions"].items():
        metric["strength"] = evaluate(name, metric["evidence"])
    report["method"] = VERSION
    return report

