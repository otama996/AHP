"""New cases and delayed retrieval, derived from the current scope's ledger."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from random import SystemRandom

from drill_bank import ACTIONS, BANK, SKILL, TRACKS
from drill_extension import EXTRA
import spacing
from assessment_bank import PRE
from partner import locked

VERSION = "drill-v1"
SIZE = 3
PER_TRACK = 30


def position(index):
    # The first ten IDs and their payload digests are frozen in deployed ledgers.
    if type(index) is not int or not 0<=index<PER_TRACK:
        raise ValueError("Invalid case")
    return index%10//2,index//10*2+index%2


def question(track,index):
    skill,variant=position(index)
    return BANK[track][skill][variant] if variant<2 else EXTRA[track][skill][variant-2]


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def item(track, index, order):
    if any(type(v) is not int for v in order) or sorted(order)!=[0,1,2]:
        raise ValueError("Invalid case")
    skill,_=position(index)
    case=question(track,index)
    return dict(index=index,skill=SKILL[track][skill],prompt=case.prompt,
                options=[case.choices[j] for j in order],key=order.index(case.key),
                hint=case.hint,why=case.why,action=ACTIONS[track][skill])


def replay(task,seen,cards):
    events=task["events"]
    start=json.loads(events[0]["payload"])
    track=start["track"]
    cases=[item(track,i,p) for i,p in zip(start["cases"],start["orders"],strict=True)]
    total=len(cases)
    review=start.get("review")
    if review is not None:
        spacing.validate(cards,track,task,start["cases"],review)
    if (start["version"]!=VERSION or not 1<=total<=SIZE or (review is None and total!=SIZE)
            or len({q["skill"] for q in cases})!=total or events[0]["origin"]!="app"
            or digest([cases,review] if review else cases)!=start["bank"] or events[0]["action"]!="drill"):
        raise ValueError("Incompatible practice set")
    answers=[]
    hinted=False
    for e in events[1:]:
        if e["action"] not in ("answer","hint"):
            continue
        q=cases[len(answers)]
        data=json.loads(e["payload"])
        if data["index"]!=q["index"] or data["version"]!=VERSION or e["origin"]!="app":
            raise ValueError("Invalid item evidence")
        if e["action"]=="hint":
            if hinted:
                raise ValueError("Repeated hint")
            hinted=True
            continue
        choice=data["value"]
        if choice not in ("0","1","2"):
            raise ValueError("Invalid choice")
        correct=int(choice)==q["key"]
        fresh=seen[track,q["index"]]==0
        if (data["choice"]!=q["options"][int(choice)] or data["correct"]!=correct
                or data["first"]!=(correct and fresh and not hinted)):
            raise ValueError("Evidence mismatch")
        answers.append(dict(index=q["index"],skill=q["skill"],prompt=q["prompt"],
                            choice=data["choice"],expected=q["options"][q["key"]],correct=correct,
                            fresh=fresh,hinted=hinted,why=q["why"],action=q["action"],rev=e["rev"],at=e["at"]))
        seen[track,q["index"]]+=1
        hinted=False
    if (len(answers)==total)!=(task["state"]=="done"):
        raise ValueError("Incomplete evidence")
    current=None
    if len(answers)<total:
        q=cases[len(answers)]
        current=dict(index=q["index"],skill=q["skill"],prompt=q["prompt"],options=q["options"],
                     fresh=not seen[track,q["index"]],hint=q["hint"] if hinted else None)
        # On cancellation even an unanswered but visible case counts as exposed.
        seen[track,q["index"]]+=1
    return dict(track=track,label=TRACKS[track],reason=start["reason"],version=VERSION,
                total=total,answers=answers,current=current if task["state"]=="active" else None,
                **({"review":review} if review else {}))


def signals(state,plans):
    growth=state["growth"]
    result={}
    points=growth.get("points",[])
    latest=points[-1] if growth.get("completed") else growth.get("practice") or (points[-1] if points else None)
    if latest:
        for i,e in enumerate(latest["evidence"]):
            if not e["passed"]:
                result["logic",i]=(6,f'{latest["label"]} · 第 {i+1} 题「{e["skill"]}」未独立通过。',latest["at"])
    for t in state["tasks"]:
        if t["source"] not in ("manual","verify-v1"):
            continue
        edits=[e for e in t["events"] if e["action"]=="revise"]
        if len(edits)>=2 and edits[-1]["at"]>result.get(("ai",3),(0,"",""))[2]:
            result["ai",3]=(5,f'任务 {t["id"][:8]} 有 {len(edits)} 次返工，可试试限定修改范围。',edits[-1]["at"])
    if any(p["id"]=="verify-v1" and p["refs"] for p in plans):
        result["check",0]=(3,"已有「亲自验证一次 AI 的方案」建议，可先练习记录对照结果。","")
    return result


def overview(state,plans,stamp):
    tasks=state["tasks"]
    rounds=[t for t in reversed(tasks) if t["source"]==VERSION]
    blocked=locked(tasks)
    seen=Counter()
    history=Counter()
    last={}
    cards={}
    active=None
    stats={k:dict(fresh=0,independent=0,hints=0,repeats=0,completed=0) for k in TRACKS}
    for t in rounds:
        d=replay(t,seen,cards)
        track=d["track"]
        if not blocked:
            t["drill"]=d
        if t["state"] not in ("done","cancelled"):
            active=t["id"]
        stats[track]["completed"]+=int(t["state"]=="done")
        for a in d["answers"]:
            spacing.update(cards,track,t,a)
            pair=track,position(a["index"])[0]
            history[pair]+=1
            last[pair]=(t["id"],a)
            stats[track]["fresh" if a["fresh"] else "repeats"]+=1
            stats[track]["hints"]+=int(a["hinted"])
            stats[track]["independent"]+=int(a["fresh"] and a["correct"] and not a["hinted"])
    pre=(state["growth"].get("next") or {}).get("code")==PRE
    if rounds and pre:
        state["growth"]["next"]=None
        pre=False
    if blocked:
        return dict(locked=True)
    needs=signals(state,plans)
    for pair,(task,a) in last.items():
        if pair in needs and needs[pair][2]>a["at"]:
            continue
        if not a["correct"] or a["hinted"]:
            needs[pair]=(8,f'专项 {task[:8]} 记录 {a["rev"]}「{a["skill"]}」'+
                         ("看过提示。" if a["hinted"] else "回答有误。"),a["at"])
        else:
            needs.pop(pair,None)
    options=[]
    for track,label in TRACKS.items():
        def priority(index):
            pair=track,position(index)[0]
            # Novelty before remediation, then rotate the least practised skill.
            return (seen[track,index],-needs.get(pair,(0,))[0],history[pair],index)
        candidates=[min((i for i in range(PER_TRACK) if position(i)[0]==s),key=priority) for s in range(5)]
        cases=sorted(candidates,key=priority)[:SIZE]
        skill=position(cases[0])[0]
        count=sum(seen[track,i]==0 for i in cases)
        weight,why,_=needs.get((track,skill),(0,"按练习记录优先安排未见题和较少练过的技能。",""))
        if seen[track,cases[0]]:
            why="该方向的题目都已见过，本轮用于复习。"
            weight=0
        option=dict(track=track,label=label,cases=cases,skills=[SKILL[track][position(i)[0]] for i in cases],
                    reason=why,newCount=count,stats=stats[track],
                    remaining=sum(not seen[track,i] for i in range(PER_TRACK)))
        option["token"]=digest([option,pre,len(rounds)])
        options.append((count>0,weight,-sum(seen[track,i] for i in range(PER_TRACK)),option))
    options.sort(key=lambda row:row[:3],reverse=True)
    recall=spacing.schedule(cards,stamp)
    for group in recall["groups"]:
        group["token"]=digest([spacing.VERSION,group,len(rounds)])
    return dict(locked=False,active=active,pre=pre,options=[row[-1] for row in options],
                recall=recall,capacity=PER_TRACK)


def start(state,c):
    info=state["drills"]
    if info.get("unavailable") or info["locked"] or info["active"] or c.title or c.criterion:
        raise ValueError("Practice unavailable")
    offer=next((o for o in info["options"] if o["track"]==c.plan and o["token"]==c.value),None)
    group=next((g for g in info["recall"]["groups"] if g["track"]==c.plan and g["token"]==c.value),None)
    if info["recall"]["clockError"] or not (offer or group):
        raise ValueError("Update practice first")
    if group:
        review=dict(version=spacing.VERSION,basis=group["basis"])
        indices=[b["index"] for b in group["basis"]]
        title=group["label"]+"间隔复习"
        reason="到期复习 · "+"、".join(b["skill"] for b in group["basis"])
    else:
        review=None
        indices=offer["cases"]
        title=offer["label"]+"专项"
        reason=offer["reason"]
    orders=[SystemRandom().sample(range(3),3) for _ in indices]
    cases=[item(c.plan,i,p) for i,p in zip(indices,orders,strict=True)]
    return title,dict(version=VERSION,track=c.plan,cases=indices,orders=orders,reason=reason,
            bank=digest([cases,review] if review else cases),waived=info["pre"],
            **({"review":review} if review else {}))


def attempt(state,c,stamp):
    if state["drills"].get("active")!=c.task:
        raise ValueError("Practice locked")
    t=next(t for t in state["tasks"] if t["id"]==c.task)
    if state["drills"]["recall"]["clockError"] or datetime.fromisoformat(stamp)<datetime.fromisoformat(t["created"]):
        raise ValueError("Check local clock")
    d=t["drill"]
    current=d["current"]
    spec=json.loads(t["events"][0]["payload"])
    q=item(d["track"],current["index"],spec["orders"][len(d["answers"])])
    fields=dict(index=q["index"],version=VERSION)
    if c.action=="hint":
        if current["hint"] or c.value:
            raise ValueError("Invalid hint")
        return fields,False
    if c.value not in ("0","1","2"):
        raise ValueError("Invalid practice choice")
    correct=int(c.value)==q["key"]
    fields.update(choice=q["options"][int(c.value)],correct=correct,
                  first=correct and current["fresh"] and not current["hint"])
    return fields,len(d["answers"])+1==d["total"]
