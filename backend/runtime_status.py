"""Read-only M19 projection. No transcript source, native memory or model access."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tomllib

import advice_review
import companion
import contextual
import fieldwork
import first_work
import global_access as hub
import long_term
import register_global
import register_coach
import work_check
import work_signals

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"work_ready", "work_start", "work_step"}
PROJECT = TOOLS | {"coach_status", "coach_respond", "partner_guide", "work_guide", "work_observe"}
ERRORS = (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError)


def read(path):
    if not path.is_absolute() or str(path).startswith(("\\\\","//")):
        raise ValueError("Local files only")
    if path.exists() and (not path.is_file() or path.stat().st_size > 2_000_000):
        raise ValueError("Unexpected file")
    return register_global.checked(path)


def probe(global_mode, manifest, version):
    # Never run a command, interpreter or path taken from configuration files.
    script = ROOT/"backend"/("global_bridge.py" if global_mode else "coach_bridge.py")
    args = [sys.executable, "-E", "-s", "-u", str(script)]
    if global_mode:
        args += [str(manifest), version]
    request = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=name))+"\n"
                      for i,name in enumerate(("initialize","ping","tools/list"),1))
    env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR","TEMP","TMP","PATH")}
    try:
        p = subprocess.run(args,cwd=ROOT,env=env,input=request,text=True,encoding="utf8",
                           stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=3,check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        a,b,c = [json.loads(line) for line in p.stdout.splitlines()]
        names = [t["name"] for t in c["result"]["tools"]]
        expected = TOOLS if global_mode else PROJECT
        if ([a["id"],b["id"],c["id"]]==[1,2,3] and a["result"]["serverInfo"]["name"]=="ahp"
                and b["result"]=={} and set(names)==expected and len(names)==len(expected)):
            return len(names)
    except (*ERRORS, subprocess.SubprocessError):
        pass
    return 0


def installation(root, home, global_mode, test=False):
    result = dict(server="unknown", hook="unknown", skill="unknown", tools=None)
    if not home:
        return result
    folder = "ahp-global" if global_mode else "ahp-coach"
    config, hooks, skill, manifest = register_global.targets(home,Path.home())
    script = root/"backend"/("global_bridge.py" if global_mode else "coach_bridge.py")
    python = Path(sys.executable)
    version = ""
    if not global_mode:
        skill = root/".agents"/"skills"/folder/"SKILL.md"
    try:
        body = read(skill)
        reference = read(ROOT/"integrations"/folder/"SKILL.md")
        result["skill"] = "missing" if body is None else "ok" if body==reference else "changed"
    except ERRORS:
        pass
    if global_mode:
        try:
            raw = read(manifest)
            result["manifest"] = "missing" if raw is None else "changed"
            if raw:
                record = json.loads(raw,object_pairs_hook=register_global.unique)
                if re.fullmatch("[0-9a-f]{32}",record["version"]):
                    version = record["version"]
                    if record["skill"] == sha256(read(skill) or b"").hexdigest():
                        result["manifest"] = "ok"
        except ERRORS:
            result["manifest"] = "unknown"
    args = ["-u",str(script)]
    if global_mode:
        args = ["-E","-s",*args,str(manifest),version]
    valid = not global_mode or bool(version)
    try:
        text = (read(config) or b"").decode("utf-8-sig")
        cfg = tomllib.loads(text)
        service = cfg.get("mcp_servers",{}).get("ahp_global" if global_mode else "ahp")
        if service is None:
            result["server"] = "missing"
        elif service.get("enabled") is False:
            result["server"] = "disabled"
        else:
            match = (valid and service.get("command")==str(python) and service.get("cwd")==str(root)
                     and service.get("args")==args and script.is_file() and not script.is_symlink()
                     and not (set(service) - {"command","args","cwd","enabled"}))
            result["server"] = "ok" if match else "changed"
        if global_mode and valid and result["manifest"]=="ok" and text.count(record["block"])!=1:
            result["manifest"]="changed"
    except ERRORS:
        pass
    try:
        group = json.loads(read(hooks) or b"{}",object_pairs_hook=register_global.unique).get("hooks",{})
        items = group.get("SessionStart",[])
        expected = register_coach.startup_entry(python,script)
        if global_mode and valid:
            expected = register_global.startup_entry(python,script,manifest,version)
            if "checks" in record:
                result["checks"]="changed"
                if set(record["checks"])==set(register_global.CHECKS) and all(
                    isinstance(group.get(name),list) and
                    group[name].count(register_global.check_entry(expected,name))==1
                    for name in register_global.CHECKS):
                    result["checks"]="ok"
            if "activity" in record:
                activity=group.get(register_global.ACTIVITY,[])
                result["activity"]="changed"
                if (result.get("checks")=="ok" and isinstance(activity,list)
                        and set(record["activity"])=={register_global.ACTIVITY}
                        and [e for e in activity if script.name in str(e)]==[
                            register_global.check_entry(expected,register_global.ACTIVITY)]):
                    result["activity"]="ok"
        if isinstance(items,list):
            exact = valid and items.count(expected)==1
            result["hook"] = "ok" if exact else "changed" if script.name in str(items) else "missing"
            if global_mode and valid and result["manifest"]=="ok" and record["entry"]!=expected:
                result["manifest"]="changed"
    except ERRORS:
        pass
    if test and root==ROOT and result["server"]=="ok":
        result["tools"] = probe(global_mode,manifest,version)
    return result


def registrations(test=False):
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    return dict(project=installation(ROOT,ROOT/".codex",False,test),
                user=installation(ROOT,home,True,test))


def trial_check(external):
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex") if external else ROOT/".codex"
    status = installation(ROOT,home,external,test=True)
    required = ["server","hook","skill"] + (["manifest"] if external else [])
    missing = [k for k in required if status.get(k)!="ok"]
    if not missing and not status.get("tools"):
        missing.append("tools")
    return dict(ready=not missing, issues=missing)


def mirror(db,scope,worker):
    if not hub.exists(db,"hub_runs"):
        return None
    row=db.execute("SELECT run,started,finished,status,summary FROM hub_runs WHERE scope=?", (scope,)).fetchone()
    if not row:
        return None
    threads,archived,skipped,assistant=db.execute("""SELECT count(*),coalesce(sum(archived),0),
        coalesce(sum(skipped),0),coalesce(sum(assistant),0) FROM hub_threads WHERE scope=?""",(scope,)).fetchone()
    n,projects,with_text,excluded=db.execute("""SELECT count(*),count(DISTINCT t.project),
        count(DISTINCT t.thread),coalesce(sum(p.excluded),0) FROM hub_messages m
        JOIN hub_threads t USING(scope,thread) JOIN hub_projects p USING(scope,project)
        WHERE m.scope=?""",(scope,)).fetchone()
    progress=worker.snapshot(scope,row["run"]) if worker and row["status"]=="running" else None
    status=row["status"]
    if status=="running" and not progress:
        status="unconfirmed"
    if status not in ("running","unconfirmed","failed","ok"):
        status="unknown"
    saved=json.loads(row["summary"])
    last={k:saved[k] for k in ("new","edited","removed","unchanged","scanned","excluded","overlap")
          if type(saved.get(k)) is int and saved[k]>=0}
    return dict(status=status,started=row["started"],finished=row["finished"],progress=progress,
                threads=threads,archived=archived,filtered=skipped,assistant=assistant,messages=n,
                projects=projects,withText=with_text,excludedMessages=excluded,last=last)


def coaching(db,scope,flags,policy,stamp):
    now=datetime.fromisoformat(stamp)
    ctx=fieldwork.settings(db,scope)
    drafts=companion.settings(db,scope)
    memory=long_term.policy(db,scope)
    scene=contextual.state(db,scope)
    locked=fieldwork.assessing(db,scope)
    active=excluded=linked=0
    coverage=None
    if policy["tag"]:
        excluded=db.execute("SELECT count(*) FROM hub_projects WHERE scope=? AND excluded=1",(scope,)).fetchone()[0]
        if policy["live"] and not policy["paused"]:
            active=db.execute("""SELECT count(*) FROM hub_sessions JOIN hub_projects USING(scope,project)
                WHERE scope=? AND expires>? AND excluded=0""",(scope,stamp)).fetchone()[0]
            rows=db.execute("""SELECT r.session,d.log FROM hub_routes r JOIN hub_sessions s
                ON s.scope=r.scope AND s.project=r.project AND s.session=r.session
                JOIN companion_drafts_v1 d ON d.scope=r.scope AND d.id=r.draft
                JOIN hub_projects p ON p.scope=r.scope AND p.project=r.project
                WHERE r.scope=? AND d.handle IS NOT NULL AND s.expires>? AND p.excluded=0""",
                (scope,stamp))
            seen=set()
            buckets=dict(started=0,tested=0,delivered=0,other=0,invalid=0)
            for session,raw in rows:
                linked+=1
                if locked:
                    continue
                seen.add(session)
                try:
                    timeline,_=work_check.inspect(raw,False,stamp)
                    marks=work_signals.current(timeline)["marks"]
                    last_event=timeline[-1]["event"]
                    if "deliver" in marks:
                        buckets["delivered"]+=1
                    elif "tested" in marks:
                        buckets["tested"]+=1
                    elif last_event=="request":
                        buckets["started"]+=1
                    else:
                        buckets["other"]+=1
                except ERRORS:
                    buckets["invalid"]+=1
            if active and not locked:
                coverage=dict(withDraft=len(seen),**buckets)
    pending=0
    last=None
    if drafts["tag"]:
        pending,last=db.execute("""SELECT count(*),max(json_extract(log,'$[#-1].at'))
            FROM companion_drafts_v1 WHERE scope=?""",(scope,)).fetchone()
    promoted,approved,at=db.execute("""SELECT count(*),count(o.task),max(json_extract(a.payload,'$.timeline[#-1].at'))
        FROM tasks t JOIN events a ON t.scope=a.scope AND a.task=t.id AND a.rev=1 AND a.origin='codex'
        LEFT JOIN events e ON t.scope=e.scope AND t.id=e.task AND e.rev=t.rev AND t.state='done'
            AND e.action='finish' AND e.origin='app'
        LEFT JOIN outcomes o ON o.scope=e.scope AND o.task=e.task AND o.rev=e.rev
            AND o.result='finish' AND o.kind='self_report' WHERE t.scope=?""",(scope,)).fetchone()
    last=max((x for x in (last,at) if x and work_check.instant(x)<=now),default=None)
    offered=tracked=0
    if scene["enabled"] and not locked:
        follow=advice_review.enabled(db,scope)
        join="LEFT JOIN scene_cases c ON c.scope=s.scope AND c.offer=s.id" if follow else ""
        offered,tracked=db.execute(f"""SELECT count(*),{"count(c.offer)" if follow else "0"}
            FROM scene_offers s {join} WHERE s.scope=? AND s.event IS NOT NULL AND s.at>? AND s.at<=?
            AND (s.project='' OR ?=0)""",(scope,(now-timedelta(days=28)).isoformat(),stamp,policy["paused"])).fetchone()
    trial=first_work.current(db,scope)
    turns=None
    pending_hooks=None
    tool_activity=None
    local_activity=None
    if active and not locked and not trial and drafts["enabled"] and hub.exists(db,"hub_turn_checks"):
        turns,pending_hooks,tool_activity=hub.turn_check.summary(db,scope,stamp,seen)
        if hub.exists(db,"hub_tool_activity"):
            local_activity=hub.turn_check.activity_summary(db,scope,stamp)
    return dict(turns=turns,pendingHooks=pending_hooks,toolActivity=tool_activity,localActivity=local_activity,
                coverage=coverage,first=first_work.phase(db,scope,trial,stamp),firstExternal=bool(trial and trial["project"]),
                projectAuto=bool(ctx["auto"]),dialogue=ctx["mode"],share=flags["share"],
                preferences=bool(flags["hooks"]),companion=bool(drafts["enabled"]),muted=bool(drafts["muted"]),
                globalLive=bool(policy["live"]),sessions=active,linked=linked,excluded=excluded,assessment=locked,
                drafts=pending,promoted=promoted,approved=approved,lastDraft=last,memory=bool(memory["enabled"]),
                activity=bool(memory["activity"]),scene=bool(scene["enabled"]),
                quiet=bool(scene["until_at"] and datetime.fromisoformat(scene["until_at"])>now),
                tracking=advice_review.enabled(db,scope),offered=offered,tracked=tracked)


def snapshot(store,worker,stamp,*,test=False,isolated=False,since=None):
    if since is not None:
        work_check.window(stamp, since)
    result=dict(version=1,at=stamp,worker=bool(worker and worker.thread.is_alive() and not worker.stop.is_set()),
                registration=None if isolated else registrations(test),database="absent",sync=0,paused=False,
                history=None,coach=None)
    if not store.path.is_file():
        return result
    try:
        with store.tx(readonly=True) as db:
            scope=store.scope
            flags=store.settings(db)
            policy=hub.policy(db,scope)
            data=coaching(db,scope,flags,policy,stamp) if flags["enabled"] else None
            if data:
                data["check"]=work_check.summarize(db,scope,stamp,since,data,policy["paused"])
            result.update(database="ok",coach=data,history=mirror(db,scope,worker),
                          sync=policy["sync"],paused=bool(policy["paused"]))
    except (*ERRORS,sqlite3.Error):
        result["database"]="unavailable"
    return result
