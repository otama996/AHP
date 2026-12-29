"""Replay the opt-in ledger. This module never reads or writes a portrait."""
import json
from datetime import datetime, timedelta

from assessment_bank import ADVICE, FORMS, PRE, REVIEWS, SKILLS
from training import LESSON, STEPS

VERSION = "reasoning-growth-v1"
GAPS = (1, 7, 30)
LABELS = {PRE: "训练前测", LESSON: "指导练习",
          **{code: f"复测 {i}" for i, code in enumerate(REVIEWS, 1)}}


def instant(value):
    when = datetime.fromisoformat(value)
    if when.tzinfo is None:
        raise ValueError("Expected an absolute time")
    return when


def question(code, events):
    items = FORMS[code]
    i = sum(e["action"] == "answer" for e in events)
    if i == len(items):
        return None
    item = items[i]
    return dict(index=i, total=len(items), title=SKILLS[i], prompt=item.prompt,
                options=item.options)


def answer(code, events, value):
    q = question(code, events)
    if not q or value not in ("0", "1", "2"):
        raise ValueError("Invalid assessment answer")
    i = q["index"]
    # Keep correctness and keys out of all pending assessment responses.
    return dict(index=i, choice=q["options"][int(value)], rubric=VERSION), i+1 == q["total"]


def first_events(tasks):
    records = {}
    for task in tasks:
        outcomes = {o["rev"]: o for o in task["outcomes"]}
        for e in task["events"]:
            if e["action"] not in ("answer", "hint"):
                continue
            v = json.loads(e["payload"])
            i = v["index"]
            if type(i) is not int or not 0 <= i < len(SKILLS):
                raise ValueError("Unexpected question")
            if e["action"] == "answer":
                o = outcomes[e["rev"]]
                if o["kind"] != task["source"] or o["evidence"] != v["choice"]:
                    raise ValueError("Evidence mismatch")
            records.setdefault(i, (task["id"], e, v))
    return records


def point(code, tasks):
    records = first_events(tasks)
    evidence = []
    for i, skill in enumerate(SKILLS):
        task_id, event, payload = records[i]
        if code == LESSON:
            _, prompt, options, key, _, explanation = STEPS[i]
        else:
            if payload["rubric"] != VERSION or event["action"] != "answer":
                raise ValueError("Unexpected rubric")
            prompt, options, key, explanation = FORMS[code][i]
        hinted = event["action"] == "hint"
        value = payload["value"]
        if not hinted and (value not in ("0", "1", "2") or options[int(value)] != payload["choice"]):
            raise ValueError("Invalid selection")
        evidence.append(dict(task=task_id, rev=event["rev"], at=event["at"], origin=event["origin"],
                             skill=skill, prompt=prompt, choice=payload["choice"], expected=options[key],
                             explanation=explanation, passed=not hinted and value == str(key)))
    passed = sum(e["passed"] for e in evidence)
    return dict(code=code, label=LABELS[code], at=tasks[-1]["events"][-1]["at"],
                score=passed*20, first=passed, transfer=evidence[-1]["passed"], evidence=evidence)


def summarize(tasks, timestamp):
    """Compute only complete, version-compatible observations in this scope."""
    by_code = {code: [] for code in LABELS}
    for task in reversed(tasks):  # newest first on input
        if task["source"] in by_code and task["state"] != "skipped":
            by_code[task["source"]].append(task)
    pre = by_code[PRE]
    practice = by_code[LESSON]
    points = []
    result = dict(version=VERSION, points=points, practice=None, next=None, delta=None,
                  skills=[], previousDelta=None,
                  completed=0, hasBaseline=False, advice=None, prePending=False)
    if pre:
        if pre[0]["state"] == "done":
            points.append(point(PRE, pre))
            result["hasBaseline"] = True
        elif pre[0]["state"] != "cancelled":
            result["prePending"] = True
    elif not any(t["events"][0]["action"] == "accept" for t in practice):
        result["next"] = dict(code=PRE, label=LABELS[PRE], ready=True, due=None)
    if practice and practice[-1]["state"] == "done":
        result["practice"] = prior = point(LESSON, practice)
        for code, days in zip(REVIEWS, GAPS, strict=True):
            due = instant(prior["at"]) + timedelta(days=days)
            review = by_code[code]
            if not review:
                result["next"] = dict(code=code, label=LABELS[code], due=due.isoformat(),
                                      ready=instant(timestamp) >= due)
                break
            if len(review) != 1 or instant(review[0]["created"]) < due:
                raise ValueError("Out-of-sequence assessment")
            if review[0]["state"] != "done":
                break
            prior = point(code, review)
            if instant(prior["at"]) < instant(review[0]["created"]):
                raise ValueError("Non-monotonic completion")
            points.append(prior)
            result["completed"] += 1
    if points:
        for i, skill in enumerate(SKILLS):
            series = [p["evidence"][i]["passed"] for p in points]
            result["skills"].append(dict(skill=skill, series=series,
                                         reviewPasses=sum(series[-result["completed"]:]) if result["completed"] else 0))
    if len(points) >= 2:
        result["delta"] = points[-1]["score"] - points[0]["score"]
        result["previousDelta"] = points[-1]["score"] - points[-2]["score"]
    focus = points[-1] if result["completed"] else result["practice"] or (points[0] if points else None)
    if focus:
        misses = [i for i, e in enumerate(focus["evidence"]) if not e["passed"]]
        if misses:
            # Prioritize repeated misses, then transfer, then the earliest prerequisite.
            def priority(index):
                failures = sum(not p["evidence"][index]["passed"] for p in points)
                return failures, index == len(SKILLS)-1
            i = max(misses, key=priority)
            result["advice"] = dict(source=focus["label"], skill=SKILLS[i], text=ADVICE[i])
        else:
            result["advice"] = dict(source=focus["label"], skill="自主应用",
                text="选一个真实任务，先写下预测、对照和可能推翻结论的结果，再动手验证。")
    return result
