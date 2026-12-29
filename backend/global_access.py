"""Per-owner policy and short-lived Codex session grants. No message bodies here."""
from datetime import datetime,timedelta
from hashlib import sha256
import os
from pathlib import Path
from uuid import uuid4

import companion
import contextual
import fieldwork
import first_work
import review_queue
import turn_check

DDL=(
"""CREATE TABLE IF NOT EXISTS hub_policy(
 scope TEXT PRIMARY KEY,tag TEXT NOT NULL,live INTEGER NOT NULL,paused INTEGER NOT NULL,
 sync INTEGER NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS hub_projects(
 scope TEXT,project TEXT,label TEXT,excluded INTEGER NOT NULL,
 PRIMARY KEY(scope,project))""",
"""CREATE TABLE IF NOT EXISTS hub_sessions(
 scope TEXT,session TEXT,project TEXT,token TEXT,expires TEXT,seed TEXT,
 PRIMARY KEY(scope,session),UNIQUE(scope,token))""",
"""CREATE TABLE IF NOT EXISTS hub_routes(
 scope TEXT,draft TEXT,session TEXT,project TEXT,PRIMARY KEY(scope,draft),
 FOREIGN KEY(scope,draft) REFERENCES companion_drafts_v1(scope,id) ON DELETE CASCADE)""",
)


def uid():
    return uuid4().hex


def key(*parts):
    return sha256("\0".join(parts).encode("utf8")).hexdigest()


def project_root(path):
    if not isinstance(path,str) or not Path(path).is_absolute():
        raise ValueError("No working directory")
    path=path.removeprefix("\\\\?\\")
    if path.startswith(("\\\\","//")) or not Path(path).is_absolute():
        raise ValueError("Local working directory required")
    p=Path(path).resolve()
    return next((x for x in (p,*p.parents) if (x/".git").exists()),p)


def identity(root,scope):
    return key(scope,os.path.normcase(str(root)))[:32],root.name[:70] or "本机根目录"


def project(path,scope):
    return identity(project_root(path),scope)


def exists(db,table="hub_policy"):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())


def policy(db,scope):
    if exists(db):
        row=db.execute("SELECT tag,live,paused,sync FROM hub_policy WHERE scope=?",(scope,)).fetchone()
        if row:
            return dict(row)
    return dict(tag="",live=0,paused=0,sync=0)


def remember(db,scope,pid,label):
    db.execute("INSERT OR IGNORE INTO hub_projects VALUES(?,?,?,0)",(scope,pid,label))
    return not db.execute("SELECT excluded FROM hub_projects WHERE scope=? AND project=?",(scope,pid)).fetchone()[0]


def detach(db,scope,pid=None):
    if exists(db,"companion_drafts_v1"):
        if exists(db,"delivery_cues_v1"):
            db.execute("""DELETE FROM delivery_cues_v1 WHERE scope=? AND draft IN
                (SELECT draft FROM hub_routes WHERE scope=? AND (? IS NULL OR project=?))""",
                (scope,scope,pid,pid))
        db.execute("""UPDATE companion_drafts_v1 SET handle=NULL WHERE scope=? AND id IN
          (SELECT draft FROM hub_routes WHERE scope=? AND (? IS NULL OR project=?))""",(scope,scope,pid,pid))
    db.execute("DELETE FROM hub_sessions WHERE scope=? AND (? IS NULL OR project=?)",(scope,pid,pid))


def block(db, scope, pid):
    trial = first_work.current(db, scope)
    if trial and pid == (trial["project"] or project(str(first_work.ROOT), scope)[0]):
        first_work.close(db, scope)
    detach(db, scope, pid)
    contextual.withdraw(db, scope, project=pid)


def manage(db, scope, op, pid, value):
    """An empty label on an excluded row retains the block without the directory name."""
    if not pid or pid == project(str(first_work.ROOT), scope)[0]:
        raise PermissionError
    row = db.execute("SELECT label,excluded FROM hub_projects WHERE scope=? AND project=?",
                     (scope, pid)).fetchone()
    if not row:
        raise ValueError("Unknown project")
    if op == "remove" and row["label"] and value == "remove-and-block":
        db.execute("UPDATE hub_projects SET label='',excluded=1 WHERE scope=? AND project=?", (scope, pid))
        block(db, scope, pid)
        return
    if row["label"] or not row["excluded"]:
        raise PermissionError
    if op == "restore" and value:
        from onboarding import directory
        try:
            match, label = identity(directory(value), scope)
        except (OSError, RuntimeError, ValueError):
            raise ValueError("Check local directory") from None
        if match != pid:
            raise ValueError("Directory does not match")
        db.execute("UPDATE hub_projects SET label=? WHERE scope=? AND project=?", (label, scope, pid))
        return
    if op == "drop_copy" and value == "delete-project-copy" and exists(db, "hub_threads"):
        # The scoped foreign key deletes only this project's mirrored messages.
        if db.execute("DELETE FROM hub_threads WHERE scope=? AND project=?", (scope, pid)).rowcount:
            return
    raise ValueError("Invalid project operation")


def stop(db,scope,*,erase=False,all_access=False):
    if not policy(db,scope)["tag"]:
        return
    detach(db,scope)
    if erase:
        for table in ("hub_routes","hub_projects","hub_policy","hub_messages","hub_threads","hub_runs"):
            if exists(db,table):
                db.execute(f"DELETE FROM {table} WHERE scope=?",(scope,))
    else:
        db.execute("UPDATE hub_policy SET live=0,tag=?,sync=CASE WHEN ? THEN 0 ELSE sync END WHERE scope=?",
                   (uid(),all_access,scope))


def change(db,scope,c):
    import ai_scores
    cfg=policy(db,scope)
    if c.plan!=cfg["tag"] or not c.nonce or c.rev or c.criterion or c.title:
        raise ValueError("Refresh settings")
    if not cfg["tag"]:
        db.execute(companion.DRAFTS)
        for stmt in DDL:
            db.execute(stmt)
    op=c.action.removeprefix("global_")
    if op in ("live","paused","sync") and not c.task and c.value in ("on","off"):
        if op=="live" and c.value=="on":
            if not companion.settings(db,scope)["enabled"] or fieldwork.allowed(db,scope)["mode"]!="track":
                raise PermissionError
        cfg[op]=int(c.value=="on")
        if (op=="live" and not cfg["live"]) or (op=="paused" and cfg["paused"]):
            detach(db,scope)
            first_work.close(db,scope,external=True)
    elif op=="once" and not c.task and not c.value and not cfg["sync"] and not cfg["paused"]:
        cfg["sync"]=2
    elif op in ("remove","restore","drop_copy"):
        manage(db,scope,op,c.task,c.value)
        if op=="drop_copy":
            ai_scores.erase(db,scope,project=c.task)
    elif op in ("exclude","include"):
        if c.value and op=="exclude" and not c.task:
            pid,label=project(c.value,scope)
            remember(db,scope,pid,label)
        elif c.task and not c.value:
            pid=c.task
        else:
            raise ValueError
        if not db.execute("UPDATE hub_projects SET excluded=? WHERE scope=? AND project=? AND label<>''",
                          (int(op=="exclude"),scope,pid)).rowcount:
            raise ValueError
        if op=="exclude":
            block(db,scope,pid)
    elif op=="purge" and not c.task and c.value=="delete-sync":
        cfg["sync"]=0
        ai_scores.erase(db,scope)
        first_work.close(db,scope,external=True)
        for table in ("hub_messages","hub_threads","hub_runs"):
            if exists(db,table):
                db.execute(f"DELETE FROM {table} WHERE scope=?",(scope,))
        db.execute("""DELETE FROM hub_projects WHERE scope=? AND excluded=0
            AND project NOT IN (SELECT project FROM hub_sessions WHERE scope=?)
            AND project NOT IN (SELECT project FROM hub_routes WHERE scope=?)""",(scope,scope,scope))
    else:
        raise ValueError("Invalid global command")
    if cfg["sync"]==2 and op!="once":
        cfg["sync"]=0
    db.execute("INSERT OR REPLACE INTO hub_policy VALUES(?,?,?,?,?)",
               (scope,uid(),cfg["live"],cfg["paused"],cfg["sync"]))


def view(db,scope):
    import codex_sync
    cfg=policy(db,scope)
    cfg["history"]=codex_sync.status(db,scope)
    cfg["projects"]=[]
    cfg["removed"]=[]
    if cfg["tag"]:
        local=project(str(first_work.ROOT),scope)[0]
        counts=dict(db.execute("SELECT project,count(*) FROM hub_threads WHERE scope=? GROUP BY project",
                               (scope,))) if exists(db,"hub_threads") else {}
        for r in db.execute("SELECT project,label,excluded FROM hub_projects WHERE scope=? ORDER BY excluded DESC,label,project",(scope,)):
            pid=r["project"]
            if r["excluded"] and not r["label"]:
                cfg["removed"].append(dict(project=pid,threads=counts.get(pid,0)))
            else:
                cfg["projects"].append(dict(r,local=pid==local))
    return cfg


def label_drafts(db,scope,data,stamp):
    gaps={}
    if data["drafts"] and exists(db,"hub_routes"):
        labels={r["draft"]:(r["label"] or "已移除项目")+" · "+r["project"][:6] for r in db.execute(
            "SELECT draft,label,project FROM hub_routes JOIN hub_projects USING(scope,project) WHERE scope=?",(scope,))}
        # A session can contain several unrelated tasks. Flag the gap, never infer a delivery.
        if data["enabled"] and exists(db,"hub_turn_checks"):
            gaps={r[0]:(r[1],r[2]) for r in db.execute("""SELECT r.draft,r.session,c.turn_hash FROM hub_routes r
                JOIN hub_sessions s USING(scope,project,session)
                JOIN hub_projects p USING(scope,project)
                JOIN hub_turn_checks c USING(scope,session)
                WHERE r.scope=? AND s.expires>? AND p.excluded=0 AND (c.turn_hash='' OR c.turn_hash LIKE 's:%')
                  AND c.stage LIKE 'stopOnly%'""",(scope,stamp))}
        for draft in data["drafts"]:
            if draft["id"] in labels:
                draft["project"]=labels[draft["id"]]
            if draft["id"] in gaps and draft.get("progress") and draft["state"]=="active":
                draft["unmatchedStop"]=True
    review_queue.annotate(data,gaps,stamp)
    review_queue.controls(db,scope,data,gaps,stamp)
    return data


def permitted(store,db):
    cfg=policy(db,store.scope)
    if (cfg["paused"] or not cfg["live"] or not store.settings(db)["enabled"]
        or not companion.settings(db,store.scope)["enabled"] or fieldwork.allowed(db,store.scope)["mode"]!="track"):
        raise PermissionError


def launch(store,event,root,stamp,*,checks=False):
    if (event.get("hook_event_name")!="SessionStart" or event.get("source") not in ("startup","resume")
        or event.get("agent_id") or not store.path.is_file()):
        return {}
    sid=event.get("session_id")
    if not isinstance(sid,str) or not sid or len(sid)>200:
        return {}
    scope=store.scope
    with store.tx() as db:
        trial=first_work.current(db,scope)
        if trial:
            if not trial["project"] or first_work.phase(db,scope,trial,stamp) in ("expired","paused"):
                return {}
        else:
            permitted(store,db)
        pid,label=project(event.get("cwd"),scope)
        if pid==project(str(root),scope)[0]:
            return {}  # Existing project server owns AHP itself.
        session=key(scope,pid,sid)
        if trial:
            credential=first_work.launch(db,scope,pid,session,stamp)
            if not credential:
                return {}
        else:
            if not remember(db,scope,pid,label):
                return {}
            credential=uid()
            expires=(datetime.fromisoformat(stamp)+timedelta(hours=24)).isoformat()
            db.execute("DELETE FROM hub_sessions WHERE scope=? AND expires<=?",(scope,stamp))
            db.execute("INSERT OR REPLACE INTO hub_sessions VALUES(?,?,?,?,?,?)",
                       (scope,session,pid,key(credential),expires,uid()))
            if checks:
                turn_check.expect(db,scope,session)
        intro="AHP 仅试用一项任务，最长 24 小时。" if trial else "用户已开启 AHP 跨项目持续伴随。"
        if not trial and event.get("source")=="resume":
            intro+=("这是恢复的会话，请仅用本次新凭据。若继续上次中断的同一交付，"
                    "沿用当前上下文中已知的 handle 和最新 rev，实际完成后在最终答复前调用 work_step。"
                    "无法确认对应草稿时不要重复建单或猜测。")
        return {"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":
            intro+"请在开工前判断本轮是否有明确的新交付要求，无需用户再次提及 AHP。"
            "只读核验并交付检查结果、对照表或清单也属于交付（kind=review）。仅向本机 AHP 记录步骤，不修改项目文件。"
            "普通问答、假设、敏感内容、归属不明、用户拒绝或禁止记录时跳过。\n"
            "本会话专用 ahp_global 工具，每次附带 session="+credential+
            "。禁止展示或转发凭据，不传正文、路径、项目名或身份资料。\n"
            "1. 有新交付时，在开始检查或制作前先调用 ahp_global 的 work_ready，"
            "再用返回的 ticket 调用 work_start。kind 选 review 核验、build 开发、fix 修复、compare 方案对比、write 制作。\n"
            "2. 同一任务不重复建单。每一步用同一 handle 和最新 rev 调 work_step。"
            "如本轮实际完成检查并交付检查结果，最终答复前用 event=tested_and_deliver 一次提交两步。"
            "只完成检查尚未交付才单记 tested。已记录过检查或未做检查时交付只记 deliver。"
            "旧版工具无合并选项时分两次记录。助手自测不能代替用户验收。\n"
            "3. 仅用户实际比较解释 compare、暂停 pause、恢复 resume、亲自核验 verify、返工 change、明确通过 accept 时才记相应事件。"
            "仅在返回 suggestion 时自然融入一次建议。若提示复查，用当前任务的实际输入和预期结果写一句，"
            "不照抄提示、不要求答题或回工作台。工具拒绝或失败时静默跳过，继续原任务。"}}


def submit(name,args,call):
    """Expand only an explicitly reported pair, inside the caller's transaction."""
    if name!="work_step" or args.get("event")!="tested_and_deliver":
        return call(args)
    tested=call(dict(args,event="tested"))
    delivered=call(dict(args,event="deliver",rev=tested["rev"]))
    if "suggestion" in tested:
        delivered.setdefault("suggestion",tested["suggestion"])
    return delivered


def invoke(store,name,args,stamp,*,context=None):
    if not store.path.is_file() or not isinstance(args,dict) or name not in ("work_ready","work_start","work_step"):
        raise PermissionError
    args=args.copy()
    token=args.pop("session",None)
    if not isinstance(token,str) or len(token)!=32:
        raise PermissionError
    scope=store.scope
    with store.tx() as db:
        if first_work.current(db,scope) and store.settings(db)["enabled"]:
            return submit(name,args,lambda data: first_work.invoke(db,scope,name,data,stamp,token=token))
        permitted(store,db)
        grant=db.execute("""SELECT session,project,seed FROM hub_sessions JOIN hub_projects USING(scope,project)
                    WHERE scope=? AND token=? AND expires>? AND excluded=0""",(scope,key(token),stamp)).fetchone()
        if not grant:
            raise PermissionError
        turn=None
        if context:
            thread,turn_id=context
            if key(scope,grant["project"],thread)!=grant["session"]:
                raise PermissionError
            turn=key(grant["session"],turn_id)
        if name=="work_step" and not db.execute("""SELECT 1 FROM hub_routes r JOIN companion_drafts_v1 d
           ON r.scope=d.scope AND r.draft=d.id WHERE r.scope=? AND r.session=? AND d.handle=?""",
           (scope,grant["session"],args.get("handle"))).fetchone():
            raise PermissionError
        result=submit(name,args,lambda data: companion.invoke(
            db,scope,name,data,stamp,seed=grant["seed"],project=grant["project"]))
        if name=="work_start":
            db.execute("UPDATE hub_sessions SET seed=? WHERE scope=? AND session=?",(uid(),scope,grant["session"]))
            db.execute("""INSERT INTO hub_routes SELECT scope,id,?,? FROM companion_drafts_v1
                          WHERE scope=? AND handle=?""",(grant["session"],grant["project"],scope,result["handle"]))
        if exists(db,"hub_turn_checks"):
            turn_check.mark(db,scope,grant["session"],name,args,turn=turn)
        return result
