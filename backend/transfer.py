"""M10. Bind one verified practice observation to a real task, without copying its text."""
from collections import defaultdict
from datetime import datetime, timedelta
import json
from statistics import median

from drills import VERSION

REAL = ("manual","verify-v1")
BIND = ("skill_new","skill_bind")
CHANGES = (*BIND,"skill_unbind")
WINDOW = timedelta(days=90)
WEEK = timedelta(days=7)


def eligible(task):
    return (task["source"] in REAL and task["state"]=="active"
            and not any(e["action"]=="submit" for e in task["events"]))


def latest(events):
    return next((e for e in reversed(events) if e["action"] in CHANGES),None)


def validate(state,cmd,stamp):
    info=state["drills"]
    if info.get("locked") or info.get("unavailable"):
        raise ValueError("Practice unavailable")
    if cmd.action!="skill_new":
        task=next(t for t in state["tasks"] if t["id"]==cmd.task)
        if not eligible(task) or cmd.title or cmd.criterion:
            raise ValueError("Cannot change association")
        event=latest(task["events"])
        linked=event and event["action"] in BIND
        if cmd.action=="skill_unbind":
            if not linked or cmd.plan or cmd.value:
                raise ValueError("No matching association")
            return {}
        if linked:
            raise ValueError("Task already linked")
    practice=next((t for t in state["tasks"] if t["id"]==cmd.plan and t["state"]=="done"
                   and t["source"]==VERSION and "drill" in t),None)
    if not practice or practice["events"][-1]["at"]>stamp:
        raise ValueError("Complete practice first")
    answer=next((a for a in practice["drill"]["answers"] if str(a["rev"])==cmd.value),None)
    if not answer:
        raise ValueError("Unknown observation")
    return {"practice":practice["id"],"answerRev":answer["rev"]}


def project(state):
    """Only a completed, replayable round from this scope can supply an action."""
    rounds={t["id"]:t for t in state["tasks"] if t["source"]==VERSION and t["state"]=="done" and t.get("drill")}
    for task in state["tasks"]:
        if task["source"] not in REAL:
            continue
        event=latest(task["events"])
        if not event or event["action"]=="skill_unbind":
            continue
        task["transfer"]={"available":False}
        if not rounds:
            continue
        try:
            ref=json.loads(event["payload"])
            practice=rounds[ref["practice"]]
            d=practice["drill"]
            a=next(a for a in d["answers"] if a["rev"]==ref["answerRev"])
            if (event["origin"]!="app" or str(a["rev"])!=ref["value"]
                    or practice["events"][-1]["at"]>event["at"]
                    or any(e["action"]=="submit" and e["rev"]<event["rev"] for e in task["events"])):
                continue
            task["transfer"]=dict(available=True,practice=practice["id"],answerRev=a["rev"],
               label=d["label"],skill=a["skill"],action=a["action"],at=event["at"],
               fromStart=event["action"]=="skill_new" and event["rev"]==1,
               correct=a["correct"],hinted=a["hinted"],fresh=a["fresh"])
        except (TypeError,ValueError,KeyError,StopIteration):
            continue


def measures(rows):
    def metric(values,rate=False):
        value=None
        if values:
            value=round(100*sum(values)/len(values),1) if rate else median(values)
        return dict(n=len(values),value=value,**({"yes":sum(values)} if rate else {}))
    notes=[r["note"] for r in rows]
    return dict(ids=[r["task"] for r in rows],
        minutes=metric([r["minutes"] for r in notes if r["minutes"] is not None]),
        turns=metric([r["turns"] for r in notes if r["turns"] is not None]),
        checked=metric([r["checked"]=="yes" for r in notes if r["checked"]!="unknown"],True),
        once=metric([r["revisions"]==0 for r in rows],True))


def match(before,after,kind,approach,minimum):
    prior=measures(before)
    current=measures(after)
    delta={}
    for key in ("minutes","turns","checked","once"):
        if min(prior[key]["n"],current[key]["n"])>=minimum:
            delta[key]=round(current[key]["value"]-prior[key]["value"],1)
    if "minutes" not in delta:
        status="两组各需至少三项同类、同完成方式的耗时记录。"
    elif ("checked" not in delta or any(3*g[k]["n"]<2*len(g["ids"])
            for g in (prior,current) for k in ("minutes","checked"))):
        status="耗时或核验记录不足，暂不解读效率变化。"
    elif delta["minutes"]>=0:
        status="目前记录的耗时中位数没有下降。"
    elif delta["once"]<0 or delta["checked"]<0:
        lower="、".join(label for key,label in (("once","首次验收通过率"),("checked","独立核验比例")) if delta[key]<0)
        status=f"耗时较短，但{lower}下降。先检查返工与核验记录。"
    else:
        status="耗时较短，记录中的首次验收与独立核验比例均未下降。任务难度可能不同。"
    return dict(kind=kind,approach=approach,before=prior,after=current,delta=delta,status=status)


def summarize(tasks,items,now,minimum):
    # The earliest round containing an answered case precedes any use counted here.
    by_id={t["id"]:t for t in tasks}
    first={}
    for t in tasks:
        for a in t.get("drill",{}).get("answers",[]):
            at=datetime.fromisoformat(t["events"][0]["at"])
            first[a["skill"]]=min(at,first.get(a["skill"],at))
    groups=defaultdict(list)
    controls=defaultdict(list)
    for item in items:
        t=by_id[item["task"]]
        link=t.get("transfer",{})
        note=item["note"]
        if link.get("available") and link["at"]<=item["at"]:
            groups[link["skill"]].append(item)
        elif not latest(t["events"]) and note and note["approach"]!="unknown":
            controls[note["kind"],note["approach"]].append(item)
    result=[]
    for skill,rows in groups.items():
        since=first[skill]
        used=[r for r in rows if r["note"] and r["note"].get("applied") in ("alone","guided")]
        known=sum(bool(r["note"] and r["note"].get("applied","unknown")!="unknown") for r in rows)
        due=[r for r in used if r["due"]]
        reported=[r for r in due if r["note"]["reuse"]!="unknown"]
        # Independent reuse requires another task created at least seven days after
        # the first reported use. Never infer it from a self-report about that first task.
        again=[]
        if used:
            cutoff=min(datetime.fromisoformat(r["at"]) for r in used)+WEEK
            again=[r["task"] for r in used if r["note"]["applied"]=="alone"
                   and datetime.fromisoformat(by_id[r["task"]]["created"])>=cutoff]
        cohorts=defaultdict(list)
        for r in used:
            n=r["note"]
            if (n["approach"]!="unknown" and by_id[r["task"]]["transfer"]["fromStart"]
                    and now-WINDOW<datetime.fromisoformat(r["at"])<=now):
                cohorts[n["kind"],n["approach"]].append(r)
        comparisons=[]
        for (kind,approach),after in cohorts.items():
            before=[r for r in controls[kind,approach] if since-WINDOW<=datetime.fromisoformat(r["at"])<since]
            comparisons.append(match(before,after,kind,approach,minimum))
        result.append(dict(skill=skill,since=since.isoformat(),ids=[r["task"] for r in rows],
            known=known,used=len(used),alone=sum(r["note"]["applied"]=="alone" for r in used),
            due=len(due),reported=len(reported),reused=sum(r["note"]["reuse"]=="alone" for r in reported),
            again=again,comparisons=comparisons))
    return result
