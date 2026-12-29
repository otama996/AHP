"""Outcome-bound, local feedback. Never read the transcript or free-text evidence."""
from collections import defaultdict, deque
from datetime import datetime
from itertools import groupby
import json

import companion
import global_access
import long_term
from partner import locked
from transfer import REAL


def fresh_allowed(db, scope, cmd):
    """Evaluate the route while it still exists, before a confirmed draft is removed."""
    if cmd.action not in ("finish", "companion_confirm") or not cmd.nonce:
        return False
    if db.execute("SELECT 1 FROM events WHERE scope=? AND nonce=?", (scope, cmd.nonce)).fetchone():
        return False
    if cmd.action == "finish":
        # Adopted tasks can only be revisited with provenance retained under M16.
        if long_term.policy(db, scope)["enabled"]:
            return True  # project() still requires the current, visible M16 evidence.
        return bool(db.execute("SELECT 1 FROM events WHERE scope=? AND task=? AND rev=1 AND origin='app'",
                               (scope, cmd.task)).fetchone())
    if not global_access.exists(db, "hub_routes"):
        return True
    route = db.execute("""SELECT excluded FROM hub_routes LEFT JOIN hub_projects USING(scope,project)
                          WHERE scope=? AND draft=?""", (scope, cmd.task)).fetchone()
    return not route or (route[0] == 0 and not global_access.policy(db, scope)["paused"])


def timeline(events):
    """Validate the draft log against the ledger before attributing any step."""
    if events[0]["origin"] != "codex":
        if any(e["origin"] != "app" for e in events):
            raise ValueError
        return None, []
    data = json.loads(events[0]["payload"])
    kind, steps = data["kind"], data["timeline"]
    if kind not in companion.KINDS or not steps or steps[0]["event"] != "request":
        raise ValueError
    state = previous = prior_event = None
    transitions = []
    for item in steps:
        before, state_after, actor, _, action, _ = companion.STEPS[item["event"]]
        datetime.fromisoformat(item["at"])
        if (before != state or item["actor"] != actor or (previous and previous > item["at"])
                or prior_event == item["event"]):
            raise ValueError
        if action:
            transitions.append((action, item["at"]))
        state, previous, prior_event = state_after, item["at"], item["event"]
    actual = [(e["action"], e["at"]) for e in events[:len(transitions)] if e["origin"] == "codex"]
    if (transitions != actual or previous > events[len(actual)]["at"]
            or any(e["origin"] != "app" for e in events[len(actual):])):
        raise ValueError
    return kind, steps


def next_action(r):
    last = r["rounds"][-1]
    if r["redos"] and last["verified"] == []:
        return "verify", "修订后再核验", "用上次失败的输入检查最终版本，再验证一项应保持不变的行为。"
    if r["redos"]:
        return "redo", "减少下一轮返工", long_term.REVIEW.get(r["kind"], ("", long_term.TOPICS["redo"][2]))[1]
    if r["compare"] == [] and r["kind"] == "fix":
        return "compare", "先比较两种解释", "先写下两个可能原因和各自的预测，选一个能让预测不同的例子，再决定怎么改。"
    if r["compare"] == [] and r["kind"] == "compare":
        return "compare", "先确定比较条件", "让两个方案接受同一项检验，再找一个可能改变选择的条件。"
    if any(s["interruptions"] for s in r["timers"]):
        return "interrupt", "缩短下一段工作", "把下一段计时限定为一个可核对的小结果。离开前写下回来后要做的第一步。"
    if last["verified"] == []:
        return "verify", "独立核对一次", "亲自复现最重要的一项结果，记录预期和实际差异，再决定是否验收。"
    if last["verified"]:
        return "verify", "保留最终核验", "把这次亲自检查的条件留作下一次回归检查。"
    return "redo", "保持验收条件清晰", "把这次通过的条件写成一个具体例子，下次同类交付时继续核对。"


def analyze(task, allowed, sessions, stamp):
    events = task["events"]
    if (task["source"] not in REAL or task["state"] != "done" or not events or len(events) != task["rev"]
            or events[-1]["origin"] != "app" or events[-1]["action"] != "finish"
            or events[-1]["at"] > stamp):
        return None
    outcomes = {(o["rev"], o["result"], o["kind"]) for o in task["outcomes"]}
    if (task["rev"], "finish", "self_report") not in outcomes:
        return None
    kind, steps = timeline(events)
    rounds = []
    previous = ""
    for i, e in enumerate(events, 1):
        datetime.fromisoformat(e["at"])
        if e["rev"] != i or e["at"] < previous:
            return None
        previous = e["at"]
        if e["action"] == "submit":
            if rounds and not rounds[-1]["change"]:
                return None
            observed = e["origin"] == "codex"
            rounds.append(dict(rev=i, change=None, tested=[] if observed else None,
                               verified=[] if observed and "verify" in allowed else None))
        elif e["action"] == "revise":
            source = "confirmed_context" if e["origin"] == "codex" else "self_report"
            if not rounds or rounds[-1]["change"] or (i, "revise", source) not in outcomes:
                return None
            rounds[-1]["change"] = i
    if not rounds or rounds[-1]["change"]:
        return None
    compared = [] if steps and "compare" in allowed else None
    delivered, tests = 0, []
    for pos, item in enumerate(steps, 1):
        event = item["event"]
        if event == "tested":
            tests.append(pos)
        elif event == "deliver":
            rounds[delivered]["tested"] = tests
            delivered, tests = delivered + 1, []
        elif event == "verify" and "verify" in allowed:
            rounds[delivered-1]["verified"].append(pos)
        elif event == "compare" and compared is not None and not delivered:
            compared.append(pos)
    if not delivered and not compared:
        compared = None  # The draft was adopted before its first delivery.
    r = dict(task=task["id"], ended=events[-1]["at"], kind=kind, rounds=rounds,
             redos=len(rounds)-1, compare=compared, timers=sessions)
    topic, title, tip = next_action(r)
    return dict(**r, topic=topic, title=title, tip=tip, follow=[])


def observed(r, topic):
    if topic == "verify":
        value = r["rounds"][-1]["verified"]
    elif topic == "compare":
        value = r["compare"]
    elif topic == "interrupt":
        return any(s["interruptions"] for s in r["timers"]) if r["timers"] else None
    else:
        return bool(r["redos"])
    return None if value is None else bool(value)


def follow(records, links):
    # Strictly later approvals only. Equal timestamps must not establish order.
    pending = defaultdict(lambda: deque(maxlen=3))
    for _, group in groupby(records, key=lambda r: r["ended"]):
        batch = [r for r in group if r["kind"] and r["task"] in links]
        for r in batch:
            r["follow"] = list(pending[links[r["task"]], r["kind"], r["topic"]])
        for r in batch:
            for key in ("compare", "verify", "redo", "interrupt"):
                value = observed(r, key)
                if value is not None:
                    pending[links[r["task"]], r["kind"], key].appendleft(
                        dict(task=r["task"], ended=r["ended"], hit=value))


def collect(db, scope, state, sessions, stamp, fresh=None, *, all_periods=False):
    memory = state["memory"]
    if locked(state["tasks"]) or (not memory["enabled"] and not fresh):
        return []
    allowed, timer_refs, timers = defaultdict(set), set(), defaultdict(list)
    ignored, cutoffs = set(), {}
    if memory["enabled"]:
        for card in memory["cards"]:
            for ref in card["refs"]:
                if ref["task"] and (all_periods or not ref["period"]) and not ref["ignored"]:
                    allowed[ref["task"]].add(card["key"])
                    if card["key"] == "interrupt":
                        timer_refs.add(ref["ref"])
    else:
        # Even a one-time receipt must respect previous exclusions after M16 is closed.
        if memory["tag"]:
            cutoffs = long_term.policy(db, scope)["cutoffs"]
            ignored = set(map(tuple, db.execute("SELECT topic,ref FROM memory_ignored WHERE scope=?", (scope,))))
        for topic in ("redo", "verify", "compare"):
            if stamp > cutoffs.get(topic, "") and (topic, long_term.reference(scope, topic, fresh)) not in ignored:
                allowed[fresh].add(topic)
    for s in sessions or ():
        if (s["task"] not in allowed or s["reason"] in ("disable","assessment")
                or s["elapsed"] <= 0 or s["ended"] > stamp):
            continue
        token = f'{s["seq"]}/{s["started"]}'
        ref = long_term.reference(scope, "interrupt", token)
        if (memory["enabled"] and ref not in timer_refs or ("interrupt", ref) in ignored
                or s["ended"] <= cutoffs.get("interrupt", "")):
            continue
        timers[s["task"]].append(dict(seq=s["seq"],seconds=int(s["elapsed"]),
                                      interruptions=s["interruptions"],returns=len(s["returns"])))
    records = []
    for task in state["tasks"]:
        tid = task["id"]
        # The delivery sequence necessarily reveals rework. Never rebuild it after exclusion.
        if "redo" not in allowed.get(tid, ()):
            continue
        try:
            item = analyze(task, allowed[tid], timers[tid], stamp)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError):
            continue
        if item:
            records.append(item)
    records.sort(key=lambda r: r["ended"], reverse=True)
    return records


def project(db, scope, state, sessions, stamp, fresh=None):
    records = collect(db, scope, state, sessions, stamp, fresh)
    if not records:
        return
    if state["memory"]["enabled"]:
        links = dict(db.execute("SELECT task,project FROM memory_links WHERE scope=?", (scope,)))
        follow(records, links)
        state["workReviews"] = records
    if fresh:
        receipt = next((r for r in records if r["task"] == fresh), None)
        if receipt:
            state["receipt"] = receipt
