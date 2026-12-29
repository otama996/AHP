"""Opt-in local training weeks. A view derives the calendar without scheduling writes."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from uuid import uuid4

from assessment_bank import FORMS, PRE
from drills import VERSION
from training import LESSON

DAY = timedelta(days=1)
DDL = """CREATE TABLE IF NOT EXISTS routine_v1(
 scope TEXT NOT NULL, rev INTEGER NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
 op TEXT NOT NULL, day TEXT NOT NULL, value TEXT NOT NULL,
 PRIMARY KEY(scope,rev), UNIQUE(scope,nonce))"""
OPEN = ("active","paused","interrupted","review")
RATINGS = ("lighter","keep","more","auto")


def local_day(stamp):
    return datetime.fromisoformat(stamp).astimezone().date()


def records(db,scope):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='routine_v1'").fetchone():
        return []
    return db.execute("SELECT * FROM routine_v1 WHERE scope=? ORDER BY rev",(scope,)).fetchall()


def enabled(rows):
    return bool(rows and rows[-1]["op"]!="disable")


def erase(db,scope):
    if records(db,scope):
        db.execute("DELETE FROM routine_v1 WHERE scope=?",(scope,))


def disable(db,scope,stamp):
    rows=records(db,scope)
    if enabled(rows):
        db.execute("INSERT INTO routine_v1 VALUES (?,?,?,?,?,?,?)",
                   (scope,rows[-1]["rev"]+1,uuid4().hex,"","disable",local_day(stamp).isoformat(),""))


def cycle(rows):
    i=next(i for i in range(len(rows)-1,-1,-1) if rows[i]["op"]=="enable")
    return rows[i:]


def write(db,scope,c,digest,stamp):
    rows=records(db,scope)
    if not c.nonce or c.title or c.criterion or c.task:
        raise ValueError("Unexpected schedule fields")
    prior=next((r for r in rows if r["nonce"]==c.nonce),None)
    if prior:
        if prior["digest"]!=digest:
            raise ValueError("Reused request")
        return
    if c.rev!=(rows[-1]["rev"] if rows else 0):
        raise ValueError("Stale schedule")
    op=c.action.removeprefix("routine_")
    today=local_day(stamp)
    day=today.isoformat()
    if op=="clear" and c.value=="erase-routine" and not c.plan:
        erase(db,scope)
        return
    if op=="enable":
        if enabled(rows) or c.value or c.plan:
            raise ValueError("Already enabled or invalid")
        db.execute(DDL)
    elif not enabled(rows):
        raise PermissionError
    elif op=="disable" and not c.value and not c.plan:
        pass
    else:
        active=cycle(rows)
        start=date.fromisoformat(active[0]["day"])
        if c.plan!=day or day<active[-1]["day"]:
            raise ValueError("Refresh local date")
        if op=="review":
            if today<start+7*DAY or c.value not in RATINGS:
                raise ValueError("No closed week")
        elif op=="focus" and c.value in ("auto","logic","ai","check"):
            pass
        elif op=="rest" and c.value in ("on","off"):
            pass
        else:
            raise ValueError("Unsupported schedule operation")
    db.execute("INSERT INTO routine_v1 VALUES (?,?,?,?,?,?,?)",
               (scope,c.rev+1,c.nonce,digest,op,day,c.value))


def evidence(state,first,now,*,include_work=True):
    days=defaultdict(list)
    if include_work:
        for note in state.get("fieldwork",{}).get("observations",[]):
            day=local_day(note["at"])
            if first<=day and note["at"]<=now:
                days[day].append(dict(task=note["id"],rev=None,kind="dialog",day=day.isoformat()))
    for task in state["tasks"]:
        if task["state"]!="done" or not task["events"]:
            continue
        end=task["events"][-1]
        if end["rev"]!=task["rev"] or end["at"]>now:
            continue
        day=local_day(end["at"])
        if day<first:
            continue
        source=task["source"]
        if source in FORMS and any(p["code"]==source for p in state["growth"].get("points",[])):
            kind="test"
        elif source==LESSON and state["growth"].get("practice"):
            kind="lesson"
        elif source==VERSION and not state["drills"].get("unavailable") and end["action"]=="answer":
            kind="drill"
        elif (source in ("manual","verify-v1") and end["action"]=="finish" and
              "transfer" in task and not state["drills"].get("unavailable") and
              (task["transfer"]["available"] or state["drills"].get("locked"))):
            # A linked task represents acceptance, not proof of method use.
            kind="field"
        elif include_work and source in ("manual","verify-v1") and end["action"]=="finish":
            kind="task"
        else:
            continue
        days[day].append(dict(task=task["id"],rev=end["rev"],kind=kind,day=day.isoformat()))
    return days


def week(start,goal,days,rating):
    items=[entry for i in range(7) for entry in days.get(start+i*DAY,())]
    count=len({e["day"] for e in items})
    return dict(start=start.isoformat(),end=(start+6*DAY).isoformat(),goal=goal,completed=count,
                items=items,rating=rating)


def target(previous):
    n=previous["goal"]
    rating=previous["rating"]
    if rating=="lighter":
        return max(2,n-1),"根据上周复盘减量，每周至少留两天练习。"
    if rating=="more":
        return min(5,n+1),"根据上周复盘增加练习，每周最多安排五天。"
    if rating=="keep":
        return n,"按上周复盘保留原有节奏。"
    if previous["completed"]+2<=n and n>2:
        return n-1,"上周比目标少了至少两天，本周减少一天，不补欠。"
    return n,"按上周的节奏继续，完成更多不会自动加量。"


def slots(start,today,goal,done,rest,due):
    """Spread the remaining sessions over the week. The due date always stays visible."""
    end=start+6*DAY
    planned=set()
    if due and today<=due<=end and due not in done and not (rest and due==today):
        planned.add(due)
    available=[start+i*DAY for i in range(7) if start+i*DAY>=today and start+i*DAY not in done
               and not (rest and start+i*DAY==today)]
    occupied=set(done)|planned
    # Fill widely spaced days first. If nothing has happened yet, start today.
    while len(occupied)<goal:
        options=[d for d in available if d not in occupied]
        if not options:
            break
        pick=max(options,key=lambda d:min((abs((d-o).days) for o in occupied),default=0))
        occupied.add(pick)
        planned.add(pick)
    return planned


def suggestion(state,focus,today):
    def step(page,label,reason,task=None,target=None):
        return dict(page=page,label=label,reason=reason,task=task,target=target)
    current=[t for t in state["tasks"] if t["state"] in OPEN]
    assessment=next((t for t in current if t["source"] in FORMS),None)
    if assessment:
        return step("practice","继续独立测评","先完成已开始的测评，期间不安排辅导。",assessment["id"])
    for t in current:
        if t["source"] in ("manual","verify-v1") and not t.get("transfer",{}).get("available"):
            return step("tasks","核对任务结果" if t["state"]=="review" else "继续手头的任务",
                        t.get("cue",{}).get("tip","核对这次交付的验收条件。"),t["id"])
    nxt=state["growth"].get("next")
    if nxt and nxt["due"] and nxt["ready"]:
        return step("practice",nxt["label"]+" 已开放","已满足上一阶段后的等待时间。")
    if nxt and nxt["due"] and local_day(nxt["due"])==today:
        return step("practice","留出时间做"+nxt["label"],"今天稍后开放。具体时间见复测安排。")
    for t in current:
        if t.get("transfer",{}).get("available"):
            return step("tasks","继续实战 · "+t["transfer"]["skill"],
                        "已关联方法，先核对验收条件并记录结果。",t["id"])
    for t in current:
        if t["source"]==LESSON or t.get("drill"):
            return step("practice" if t["source"]==LESSON else "drills","继续上次练习",
                        "保留原题和作答进度。",t["id"])
    if focus=="auto":
        return step("tasks","从一件实际任务开始","写下要交付的成果，完成后按原定条件核对。")
    groups=state["drills"].get("recall",{}).get("groups",[])
    due=next((g for g in groups if focus in ("auto",g["track"])),None)
    if due:
        return step("drills",due["label"]+" · 到期复习",
                    f'{due["due"]} 道已到期，本轮复习 {len(due["basis"])} 道，先试着独立回答。',
                    target="recall-"+due["track"])
    drills=state["drills"].get("options",[])
    if drills:
        top=next((d for d in drills if d["track"]==focus),drills[0])
        return step("drills",top["label"]+" · "+top["skills"][0],
                    ("已选方向。 " if focus!="auto" else "")+top["reason"],target="track-"+top["track"])
    return step("tasks","查看本机任务","当前没有可用的新题，请核对进度。")


def preview(state,focus,start,goal,planned,due,review,today):
    """Only one independent assessment has a real opening time. Do not invent later dates."""
    options=state["drills"].get("options",[])
    tracks=(["明确交付条件","用对照验证结果","回顾一次返工或复用"] if focus=="auto" else
            [o["label"] for o in options if focus==o["track"]])
    cursor=0
    first=True
    weeks=[]
    for offset in range(4):
        begin=start+offset*7*DAY
        dates=planned if offset==0 else slots(begin,begin,goal,set(),False,due)
        sessions=[]
        for day in sorted(dates):
            if day==due:
                label=review
            elif first:
                label=suggestion(state,focus,today)["label"]
                # A due assessment already has its own slot.
                if due and due<=day:
                    label=tracks[0] if tracks else "练习与回顾"
            elif tracks:
                label=tracks[cursor%len(tracks)]
                cursor+=1
            else:
                label="练习与回顾"
            first=False
            sessions.append(dict(day=day.isoformat(),label=label,review=day==due))
        weeks.append(dict(start=begin.isoformat(),end=(begin+6*DAY).isoformat(),sessions=sessions))
    return weeks


def view(db,scope,state,stamp):
    rows=records(db,scope)
    if not rows:
        return None
    rev=rows[-1]["rev"]
    if not enabled(rows):
        return dict(enabled=False,rev=rev)
    active=cycle(rows)
    today=local_day(stamp)
    first=date.fromisoformat(active[0]["day"])
    if today.isoformat()<active[-1]["day"]:
        return dict(enabled=True,rev=rev,clockError=True)
    days=evidence(state,first,stamp)
    focus="auto"
    rest=False
    ratings={}
    for event in active:
        op=event["op"]
        if op=="rest" and event["day"]==today.isoformat():
            rest=event["value"]=="on"
        elif op=="focus":
            focus=event["value"]
        elif op=="review":
            ratings[(date.fromisoformat(event["day"])-first).days//7-1]=event["value"]
    ordinal=(today-first).days//7
    goal,why=3,"首周安排三个活跃日，每天最多计一次。"
    history=[]
    for i in range(ordinal):
        previous=week(first+7*i*DAY,goal,days,ratings.get(i))
        goal,why=target(previous)
        history.append(previous)
    start=first+ordinal*7*DAY
    current=week(start,goal,days,None)
    done={date.fromisoformat(e["day"]) for e in current["items"]}
    nxt=state["growth"].get("next")
    dueStamp=nxt["due"] if nxt else None
    due=max(local_day(dueStamp),today) if dueStamp else None
    planned=slots(start,today,goal,done,rest,due)
    calendar=[]
    for i in range(7):
        day=start+i*DAY
        status=("done" if day in done else "past" if day<today else "rest" if day==today and rest
                else "planned" if day in planned else "free")
        calendar.append(dict(day=day.isoformat(),status=status,review=day==due))
    next_day=(today+DAY).isoformat()
    midnight=datetime.fromisoformat(next_day).astimezone().isoformat()
    next_step=None
    if not rest and today in planned:
        next_step=suggestion(state,focus,today)
    elif not rest and not done and state["drills"].get("locked"):
        next_step=suggestion(state,focus,today)
    label=nxt["label"] if dueStamp else None
    return dict(enabled=True,rev=rev,version="routine-v1",today=today.isoformat(),midnight=midnight,
                start=first.isoformat(),number=ordinal+1,focus=focus,rest=rest,reason=why,
                current=current,calendar=calendar,history=history[-4:][::-1],next=next_step,
                reviewDue=dueStamp,reviewLabel=label,preview=preview(state,focus,start,goal,planned,due,label,today),
                totalDays=len(days),totalEvents=sum(map(len,days.values())))
