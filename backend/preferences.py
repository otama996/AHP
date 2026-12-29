"""Descriptive work-style clues. No type test, normative scores or trait conversion."""
from collections import defaultdict
from itertools import product
from statistics import mean

from analysis_engine import Preference
from behavior import key

AXES = {
    "EI": ("精力恢复", "互动", "独处", "忙完一周后，有一晚完全自由，你通常怎样恢复精力？",
           "找人聊聊或一起活动", "给自己留一段独处时间"),
    "SN": ("信息关注", "具体观察", "模式联想", "最近一次接触陌生工具时，你最先做了什么？",
           "先照具体例子动手试", "先弄懂整体原理和关联"),
    "TF": ("取舍依据", "规则一致", "价值与感受", "上次团队分配任务，统一规则与个别成员的处境冲突时，你先考虑什么？",
           "同类情况能否遵循同一标准", "安排对具体成员意味着什么"),
    "JP": ("推进方式", "提前安排", "保留选择", "没有外部期限时，你通常怎么开始一项个人计划？",
           "先定步骤和检查时间", "先尝试几条路线，稍后再定"),
}


def preferences(evidence, labels):
    refs = {side: [] for side in "EISNTFJP"}
    seen = set()
    for e in evidence:
        clues = list(labels.get(e["source"], {}).get(key(e["quote"]), []))
        if e.get("preference"):
            clues.append(e["preference"])
        for clue in clues:
            hint = Preference.model_validate(clue)
            token = (hint.side, e["chat"], e["quote"])
            if token in seen:
                continue
            seen.add(token)
            ref = {k:e[k] for k in ("source","chat","item","quote","revision","start","end")}
            refs[hint.side].append(dict(ref, reason=hint.reason))
    axes = []
    for pair, (name, left, right, question, a, b) in AXES.items():
        votes = defaultdict(lambda: defaultdict(set))
        for side in pair:
            for ref in refs[side]:
                votes[ref["source"]][ref["chat"]].add(side)
        ratios = {s:mean(.5 if len(v)==2 else float(pair[0] in v)
                         for v in chats.values()) for s,chats in votes.items()}
        value = mean(ratios.values()) if ratios else None
        n = sum(map(len,votes.values()))
        lead = None
        if len(votes)<2 or min(map(len,votes.values()))<2:
            status = "双源样本不足"
        elif min(ratios.values()) < .5 < max(ratios.values()):
            status = "两端方向不同"
        elif .4<value<.6 or .5 in ratios.values():
            status = "方向不明显"
        else:
            lead = pair[int(value<.5)]
            status = "两端同向 · 弱线索"
        axes.append(dict(pair=pair,name=name,terms=[left,right],n=n,lead=lead,status=status,
                         percent=None if value is None else round(value*100,1),
                         sources={s:dict(n=len(votes[s]),percent=round(r*100,1)) for s,r in ratios.items()},
                         refs=[refs[x] for x in pair],question=question,options=[a,b]))
    weak = sorted((x for x in axes if not x["lead"]), key=lambda x:x["n"])
    pattern = "".join(x["lead"] or "?" for x in axes)
    alternatives = ["".join(v) for v in product(*(x["lead"] or x["pair"] for x in axes))]
    return dict(axes=axes, pattern=pattern, alternatives=alternatives,
                ask=[x["pair"] for x in weak])


# Second situations reverse the option order. A later answer never breaks a tie.
OTHER_SCENE = {
    "EI": ("结束一天独立工作后，哪种休息方式更容易让你恢复精神？",
           "独自散步或听音乐", "和熟人聊聊今天的事"),
    "SN": ("给朋友介绍一次旅行，你通常先讲什么？",
           "整趟旅程带来的联想", "印象深刻的地点和细节"),
    "TF": ("朋友临时想改变共同约定，你最先权衡什么？",
           "改变安排对每个人的影响", "同样的理由能否一视同仁"),
    "JP": ("周末去陌生城市玩一天，你更喜欢怎么安排？",
           "到达后随兴趣探索", "出发前排好主要行程"),
}

PERSONAL_SCENES = {
    "开放性相关行为": ("有空做一顿晚餐时，你更常怎么选？", "试一道陌生的菜", "把熟悉的菜做得更好"),
    "尽责性相关行为": ("面对一项要持续几周的个人任务，你怎样跟进？", "定期核对进度", "根据当时的需要推进"),
    "外向性相关行为": ("最近参加不熟悉的聚会时，你通常怎样开始交流？", "主动找人搭话", "先观察，等合适的机会加入"),
    "宜人性相关行为": ("合作时你和搭档的方案不一致，你通常先做什么？", "寻找双方都能接受的部分", "分别说明各自坚持的理由"),
    "情绪稳定性相关行为": ("计划临时被打乱时，你通常怎么恢复节奏？", "很快就能转到下一步", "需要先缓一会儿再继续"),
    "决策风格": ("两个选择都能满足需求时，你上次是怎样决定的？", "列出条件逐项比较", "先试用再凭体验选择"),
    "行为模式": ("对比最近一次工作任务和生活安排，你处理问题的步骤有多相似？", "大多沿用同一套步骤", "会随情境调整做法"),
}


def questions(data, rows):
    result = []
    for pair in data["ask"]:
        axis = next(a for a in data["axes"] if a["pair"]==pair)
        second, left, right = OTHER_SCENE[pair]
        for i,(prompt,options,sides) in enumerate([
            (axis["question"],axis["options"],pair), (second,[left,right],pair[::-1])
        ]):
            result.append(dict(id=f"{pair}-{i}",topic=axis["name"],why=axis["status"],
                               pair=pair,sides=sides,prompt=prompt,options=options))
    for name,(prompt,left,right) in PERSONAL_SCENES.items():
        row = rows[name]
        if row["n"]>=3 and not row["mixed"] and not (row["yes"] and row["no"]):
            continue
        why = "缺少相关会话" if not row["n"] else (
            f"仅有 {row['n']} 个会话" if row["n"]<3 else "会话中有不同表现")
        result.append(dict(id=name,topic=name.removesuffix("相关行为"),why=why,
                           pair=None,sides="",prompt=prompt,options=[left,right]))
    return result
