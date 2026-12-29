"""Derive round-local facts from the ordered draft events. No timestamps or transcript input."""

# Each item is addressed by the one-based step shown in the draft timeline.
MARKS = ("compare", "pause", "resume", "tested", "deliver", "verify", "accept")


def current(log):
    number, start, marks = 1, 1, {}
    for step, item in enumerate(log, 1):
        event = item["event"]
        if event == "change":
            number, start, marks = number + 1, step, {}
        elif event in MARKS:
            marks[event] = step
    return dict(round=number, start=start, last=len(log), marks=marks)


# Keep v1 wording stable. Persist only the variant and the two source positions.
CHECKED = {
    "fix": "附上触发原问题的输入和预期结果，方便本人复查相邻边界。",
    "build": "从自测用例里挑一条关键路径，写出用户可以独立核对的输入和预期结果。",
    "compare": "给出一个可能改变排序的输入，方便本人复核两个方案的差异。",
    "review": "选一项影响结论的检查，附上原始依据和独立复查步骤。",
    "write": "选一处已检查的关键表述，附上对应原始依据，方便本人复核。",
}
# Key -> triggering event, source event, public action.
VARIANTS = {
    "checked": ("deliver", "tested", None),
    "contrast": ("deliver", "compare", "把两种解释的不同预测放在同一个例子里，标出哪项结果能改变判断。"),
    "retested": ("deliver", "tested", "把本轮修改前后的结果并排放在一起，再留一个未改动场景供本人核对。"),
    "revised": ("deliver", "change", "列出本轮修订要复查的一项变化和一项应保持不变的结果。"),
    "restart": ("resume", "tested", "从暂停前最近一次检查接起，先复现那一步，再继续修改。"),
    "reason": ("resume", "compare", "接回暂停前的两种解释，只做一个能区分它们的检查。"),
    "feedback": ("change", "verify", "用刚才本人核验时的输入重现差异，修订后先复查同一个例子。"),
    "repeat": ("change", "change", "先固定一个最小复现例子和通过条件，核对这一处后再扩大修改范围。"),
}


def choose(log, event):
    """Inspect the prefix immediately before this trigger, never a later revision."""
    if event not in ("deliver", "resume", "change") or not log:
        return None
    facts = current(log)
    marks = facts["marks"]
    checked, compared = marks.get("tested", 0), marks.get("compare", 0)
    revised = facts["round"] > 1
    code = None
    if event == "deliver":
        if compared > checked:
            code = "contrast"
        elif checked:
            code = "retested" if revised else "checked"
        elif revised:
            code = "revised"
    elif event == "resume" and max(checked, compared) > marks.get("resume", 0):
        code = "restart" if checked > compared else "reason"
    elif event == "change":
        code = "feedback" if "verify" in marks else "repeat" if revised else None
    if not code:
        return None
    source = VARIANTS[code][1]
    return [code, facts["start"] if source == "change" else marks[source], len(log)+1]


def action(cue, kind):
    code = cue[0]
    return VARIANTS[code][2] or CHECKED[kind]


def explain(cue, event, label):
    code, origin, trigger = cue
    expected, source, _ = VARIANTS[code]
    if expected != event or not 1 <= origin < trigger <= 200:
        raise ValueError("Invalid advice evidence")
    return dict(origin=origin, source=label(source), trigger=trigger, event=label(event))
