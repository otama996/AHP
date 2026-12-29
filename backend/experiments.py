"""Opt-in seven-day experiments. Keep the plan and check-ins, derive all outcomes."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json

from drill_bank import TRACKS, ACTIONS
from impact import MIN_N
from partner import locked
from routine import evidence
from transfer import match
from weekly import CATEGORIES, MODES

DAY=timedelta(days=1)
SPAN=7*DAY
DDL="""CREATE TABLE IF NOT EXISTS experiments_v1(
 scope TEXT NOT NULL, rev INTEGER NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
 op TEXT NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(scope,rev), UNIQUE(scope,nonce))"""


def rows(db,scope):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='experiments_v1'").fetchone():
        return []
    return db.execute("SELECT * FROM experiments_v1 WHERE scope=? ORDER BY rev",(scope,)).fetchall()


def erase(db,scope):
    if rows(db,scope):
        db.execute("DELETE FROM experiments_v1 WHERE scope=?",(scope,))


def tag(records):
    # A counter alone can be reused after an erase and a fresh start.
    return sha256(records[-1]["nonce"].encode()).hexdigest()[:32] if records else ""


def dependency(method):
    if method=="focus":
        return "focus"
    if method.split(":")[0] in ("work","once","checked","transfer","apply"):
        return "impact"
    return None


def measure(method):
    if method=="field":
        return "实际任务首次验收通过率","前后各至少 3 项完整任务。按验收与返工记录计算，无需答题或填写复盘。"
    if method in TRACKS:
        return "同方向专项新题无提示答对率","两期各至少 3 道新题，复习题不计入。"
    if method=="focus":
        return "每小时手动中断次数","两期各至少 60 分钟且至少 3 段，按相同标准记录每次中断。"
    if method=="plan":
        return "有训练记录的天数","按连续 24 小时分段，每期至少有 1 天记录。未记录不代表没有练习。"
    if method=="transfer":
        return "到期任务回访填写率","按七天回访到期时间归组，两期各至少 3 项曾使用方法的任务。"
    if method=="apply":
        return "关联任务独立应用率","两期各至少 3 项有关联且填写了实际使用情况的任务。"
    if method=="work":
        return "首次验收通过率","两期各至少 3 项任务，任务类型可能不同。"
    metric,kind,mode=method.split(":")
    label={"work":"同类任务耗时中位数","once":"同类任务首次验收通过率","checked":"同类任务独立核验比例"}[metric]
    return label,CATEGORIES[kind]+" · "+MODES[mode]+"。两期各至少 3 项，兼看首次通过和独立核验。"


def proposals(report,state,sessions):
    """Only proposals rebuilt from a current, authorized report can be accepted."""
    if report["locked"]:
        return []
    result=[]
    def add(method,title,action,page,source=None):
        module=dependency(method)
        if module and not report["focus" if module=="focus" else "work"]:
            return
        if method in TRACKS and report["training"]["unavailable"]:
            return
        metric,rule=measure(method)
        spec=dict(method=method,title=title,action=action,page=page,metric=metric,rule=rule,
                  week=report["start"] if source else None)
        refs=[report["refs"][i-1] for i in source["refs"]] if source else []
        content=json.dumps([spec,refs],sort_keys=True)
        baseline=evaluate(spec,state,sessions,datetime.fromisoformat(report["asOf"]),
                          report["asOf"],0,False)["before"]
        preview="开始前七天已有 "+baseline["count"]+"。"
        if not baseline["enough"]:
            preview+="对照记录不足，建议先积累记录，否则结束时可能无法比较。"
        if method in TRACKS:
            option=next(o for o in state["drills"]["options"] if o["track"]==method)
            if option["newCount"]<3:
                preview+="下一轮不足三道新题，复习无法补足样本。"
        result.append(dict(**spec,token=sha256(content.encode()).hexdigest(),preview=preview,
                           section=source["section"] if source else None))
    for item in report["actions"]:
        add(item["method"],item["label"],item["action"],item["page"],item)
    add("field","一次只验证一项改动","固定其他条件，改动前保留一个样本，交付时对照原验收标准。","tasks")
    add("focus","单任务专注","每段先写一个可验收步骤。离开时记录中断，再写下回来的第一步。","focus")
    for group in (report["work"] or {}).get("groups",[]):
        kind,mode=group["kind"],group["approach"]
        add(f"work:{kind}:{mode}","工作效率 · "+group["label"],
            "开始前写清交付物和通过条件，完成后独立核验并记录耗时与轮数。","tasks")
    for key,name in TRACKS.items():
        add(key,name+"专项",ACTIONS[key][0],"drills")
    return sorted(result,key=lambda s:s["method"] in TRACKS)


def sample(method,state,sessions,lo,hi,stamp):
    # Count only items begun and completed in the same half-open window.
    refs=[]
    def inside(start,end):
        return lo<=datetime.fromisoformat(start)<=datetime.fromisoformat(end)<hi and end<=stamp
    def cite(at,detail,t=None,rev=None):
        refs.append(dict(at=at,detail=detail,task=t["id"][:8] if t else None,rev=rev))
    def rate(yes):
        n=len(refs)
        return dict(value=round(100*yes/n,1) if n else None,unit="%",enough=n>=3,
                    count=f"{yes} / {n}",refs=refs),[]
    tasks={t["id"]:t for t in state["tasks"]}
    if method=="field":
        yes=0
        for t in tasks.values():
            if t["source"] not in ("manual","verify-v1") or t["state"]!="done" or not t["events"]:
                continue
            e=t["events"][-1]
            if e["action"]=="finish" and e["rev"]==t["rev"] and inside(t["created"],e["at"]):
                revisions=sum(a["action"]=="revise" for a in t["events"])
                yes+=int(revisions==0)
                cite(e["at"],f"返工 {revisions} 次",t,e["rev"])
        return rate(yes)
    if method in TRACKS:
        yes=0
        for t in tasks.values():
            d=t.get("drill")
            if not d or d["track"]!=method or t["state"]!="done":
                continue
            end=t["events"][-1]
            if not inside(t["created"],end["at"]) or end["action"]!="answer":
                continue
            for a in d["answers"]:
                if not a["fresh"]:
                    continue
                yes+=int(a["correct"] and not a["hinted"])
                detail="用过提示" if a["hinted"] else "独立答对" if a["correct"] else "答错"
                cite(end["at"],a["skill"]+" · "+detail,t,a["rev"])
        return rate(yes)
    if method=="focus":
        seconds=interruptions=0
        for s in sessions:
            if inside(s["started"],s["ended"]) and s["elapsed"]>=1:
                seconds+=int(s["elapsed"])
                interruptions+=s["interruptions"]
                cite(s["ended"],f'第 {s["seq"]} 段 · {int(s["elapsed"])} 秒 · {s["interruptions"]} 次中断')
        return dict(value=round(interruptions*3600/seconds,2) if seconds>=3600 else None,unit=" 次/小时",
                    count=f"{len(refs)} 段 · {seconds//60} 分钟",enough=seconds>=3600 and len(refs)>=3,refs=refs),[]
    if method=="plan":
        days=set()
        for entries in evidence(state,date.min,stamp,include_work=False).values():
            for item in entries:
                t=tasks[item["task"]]
                at=t["events"][-1]["at"]
                if inside(at,at):
                    index=(datetime.fromisoformat(at)-lo).days+1
                    days.add(index)
                    cite(at,f"第 {index} 天完成",t,item["rev"])
        return dict(value=len(days),unit=" 天",count=f"{len(refs)} 条记录",enough=bool(days),refs=refs),[]
    group=[]
    yes=0
    for item in state["impact"]["items"]:
        t=tasks[item["task"]]
        at=item["at"]
        note=item["note"]
        link=t.get("transfer",{}).get("available")
        if method=="transfer":
            at=item["dueAt"]
            if not (link and note and note.get("applied") in ("alone","guided") and inside(at,at)):
                continue
            done=note["reuse"]!="unknown"
            yes+=int(done)
            detail="已回访" if done else "未回访"
        elif not inside(t["created"],at):
            continue
        elif method=="apply":
            if not link or not note or note.get("applied","unknown")=="unknown":
                continue
            yes+=int(note["applied"]=="alone")
            detail={"alone":"独立应用","guided":"提示后应用","no":"未应用"}[note["applied"]]
        else:
            detail=f'返工 {item["revisions"]} 次'
            if method!="work":
                if not note or method.split(":",1)[1]!=f'{note["kind"]}:{note["approach"]}':
                    continue
                group.append(item)
                checked={"yes":"已核验","no":"未核验","unknown":"核验未填"}[note["checked"]]
                detail+=f' · {note["minutes"] or "—"} 分钟 · {note["turns"] or "—"} 轮 · {checked}'
            yes+=int(not item["revisions"])
        cite(at,detail,t,item["rev"])
    return rate(yes)[0],group

def evaluate(spec,state,sessions,start,stamp,used,finished):
    method=spec["method"]
    before,a=sample(method,state,sessions,start-SPAN,start,stamp)
    after,b=sample(method,state,sessions,start,start+SPAN,stamp)
    guard=False
    extra=None
    if ":" in method:
        primary,kind,mode=method.split(":")
        comparison=match(a,b,kind,mode,MIN_N)
        for sample_data,side in ((before,"before"),(after,"after")):
            row=comparison[side]
            n=len(row["ids"])
            metric=row["minutes" if primary=="work" else primary]
            necessary=("checked","minutes") if primary=="work" else ("checked","once")
            sample_data.update(value=metric["value"],unit=" 分钟" if primary=="work" else "%",
                count=f'有效 {metric["n"]} / {n} 项',
                enough=all(row[k]["n"]>=MIN_N and row[k]["n"]*3>=n*2 for k in necessary))
            sample_data["quality"]={k:row[k]["value"] for k in ("once","checked","turns")}
        guard=any(comparison["delta"].get(k,0)<0 for k in ("once","checked"))
        if primary=="work" and finished and used>=3 and before["enough"] and after["enough"]:
            extra=comparison["status"]
    diff=None
    if not finished:
        status="观察中，满七天后再比较。"
    elif not (before["enough"] and after["enough"]):
        status="样本不足，保留记录，暂不判断变化。"
    elif used<3:
        status="记录采用方法不足三天，暂不判断变化。"
    else:
        diff=round(after["value"]-before["value"],2)
        lower=method=="focus" or method.startswith("work:")
        if guard:
            status="验收或核验比例下降，先复查质量。"
        elif not diff:
            status="两期记录相同，可换一种方法再观察。"
        elif (diff<0)==lower:
            status="观察到预期方向的变化，建议换一批任务复核。"
        else:
            status="变化与预期相反，建议复核条件再调整。"
    return dict(before=before,after=after,delta=diff,status=status,extra=extra)


def series(records):
    groups=[]
    for row in records:
        if row["op"]=="start":
            groups.append([])
        groups[-1].append(row)
    return groups


def view(db,scope,state,sessions,stamp):
    records=rows(db,scope)
    if not records:
        return None
    base=dict(rev=records[-1]["rev"],tag=tag(records))
    try:
        return dict(**base,**project(records,state,sessions,stamp))
    except (KeyError,TypeError,IndexError,ValueError,OverflowError):
        # A damaged optional experiment must not block ordinary training or deletion.
        return dict(**base,entries=[],unavailable=True,clockError=False)


def project(records,state,sessions,stamp):
    now=datetime.fromisoformat(stamp)
    clock_error=stamp<records[-1]["at"]
    restricted=locked(state["tasks"])
    result=[]
    for group in reversed(series(records)):
        first,last=group[0],group[-1]
        spec=json.loads(first["payload"])
        if not all(isinstance(spec[k],str) for k in ("method","title","action","metric","rule")) or (
                spec["page"] not in ("tasks","impact","focus","routine","drills")):
            raise ValueError("Invalid trial")
        start=datetime.fromisoformat(first["at"])
        stop=start+SPAN
        cancelled=last["op"]=="stop"
        active=not cancelled and now<stop
        slots=[None]*7
        for row in group[1:]:
            if row["op"]=="mark":
                slot=(datetime.fromisoformat(row["at"])-start).days
                if not 0<=slot<7 or row["payload"] not in ("yes","no","skip"):
                    raise ValueError("Invalid check-in")
                slots[slot]=row["payload"]
        day=max(0,min((now-start).days,6))
        item=dict(start=first["at"],end=stop.isoformat(),active=active,cancelled=cancelled,
                  slots=slots,day=day,used=slots.count("yes"),number=first["rev"])
        source=dependency(spec["method"])
        if restricted:
            item["notice"]="独立测评结束后再查看实验。"
        elif clock_error:
            item["notice"]="本机时间早于已有记录，请核对系统时间。"
        elif source and not state[source]["enabled"]:
            item["notice"]="相关模块已停用，结果暂不可见。"
        elif (spec["method"] in (*TRACKS,"plan","apply","transfer") and
              (state["drills"].get("unavailable") or state["growth"].get("unavailable"))):
            item["notice"]="相关训练记录未通过校验，结果暂不可用。"
        else:
            item["spec"]=spec
            if not cancelled:
                item["result"]=evaluate(spec,state,sessions,start,stamp,item["used"],not active)
        if active and not clock_error:
            item["next"]=(start+(day+1)*DAY).isoformat()
        result.append(item)
    return dict(entries=result,clockError=clock_error)


def interrupt(db,scope,stamp,module=None,*,clear=False):
    records=rows(db,scope)
    if not records:
        return
    if records[0]["op"]!="start":
        return
    for group in series(records):
        head=group[0]
        if module:
            try:
                if dependency(json.loads(head["payload"])["method"])!=module:
                    continue
            except (KeyError,TypeError,ValueError,AttributeError):
                continue
        if clear:
            db.execute("DELETE FROM experiments_v1 WHERE scope=? AND rev BETWEEN ? AND ?",
                       (scope,head["rev"],group[-1]["rev"]))
        elif (group[-1]["rev"]==records[-1]["rev"] and group[-1]["op"]!="stop"
              and datetime.fromisoformat(stamp)<datetime.fromisoformat(head["at"])+SPAN):
            db.execute("INSERT INTO experiments_v1 VALUES (?,?,?,?,?,?,?)",
                       (scope,records[-1]["rev"]+1,"_stop"+str(head["rev"]),"","stop",max(stamp,records[-1]["at"]),""))


def write(db,scope,c,digest,stamp,load):
    if not c.nonce or c.title or c.criterion:
        raise ValueError("Unexpected experiment fields")
    records=rows(db,scope)
    prior=next((r for r in records if r["nonce"]==c.nonce),None)
    if prior:
        if prior["digest"]!=digest:
            raise ValueError("Reused experiment request")
        return
    if c.rev!=(records[-1]["rev"] if records else 0) or c.task!=tag(records):
        raise ValueError("Stale experiment revision")
    op=c.action.removeprefix("trial_")
    if op=="clear" and c.value=="erase-trials" and not c.plan:
        erase(db,scope)
        return
    if records and records[-1]["at"]>stamp:
        raise ValueError("Check clock")
    current_view=load(None)["trials"] if records else None
    if current_view and current_view.get("unavailable"):
        raise ValueError("Check experiment records")
    current=series(records)[-1] if records else []
    elapsed=datetime.fromisoformat(stamp)-datetime.fromisoformat(current[0]["at"]) if current else SPAN
    active=elapsed<SPAN and current[-1]["op"]!="stop"
    payload=""
    if op=="start" and not active and c.plan:
        report=load(c.plan)
        spec=next((x for x in report["proposals"] if x["token"]==c.value),None)
        if report["start"]!=c.plan or not spec:
            raise ValueError("Proposal changed")
        payload=json.dumps({k:v for k,v in spec.items() if k not in ("preview","token")},ensure_ascii=False)
        db.execute(DDL)
    elif op=="stop" and active and not c.value and not c.plan:
        pass
    elif op=="mark" and active and c.value in ("yes","no","skip") and c.plan==str(elapsed.days):
        item=current_view["entries"][0]
        if item.get("notice"):
            raise PermissionError
        payload=c.value
    else:
        raise ValueError("Invalid experiment change")
    db.execute("INSERT INTO experiments_v1 VALUES (?,?,?,?,?,?,?)",
               (scope,c.rev+1,c.nonce,digest,op,stamp,payload))
