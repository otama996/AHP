"""On-demand weekly and monthly reports with aggregate metrics and local references."""
from collections import defaultdict
from datetime import date
from statistics import median

from assessment_bank import ADVICE, SKILLS
from drill_bank import SKILL
from impact import MIN_N
from partner import locked as assessment_locked
from routine import DAY, evidence, local_day
from transfer import match, measures
import report_activity

WEEK=7*DAY
CATEGORIES={"build":"开发与调试","study":"学习与研究","work":"写作与规划","other":"其他"}
MODES={"solo":"独立完成","first":"先自行尝试，再用 AI","assisted":"先参考 AI，再动手"}
KINDS={"lesson":"推理示例","test":"独立测评","drill":"专项练习","field":"关联任务验收"}


def choose_period(today,plan,dates,requested):
    if plan.get("clockError"):
        raise ValueError("Check local clock")
    if plan.get("enabled"):
        oldest=date.fromisoformat(plan["start"])
        current=date.fromisoformat(plan["current"]["start"])
    else:
        current=today-today.weekday()*DAY
        first=min([today,*dates])
        oldest=first-first.weekday()*DAY
    if requested=="current":
        start=current
    elif not requested:
        start=max(oldest,current-WEEK)
    else:
        start=date.fromisoformat(requested)
        if (start.isoformat()!=requested or not oldest<=start<=current
                or (current-start).days%7):
            raise ValueError("Invalid report week")
    return oldest,current,start


def month_period(today,dates,requested):
    current=today.replace(day=1)
    oldest=min([today,*dates]).replace(day=1)
    if requested=="current":
        start=current
    elif not requested:
        start=max(oldest,(current-DAY).replace(day=1))
    else:
        start=date.fromisoformat(requested)
        if start.day!=1 or start.isoformat()!=requested or not oldest<=start<=current:
            raise ValueError("Invalid calendar month")
    return oldest,current,start


def highlights(active,by_id,blocks,first,end,focus):
    """Whole-period counts, never averages of weekly averages or a growth grade."""
    days=completed=redone=revisions=0
    for day,items in active.items():
        if not first<=day<end:
            continue
        days+=bool(items)
        for item in items:
            if item["kind"] in ("task","field"):
                changes=sum(e["action"]=="revise" for e in by_id[item["task"]]["events"])
                completed+=1
                redone+=changes>0
                revisions+=changes
    seconds=sum(int(s["elapsed"]) for s in blocks if first<=local_day(s["ended"])<end)
    return dict(days=days,completed=completed,reworked=redone,revisions=revisions,
                first=completed-redone,seconds=seconds if focus else None)


def report(state,sessions,stamp,requested,*,monthly=False,activity=None,score_dates=()):
    today=local_day(stamp)
    plan={} if monthly else state.get("routine",{})
    unit="月" if monthly else "周"
    active=evidence(state,date.min,stamp)
    focus=state["focus"]["enabled"]
    impact=state["impact"]
    work=impact.get("items",[]) if impact["enabled"] else []
    blocks=[s for s in sessions if s["ended"]<=stamp] if focus else []
    if activity is None:
        activity=report_activity.read(state["tasks"],stamp)
    dates=[*active,*activity[0],*score_dates,*(local_day(s["ended"]) for s in blocks),*(local_day(r["at"]) for r in work)]
    if monthly:
        oldest,current,start=month_period(today,dates,requested)
        end=(start.replace(day=28)+4*DAY).replace(day=1)
        prior_start=(start-DAY).replace(day=1)
    else:
        oldest,current,start=choose_period(today,plan,dates,requested)
        end=start+WEEK
        prior_start=start-WEEK
    closed=start<current
    compare=closed and start>oldest
    locked=assessment_locked(state["tasks"])
    by_id={t["id"]:t for t in state["tasks"]}
    refs=[]
    actions=[]
    chart={start+i*DAY:dict(day=(start+i*DAY).isoformat(),activity=0,seconds=0,tasks=0,
                            future=start+i*DAY>today) for i in range((end-start).days)}

    def cite(day,kind,detail,task=None,rev=None):
        number=len(refs)+1
        refs.append(dict(id=number,day=day.isoformat(),kind=kind,detail=detail,
                         task=task[:8] if task else None,rev=rev))
        return number

    def advise(rank,section,label,reason,action,page,sources,method=None):
        if sources and not locked:
            actions.append((rank,dict(section=section,label=label,reason=reason,action=action,
                                      page=page,refs=sources,method=method or section)))

    training=dict(tests=[],lessons=0,rounds=0,fresh=0,independent=0,hinted=0,repeats=0,
                  recalled=0,retained=0,
                  unavailable=bool(state["growth"].get("unavailable") or state["drills"].get("unavailable")))
    miss=defaultdict(list)
    tips={}
    field=dict(completed=0,first=0,returned=0,conversations=0)
    redone=[]
    notes={r["id"]:r for r in state["fieldwork"]["observations"]}
    for day in chart:
        entries=active.get(day,())
        chart[day]["activity"]=len(entries)
        for item in entries:
            kind=item["kind"]
            if kind=="dialog":
                note=notes[item["task"]]
                field["conversations"]+=1
                cite(day,"dialog",note["label"]+" · "+note["id"][:8])
                continue
            task=by_id[item["task"]]
            if kind in ("field","task"):
                changes=sum(e["action"]=="revise" for e in task["events"])
                field["completed"]+=1
                field["first"]+=int(changes==0)
                field["returned"]+=int(any(e["action"]=="resume" for e in task["events"]))
                chart[day]["tasks"]+=1
                if not impact["enabled"]:
                    ref=cite(day,"work",f"返工 {changes} 次",task["id"],item["rev"])
                    if changes:
                        redone.append(ref)
                continue
            detail=KINDS[kind]
            if kind=="test":
                point=next(p for p in state["growth"]["points"] if p["code"]==task["source"])
                detail=f'{point["label"]} · {point["score"]} 分'
            elif kind=="lesson":
                training["lessons"]+=1
                detail+=f' · 首次无提示通过 {state["growth"]["practice"]["first"]} / 5'
            elif kind=="drill":
                training["rounds"]+=1
                if not locked:
                    detail+=" · "+task["drill"]["label"]
                    if task["drill"].get("review"):
                        answers=task["drill"]["answers"]
                        correct=sum(a["correct"] and not a["hinted"] for a in answers)
                        training["recalled"]+=len(answers)
                        training["retained"]+=correct
                        detail+=f" · 到期复习无提示答对 {correct} / {len(answers)}"
            ref=cite(day,"training",detail,task["id"],item["rev"])
            if kind=="test":
                training["tests"].append(dict(label=point["label"],score=point["score"],ref=ref))
            if locked:
                continue
            if kind in ("test","lesson"):
                result=point if kind=="test" else state["growth"]["practice"]
                for i,a in enumerate(result["evidence"]):
                    if not a["passed"]:
                        miss[SKILLS[i]].append(cite(day,"training",SKILLS[i]+" · 未独立通过",a["task"],a["rev"]))
                        tips[SKILLS[i]]=ADVICE[i]
            if kind=="drill":
                for a in task["drill"]["answers"]:
                    training["fresh" if a["fresh"] else "repeats"]+=1
                    training["hinted"]+=int(a["hinted"])
                    training["independent"]+=int(a["fresh"] and a["correct"] and not a["hinted"])
                    if not a["correct"] or a["hinted"]:
                        detail=a["skill"]+(" · 使用提示" if a["hinted"] else " · 回答有误")
                        miss[a["skill"]].append(cite(day,"training",detail,item["task"],a["rev"]))
                        tips[a["skill"]]=a["action"]
    if miss:
        skill=max(miss,key=lambda s:len(miss[s]))
        advise(35,"training","可选练习 · "+skill,f"本{unit}有 {len(miss[skill])} 次未独立通过或使用提示。",
               tips[skill],"drills",miss[skill],next(k for k,v in SKILL.items() if skill in v))

    timing=None
    if focus:
        log=[]
        sources=[]
        for block in blocks:
            day=local_day(block["ended"])
            if day not in chart:
                continue
            log.append(block)
            seconds=int(block["elapsed"])
            chart[day]["seconds"]+=seconds
            sources.append(cite(day,"focus",f'第 {block["seq"]} 段 · {seconds} 秒 · 中断 {block["interruptions"]} 次'))
        duration=sum(r["seconds"] for r in chart.values())
        interruptions=sum(s["interruptions"] for s in log)
        recoveries=[n for s in log for n in s["returns"]]
        timing=dict(seconds=duration,blocks=len(log),interruptions=interruptions,
                    rate=round(interruptions*3600/duration,1) if duration>=3600 else None,
                    returns=len(recoveries),median=median(recoveries) if recoveries else None)
        if interruptions>=2:
            advise(65,"focus","试一段 10 分钟的单任务计时",
                   f"已结束 {len(log)} 段，手动记录 {interruptions} 次中断。",
                   "开始时只写一个可验收步骤。中断前记下回来要做的第一件事。","focus",sources)

    outcomes=None
    if impact["enabled"]:
        rows=[]
        samples=defaultdict(lambda:[[],[]])
        pointers={}
        late=[]
        linked=[]
        selected_pairs={(r["note"]["kind"],r["note"]["approach"]) for r in work
                        if r["note"] and local_day(r["at"]) in chart}
        for r in work:
            day=local_day(r["at"])
            present=day in chart
            if not present and not (compare and prior_start<=day<start):
                continue
            note=r["note"]
            if not present and (not note or (note["kind"],note["approach"]) not in selected_pairs):
                continue
            if present:
                rows.append(r)
            if note and note["approach"] in MODES:
                samples[note["kind"],note["approach"]][int(present)].append(r)
            elif not present:
                continue
            detail=f'返工 {r["revisions"]} 次'
            if note:
                detail+=" · "+CATEGORIES[note["kind"]]+" · "+MODES.get(note["approach"],"完成方式未填")
                if note["minutes"] is not None:
                    detail+=f' · {note["minutes"]} 分钟'
                if note["turns"] is not None:
                    detail+=f' · {note["turns"]} 轮'
                detail+=" · "+{"yes":"已独立核验","no":"未核验","unknown":"核验未填"}[note["checked"]]
            pointers[r["task"]]=cite(day,"work" if present else "prior",detail,r["task"],r["rev"])
            if present and r.get("skill") and not locked and by_id[r["task"]].get("transfer",{}).get("available"):
                linked.append(r)
                use=note.get("applied","unknown") if note else "unknown"
                applied={"alone":"独立应用","guided":"提示后应用","no":"未应用","unknown":"应用情况未填"}[use]
                feedback={"alone":"独立复用","guided":"提示后复用","no":"未复用","unknown":"待回访"}[note["reuse"] if note else "unknown"]
                ref=cite(day,"transfer",r["skill"]+" · "+applied+
                         (" · "+feedback if r["due"] and use in ("alone","guided") else ""),r["task"],r["rev"])
                if r["due"] and use in ("alone","guided") and note["reuse"]=="unknown":
                    late.append(ref)
        used=[r for r in linked if r["note"] and r["note"].get("applied") in ("alone","guided")]
        reported=[r for r in used if r["due"] and r["note"]["reuse"]!="unknown"]
        outcomes=dict(total=len(rows),once=sum(r["revisions"]==0 for r in rows),reported=sum(bool(r["note"]) for r in rows),
                      groups=[],linked=len(linked),used=len(used),followed=len(reported),
                      alone=sum(r["note"]["reuse"]=="alone" for r in reported),pending=len(late))
        for (kind,mode),(prior,week) in sorted(samples.items()):
            if not week:
                continue
            if compare:
                group=match(prior,week,kind,mode,MIN_N)
            else:
                group=dict(after=measures(week),before=None,delta={},status=f"仅展示本{unit}记录，未作跨期比较。")
            for key in ("after","before"):
                if group[key] is not None:
                    group[key]["refs"]=[pointers[i] for i in group[key].pop("ids")]
            group["label"]=CATEGORIES[kind]+" · "+MODES[mode]
            group.update(kind=kind,approach=mode)
            outcomes["groups"].append(group)
            diff=group["delta"]
            drops=[f"{label}下降 {-diff[key]:g} 个百分点" for key,label in
                   (("once","首次验收通过率"),("checked","独立核验比例")) if diff.get(key,0)<0]
            if drops:
                primary="once" if diff.get("once",0)<0 else "checked"
                advise(100,"work","先核对验收质量",group["label"]+f"。与前一{unit}相比，"+"，".join(drops)+"。",
                       "先列出一个必须通过的反例，再记录独立核验结果。","impact",
                       group["before"]["refs"]+group["after"]["refs"],f"{primary}:{kind}:{mode}")
        failures=[pointers[r["task"]] for r in rows if r["revisions"]]
        if failures:
            advise(70,"work","提前写出验收条件",f"{len(failures)} 项已验收任务发生过返工。",
                   "下次先交一个小样，核对关键条件后再批量处理。","tasks",failures)
        if late:
            advise(60,"transfer","回访实际使用情况",f"本{unit}验收的任务中已有 {len(late)} 项满七天，尚未反馈。",
                   "回想一个新任务，记录当时是否需要提示才能使用同一方法。","impact",late)
    if redone:
        advise(70,"field","提前验证最不确定的一步",f"{len(redone)} 项任务发生过返工。",
               "先用小样对照原条件，只改未通过的部分，再核对已经通过的部分。","tasks",redone)
    days=sum(r["activity"]>0 for r in chart.values())
    schedule=next((w for w in [plan.get("current"),*plan.get("history",[])]
                   if w and w["start"]==start.isoformat()),None)
    if schedule and closed and days<schedule["goal"]:
        source=cite(end-DAY,"plan",f'活跃日 {days} / {schedule["goal"]} 天')
        advise(50,"plan","调整本周练习节奏",f'这周实际记录 {days} 天，目标 {schedule["goal"]} 天。',
               "先留出能完成的一天，在成长计划中复核这周的目标。","routine",[source])
    if not actions and training["rounds"] and not (outcomes and outcomes["linked"]):
        advise(30,"training","把一种方法用于真实任务",f'本{unit}完成 {training["rounds"]} 轮专项练习。',
               "从作答记录里选一种方法，先写下验收条件，再做一次实战。","drills",
               [r["id"] for r in refs if r["kind"]=="training" and r["detail"].startswith("专项练习")],"apply")
    selected={}
    for _,item in sorted(actions,key=lambda x:-x[0]):
        selected.setdefault(item["section"],item)
    summary=highlights(active,by_id,blocks,start,end,focus)
    return dict(version="monthly-v1" if monthly else "weekly-v1",
                start=start.isoformat(),end=(end-DAY).isoformat(),asOf=stamp,closed=closed,
                basis="month" if monthly else "routine" if plan.get("enabled") else "calendar",
                goal=schedule["goal"] if schedule else None,
                summary=summary,**report_activity.summarize(activity,chart,summary,work),
                prior=highlights(active,by_id,blocks,prior_start,start,focus) if compare else None,
                previous=prior_start.isoformat() if start>oldest else None,
                following=end.isoformat() if closed else None,
                chart=list(chart.values()),days=days,training=training,focus=timing,work=outcomes,
                field=field,locked=locked,actions=list(selected.values())[:3],refs=refs)
