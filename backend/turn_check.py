"""M29. One replaceable checkpoint per live grant, no transcripts or task mutations."""

DDL="""CREATE TABLE IF NOT EXISTS hub_turn_checks(
 scope TEXT, session TEXT, turn_hash TEXT NOT NULL, stage TEXT NOT NULL, closed INTEGER NOT NULL,
 PRIMARY KEY(scope,session),
 FOREIGN KEY(scope,session) REFERENCES hub_sessions(scope,session) ON DELETE CASCADE)"""

ACTIVITY_DDL="""CREATE TABLE IF NOT EXISTS hub_tool_activity(
 scope TEXT, session TEXT, turn_hash TEXT NOT NULL, kinds INTEGER NOT NULL CHECK(kinds BETWEEN 1 AND 3),
 closed INTEGER NOT NULL CHECK(closed IN (0,1)), PRIMARY KEY(scope,session),
 FOREIGN KEY(scope,session) REFERENCES hub_sessions(scope,session) ON DELETE CASCADE)"""
TOOLS={"Bash":1,"apply_patch":2}


def observe(db,scope,session,digest,tool):
    """Idempotent category flags. Neither a command's output nor its success is evidence here."""
    prior=db.execute("SELECT turn_hash,closed FROM hub_turn_checks WHERE scope=? AND session=?",
                     (scope,session)).fetchone()
    if not prior:
        return
    ended=prior[0]=="s:"+digest or (prior[0] in (digest,"m:"+digest) and prior[1])
    db.execute(ACTIVITY_DDL)
    db.execute("""INSERT INTO hub_tool_activity VALUES(?,?,?,?,?)
        ON CONFLICT(scope,session) DO UPDATE SET
        kinds=CASE WHEN turn_hash=excluded.turn_hash THEN kinds | excluded.kinds ELSE excluded.kinds END,
        closed=CASE WHEN turn_hash=excluded.turn_hash THEN max(closed,excluded.closed) ELSE excluded.closed END,
        turn_hash=excluded.turn_hash""",(scope,session,digest,TOOLS[tool],int(ended)))


def activity_summary(db,scope,stamp):
    result=dict(command=0,edit=0,both=0,open=0,withoutStep=0,withStep=0)
    for kinds,ended,digest,tracked,stage in db.execute("""SELECT a.kinds,a.closed,a.turn_hash,c.turn_hash,c.stage
            FROM hub_tool_activity a JOIN hub_sessions s USING(scope,session)
            JOIN hub_projects p USING(scope,project) JOIN hub_turn_checks c USING(scope,session)
            WHERE a.scope=? AND s.expires>? AND p.excluded=0""",(scope,stamp)):
        result[{1:"command",2:"edit",3:"both"}[kinds]]+=1
        if not ended:
            result["open"]+=1
        elif tracked in (digest,"m:"+digest) and stage in ("started","tested","delivered","other"):
            result["withStep"]+=1
        else:
            result["withoutStep"]+=1
    return result

REMINDER=("AHP 仅在本会话有启动凭据且本轮明确要求交付时使用 ahp_global。"
          "新任务（含只读核验）开工前 work_ready → work_start。同一任务沿用原 handle 和最新 rev。"
          "最终答复前核对实际步骤，检查并同时交付用 work_step 的 tested_and_deliver，"
          "仅检查用 tested，单独交付用 deliver。普通问答、敏感信息、拒绝或不确定时跳过。"
          "不传正文，不代用户验收，不查找凭据。")


def expect(db,scope,session):
    """An authorized startup is not a prompt. Reserve an empty digest for that distinction."""
    db.execute(DDL)
    db.execute("INSERT OR REPLACE INTO hub_turn_checks VALUES(?,?,?,'waiting',0)",
               (scope,session,""))


def checkpoint(store,event,root,stamp,*,activity=False):
    import global_access as hub
    name=event.get("hook_event_name")
    sid,turn=event.get("session_id"),event.get("turn_id")
    if (name not in ("UserPromptSubmit","Stop","PostToolUse") or event.get("agent_id")
            or event.get("permission_mode")=="plan" or event.get("stop_hook_active")
            or not isinstance(sid,str) or not 0<len(sid)<=200
            or not store.path.is_file()):
        return {}
    if name=="PostToolUse" and (not activity or event.get("tool_name") not in ("Bash","apply_patch")):
        return {}
    scope=store.scope
    pid,_=hub.project(event.get("cwd"),scope)
    if pid==hub.project(str(root),scope)[0]:
        return {}
    session=hub.key(scope,pid,sid)
    digest=hub.key(session,turn) if isinstance(turn,str) and 0<len(turn)<=200 else None
    with store.tx() as db:
        if hub.first_work.current(db,scope):
            return {}
        try:
            hub.permitted(store,db)
        except PermissionError:
            return {}
        if not db.execute("""SELECT 1 FROM hub_sessions JOIN hub_projects USING(scope,project)
                WHERE scope=? AND project=? AND session=? AND expires>? AND excluded=0""",
                (scope,pid,session,stamp)).fetchone():
            return {}
        if name=="PostToolUse":
            if (digest and hub.exists(db,"hub_turn_checks")
                    and not hub.fieldwork.assessing(db,scope)):
                observe(db,scope,session,digest,event["tool_name"])
            return {}
        if not digest:
            # An unidentifiable event cannot start or close a turn.
            if hub.exists(db,"hub_turn_checks"):
                db.execute("""UPDATE hub_turn_checks SET stage=replace(stage,'waiting','unidentified')
                    WHERE scope=? AND session=? AND turn_hash='' AND stage LIKE 'waiting%'""",(scope,session))
            return {}
        if name=="Stop":
            if activity and hub.exists(db,"hub_tool_activity") and not hub.fieldwork.assessing(db,scope):
                db.execute("""UPDATE hub_tool_activity SET closed=1
                    WHERE scope=? AND session=? AND turn_hash=? AND closed=0""",(scope,session,digest))
            if hub.exists(db,"hub_turn_checks"):
                matched=db.execute("""UPDATE hub_turn_checks SET closed=1
                    WHERE scope=? AND session=? AND turn_hash IN (?,?) AND closed=0""",
                    (scope,session,digest,"m:"+digest))
                if not matched.rowcount:
                    # Keep only a fingerprint. A late call can match this end, but an
                    # unmatched end cannot manufacture work or replace a known request.
                    db.execute("""UPDATE hub_turn_checks SET turn_hash=?,
                        stage=replace(replace(stage,'waiting','stopOnly'),'unidentified','stopOnly')
                        WHERE scope=? AND session=? AND (turn_hash='' OR turn_hash LIKE 's:%')""",
                        ("s:"+digest,scope,session))
            return {}
        db.execute(DDL)
        previous=db.execute("SELECT turn_hash,stage FROM hub_turn_checks WHERE scope=? AND session=?",
                            (scope,session)).fetchone()
        if previous and previous["turn_hash"]==digest:
            return {}
        if previous and previous["turn_hash"]=="s:"+digest:
            db.execute("UPDATE hub_turn_checks SET turn_hash=?,stage='none',closed=1 WHERE scope=? AND session=?",
                       (digest,scope,session))
            return {}
        if previous and previous["turn_hash"]=="m:"+digest:
            # Delayed submit confirms the source. Never restart or erase an observed action.
            db.execute("UPDATE hub_turn_checks SET turn_hash=? WHERE scope=? AND session=?",
                       (digest,scope,session))
            return {}
        db.execute("INSERT OR REPLACE INTO hub_turn_checks VALUES(?,?,?,'none',0)",(scope,session,digest))
        reminder=REMINDER
        if previous and previous["stage"] in ("started","tested"):
            reminder+="上一轮未记录交付。仅确定为同一任务时继续，不补写未证实的步骤。"
        return {"hookSpecificOutput":{"hookEventName":name,"additionalContext":reminder}}


def mark(db,scope,session,name,args,*,turn=None):
    stage={"work_ready":"ready","work_start":"started"}.get(name)
    if name=="work_step":
        stage={"tested":"tested","deliver":"delivered","tested_and_deliver":"delivered"}.get(
            args["event"],"other")
    row=db.execute("SELECT turn_hash,stage,closed FROM hub_turn_checks WHERE scope=? AND session=?",
                   (scope,session)).fetchone()
    if not row:
        return  # No checkpoint registration for this grant.
    digest,prior,closed=row
    if turn and digest=="s:"+turn:
        db.execute("UPDATE hub_turn_checks SET turn_hash=?,stage=?,closed=1 WHERE scope=? AND session=?",
                   ("m:"+turn,stage,scope,session))
        return
    if turn and digest not in (turn,"m:"+turn):
        # An explicit successful call can establish its own turn without a submit callback.
        # Never attach its steps to a different request.
        digest,prior,closed="m:"+turn,"none",0
    if closed:
        return
    if not digest or digest.startswith("s:"):
        # Without a turn ID retain session-level evidence only. A Stop cannot promote it.
        reason,_,last=prior.partition("|")
        if stage=="ready" and last:
            return
        stage=reason+"|"+stage
    elif stage=="ready" and prior!="none":
        return
    db.execute("UPDATE hub_turn_checks SET turn_hash=?,stage=?,closed=0 WHERE scope=? AND session=?",
               (digest,stage,scope,session))


def summary(db,scope,stamp,with_drafts):
    counts=dict(open=0,none=0,ready=0,started=0,tested=0,delivered=0,other=0)
    pending=dict(waiting=0,stopOnly=0,unidentified=0,withDraft=0)
    recovered=counts.copy()
    unpaired=counts.copy()
    for session,digest,stage,closed in db.execute("""SELECT session,turn_hash,stage,closed FROM hub_turn_checks
            JOIN hub_sessions USING(scope,session) JOIN hub_projects USING(scope,project)
            WHERE scope=? AND expires>? AND excluded=0""",(scope,stamp)):
        if not digest or digest.startswith("s:"):
            stage,_,last=stage.partition("|")
            if last in unpaired:
                unpaired[last]+=1
            if stage in ("waiting","stopOnly","unidentified"):
                pending[stage]+=1
                pending["withDraft"]+=int(session in with_drafts)
            continue
        bucket=stage if stage in counts and stage!="open" else "other"
        target=recovered if digest.startswith("m:") else counts
        target[bucket if closed else "open"]+=1
    return counts,pending,dict(recovered=recovered,unpaired=unpaired)
