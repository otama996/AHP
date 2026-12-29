"""Read-only synthesis of validated observations. Nothing here changes a score."""
from collections import defaultdict
from hashlib import sha256

from behavior import cross_cases
from followup import clarifications

VERSION = "portrait-4.0"
HEADINGS = {
    "明确约束": "你常把需求说成具体条件",
    "提出检验": "你会主动提出检查办法",
    "修正方案": "你会提出替代做法",
    "解释机制": "你会说明规则怎样运作",
    "比较选择": "你会把备选方案放在一起比较",
    "核对结果": "你会核对实际结果",
}
SECOND = {
    "明确约束": "把范围说清楚",
    "提出检验": "也会指定如何检验",
    "修正方案": "也会修改原方案",
    "解释机制": "也会解释背后的机制",
    "比较选择": "也会比较不同选项",
    "核对结果": "也会核对实际结果",
}


def knowledge(refs):
    grouped = defaultdict(list)
    for i,e in enumerate(refs):
        domains = e.get("domains", [])
        # Old annotation files split the one multi-word label on whitespace.
        if len(domains)==3 and domains[-2:]==["生成式", "AI"]:
            domains = [domains[0],"生成式 AI"]
            e["domains"] = domains
        for domain in dict.fromkeys(domains):
            grouped[domain].append(i)
    rows = []
    for name, indices in grouped.items():
        counts = {}
        for indicator in ("知识广度", "知识深度", "跨领域关联"):
            counts[indicator] = len({refs[i]["chat"] for i in indices
                                     if refs[i]["indicator"]==indicator})
        rows.append(dict(name=name, refs=indices, counts=counts,
                         chats=len({refs[i]["chat"] for i in indices})))
    return sorted(rows, key=lambda r:(-r["chats"],-sum(r["counts"].values()),r["name"]))


def scene_check(row,cases):
    by_context=defaultdict(set)
    for i in row["refs"]:
        by_context[cases[i]["context"]].add(cases[i]["chat"])
    peak=max(map(len,by_context.values()))
    # Ties are all checked. Show the least favourable deletion first.
    checks=[]
    for context,chats in by_context.items():
        if len(chats)!=peak:
            continue
        rest=[cases[i] for i in row["refs"] if cases[i]["context"]!=context]
        n=len({c["chat"] for c in rest})
        repeat=any(x["repeatable"] for x in cross_cases(rest))
        checks.append(dict(context=context,peak=peak,remaining=n,repeatable=repeat))
    return sorted(checks,key=lambda c:(c["repeatable"],c["remaining"],c["context"]))


def plan(topic, actions, independence, reasoning):
    weeks=[]
    def add(title, task, check):
        triggers=["开始下一项任务时","准备选定方案时","收到第一版结果时","准备交付或复用时"]
        weeks.append(dict(title=title,trigger=triggers[len(weeks)],task=task,check=check))
    if "明确约束" in actions:
        add("先定验收条件",f"从{topic}中挑一个小任务。开始前，分别写下一个要达到的结果和一个不能出现的情况。",
            "两条都能通过观察判断是否满足。")
    else:
        add("缩小任务范围",f"把{topic}中的一个宽泛目标改写成具体的输入、操作和输出。","另一个人能按这三项复述任务。")
    if reasoning and reasoning["cumulative"][0] > reasoning["cumulative"][2]:
        add("补上推理过程","找出一条最近的决定，用自己的话写出依据、依据如何支持决定，以及什么情况会让你改变决定。",
            "写出一条能推翻当前判断的观察。")
    else:
        add("比较备选方案","选两个可行方案，用同一项标准比较它们的代价和结果。","留下一条有依据的取舍理由。")
    if independence and independence["cumulative"][2]:
        add("独立复现一次","换一组输入，先写下预测，再自己重做一次，检查原方法何时失效。",
            "记录一组预测与实测差异，并解释原因。")
    else:
        add("保留一次亲自验证的记录","选一个自己能操作的步骤，写明你的办法、实际操作和复测结果。单独标出交给助手的部分。",
            "同一条记录能回答谁提出、谁执行、谁检查。")
    if "修正方案" in actions:
        add("复查修改是否有效","保留原版和改版，在相同条件下执行第一周的两项检查，对照结果再决定保留哪版。",
            "记录两版结果和一条保留或回退的理由。")
    else:
        add("换一个场景复用","换到另一个领域，重复第一周的检查方法，并记下哪些条件需要调整。",
            "写出一项可迁移的做法和一项不能照搬的条件。")
    return weeks


def synthesize(report):
    behavior=report["behavior"]
    cases=behavior["cases"]
    dimensions=report["dimensions"]
    refs=dimensions["知识结构"]["evidence"]
    topics=knowledge(refs)
    counter={e["quote"] for m in dimensions.values() for e in m["evidence"] if e["direction"]=="反例"}
    # Re-evaluate stability after excluding any quote with a negative classification.
    eligible=[i for i,c in enumerate(cases) if c["quote"] not in counter]
    recurring=[]
    for row in cross_cases([cases[i] for i in eligible]):
        if row["repeatable"]:
            row["refs"]=[eligible[i] for i in row["refs"]]
            row["checks"]=scene_check(row,cases)
            recurring.append(row)
    recurring.sort(key=lambda p:(-p["chats"],-len(p["contexts"]),p["action"]))
    actions={r["action"]:r for r in recurring}
    headline="还需要更多跨场景证据"
    groups={}
    if recurring:
        headline=HEADINGS[recurring[0]["action"]]
        if len(recurring)>1:
            headline+="，"+SECOND[recurring[1]["action"]]
            for row in recurring[:2]:
                for i in row["refs"]:
                    groups.setdefault(cases[i]["chat"],{}).setdefault(row["action"], i)
    pairs=[list(pair.values()) for pair in groups.values() if len(pair)==2]
    scales={s["name"]:s for s in behavior["scales"]}
    independence=scales.get("独立解决问题")
    reasoning=scales.get("论证完整性")
    gaps=[]
    if independence:
        proposed, tried, checked=independence["cumulative"]
        if proposed>checked:
            gaps.append(dict(title="提出方案后，谁完成了验证？",
                detail=f"{proposed} 个会话有具体办法，其中 {tried} 个同时写明本人执行，{checked} 个还写明本人复核。摘录可能只保留了任务要求。",
                task="区分自己动手和交给助手的步骤，记录一次实际结果。",
                refs=independence["bins"][0]+independence["bins"][1]))
    if reasoning:
        claims, reasons, links, limits=reasoning["cumulative"]
        if reasons>links:
            gaps.append(dict(title="理由和结论之间，少了哪一步？",
                detail=f"{reasons} 个会话有主张和依据，其中 {links} 个解释了依据为何支持结论，{limits} 个还说明了适用范围。短句也可能省略推理过程。",
                task="在理由后补一句它如何影响决策，再给出一个例外。",refs=reasoning["bins"][1]))
    if not gaps and len(counter):
        gaps.append(dict(title="原句里是否存在反例？",detail="相反证据也可能来自转述或求证，请结合语境判断。",
                         task="逐条核实这些话是否表达了你本人的结论。",
                         refs=[i for i,c in enumerate(cases) if c["quote"] in counter]))
    weeks=plan(topics[0]["name"] if topics else "近期项目",actions,independence,reasoning) if cases else []
    # Stable across views of this revision. The browser stores completion bits only.
    identity=[VERSION,report.get("source","ChatGPT"),report["created"],report["version"],
              report["rubric"],[(c["chat"],c["item"],c["quote"]) for c in cases],weeks]
    report["portrait"]=dict(version=VERSION,headline=headline,recurring=recurring,pairs=pairs,
                            gaps=gaps,topics=topics,weeks=weeks,
                            planId=sha256(repr(identity).encode()).hexdigest()[:24])
    report["followup"]=clarifications(report["portrait"]["planId"],cases,counter,recurring)
    return report

