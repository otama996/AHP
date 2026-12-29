"""Opt-in growth ledger, isolated from the immutable 5.x report store."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from training import LESSON, exercise, attempt, recommendations
import growth
import focus
import partner
import impact
import drills
import transfer
import routine
import weekly
import experiments
import fieldwork
import first_work
import onboarding
import companion
import global_access
import long_term
import contextual
import work_review
import review_queue
import strategy
import task_history
import report_activity
import ai_scores
import context_store
from storage_paths import writable_root

APP_ID = 0x41485036
MODES = {"quiet":"仅在我主动要求时提问","counter":"先问一个替代解释","check":"先问如何检验预测"}
DDL = [
    """CREATE TABLE permissions (
        scope TEXT PRIMARY KEY, enabled INTEGER, share INTEGER DEFAULT 0,
        hooks INTEGER DEFAULT 0, mode TEXT DEFAULT 'quiet', since TEXT)""",
    """CREATE TABLE goals (
        scope TEXT, id TEXT, title TEXT, criterion TEXT, source TEXT, status TEXT,
        PRIMARY KEY(scope,id))""",
    """CREATE TABLE tasks (
        scope TEXT, id TEXT, goal TEXT, state TEXT, rev INTEGER, created TEXT,
        PRIMARY KEY(scope,id), FOREIGN KEY(scope,goal) REFERENCES goals(scope,id))""",
    """CREATE TABLE events (
        scope TEXT, nonce TEXT, task TEXT, rev INTEGER, action TEXT,
        payload TEXT, at TEXT, origin TEXT, PRIMARY KEY(scope,nonce),
        UNIQUE(scope,task,rev), FOREIGN KEY(scope,task) REFERENCES tasks(scope,id))""",
    """CREATE TABLE outcomes (
        scope TEXT, task TEXT, rev INTEGER, result TEXT, evidence TEXT, kind TEXT,
        PRIMARY KEY(scope,task,rev),
        FOREIGN KEY(scope,task,rev) REFERENCES events(scope,task,rev))""",
]
STEPS = {
    "pause":({"active"},"paused"),"interrupt":({"active"},"interrupted"),
    "resume":({"paused","interrupted"},"active"),"submit":({"active"},"review"),
    "finish":({"review"},"done"),"revise":({"review"},"active"),
    "cancel":({"active","paused","interrupted","review"},"cancelled")
}


class Command(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,str_strip_whitespace=True)
    action:str=Field(min_length=1,max_length=32)
    nonce:str=Field(default="",pattern=r"^[a-zA-Z0-9-]{0,64}$")
    task:str=Field(default="",max_length=32)
    rev:int=Field(default=0,ge=0,le=1000000)
    title:str=Field(default="",max_length=80)
    criterion:str=Field(default="",max_length=160)
    value:str=Field(default="",max_length=220)
    plan:str=Field(default="",max_length=64)


def now():
    return datetime.now(timezone.utc).isoformat()


def scoped(account,workspace,project):
    if not all((account,workspace,project)):
        raise ValueError("Missing context")
    return sha256(json.dumps([account,workspace,project]).encode()).hexdigest()


def local_store(root):
    root=writable_root(root)
    directory=root/"data"
    binding=directory/"joint-review.json"
    owner=json.loads(binding.read_text(encoding="utf8"))["scope"] if binding.is_file() else "local"
    return Ledger(directory/"growth"/"coach.db",scoped(owner,"local",str(root.resolve())))


class Ledger:
    def __init__(self,path,scope):
        self.path=Path(path)
        self.scope=scope

    @contextmanager
    def tx(self,*,readonly=False):
        if readonly:
            db=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=4)
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            db=sqlite3.connect(self.path,timeout=4)
        db.row_factory=sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
            version=db.execute("PRAGMA user_version").fetchone()[0]
            identity=db.execute("PRAGMA application_id").fetchone()[0]
            if not readonly and version==identity==0 and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                for statement in DDL:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("PRAGMA user_version=1")
            elif identity!=APP_ID or version!=1:
                raise ValueError("Unknown growth schema")
            yield db
            db.commit()
        finally:
            db.close()

    def settings(self,db):
        row=db.execute("SELECT enabled, share, hooks, mode FROM permissions WHERE scope=?",
                       (self.scope,)).fetchone()
        return dict(row) if row else dict(enabled=0,share=0,hooks=0,mode="quiet")

    def view(self,db,plans,*,week=None,monthly=False,stamp=None,fresh=None):
        flags=self.settings(db)
        state=dict(**flags,tasks=[])
        if not flags["enabled"]:
            state["entry"]=onboarding.entry(db,self.scope)
        if not flags["enabled"] and global_access.policy(db,self.scope)["tag"]:
            import codex_sync
            history=codex_sync.status(db,self.scope)
            if history:
                state["hub"]=dict(tag=global_access.policy(db,self.scope)["tag"],history=history)
        if week is not None and not flags["enabled"]:
            raise PermissionError
        if flags["enabled"]:
            stamp=stamp or now()
            timer=focus.Focus(db,self.scope,stamp)
            state["focus"]=timer.view()
            state["tasks"]=task_history.read_tasks(db,self.scope)
            for t in state["tasks"]:
                if t["source"]==LESSON:
                    t["lesson"]=exercise(t["events"])
                elif t["source"] in growth.FORMS and t["state"]=="active":
                    t["assessment"]=growth.question(t["source"],t["events"])
            try:
                state["growth"]=growth.summarize(state["tasks"],stamp)
            except (KeyError,IndexError,TypeError,ValueError,OverflowError):
                # A missing outcome must not block access to controls or fabricate a score.
                state["growth"]={"unavailable":True}
            try:
                state["drills"]=drills.overview(state,plans,stamp)
            except (KeyError,IndexError,TypeError,ValueError,OverflowError):
                state["drills"]={"unavailable":True}
                for t in state["tasks"]:
                    t.pop("drill",None)
                if (state["growth"].get("next") or {}).get("code")==growth.PRE:
                    state["growth"]["next"]=None
            transfer.project(state)
            used={t["source"] for t in state["tasks"] if t["state"]!="cancelled"}
            if state["growth"].get("prePending"):
                used.add(LESSON)
            state["plans"]=[p for p in plans if p["id"] not in used]
            memory=partner.Partner(db,self.scope,stamp)
            state["impact"]=impact.view(db,self.scope,state,memory,stamp,timer.sessions if timer.enabled else None)
            state["fieldwork"]=fieldwork.view(db,self.scope,state,plans,stamp)
            calendar=None if monthly else routine.view(db,self.scope,state,stamp)
            if calendar is not None:
                state["routine"]=calendar
            if week is not None:
                series=report_activity.read(state["tasks"],stamp,db,self.scope)
                rows=ai_scores.visible(db,self.scope)
                versions=ai_scores.timeline(db,self.scope,rows,stamp)
                # Activity dates affect navigation only. Score history uses publication dates.
                score_dates={at.date() for at,_ in versions}
                score_dates.update(datetime.fromisoformat(day).date() for _,days in rows.values() for day in days if day)
                report=weekly.report(state,timer.sessions,stamp,week,monthly=monthly,activity=series,score_dates=score_dates)
                if rows:
                    report["ai"]=ai_scores.period(rows,report,versions)
                if not monthly:
                    report["proposals"]=experiments.proposals(report,state,timer.sessions)
                return report
            state["companion"]=global_access.label_drafts(db,self.scope,companion.view(db,self.scope,stamp),stamp)
            state["hub"]=global_access.view(db,self.scope)
            trials=experiments.view(db,self.scope,state,timer.sessions,stamp)
            if trials:
                state["trials"]=trials
            state["partner"]=memory.view(state,plans)
            state["memory"]=long_term.view(db,self.scope,state["tasks"],timer.sessions if timer.enabled else None,stamp)
            work_review.project(db,self.scope,state,timer.sessions if timer.enabled else None,stamp,fresh)
            direction=strategy.view(db,self.scope,state,timer.sessions if timer.enabled else None,stamp)
            if direction:
                state["strategy"]=direction
        return state

    def enabled(self):
        if not self.path.is_file():
            return False
        with self.tx() as db:
            return bool(self.settings(db)["enabled"])

    def execute(self,c,*,plans=None):
        if c.action=="task_history":
            if not self.path.is_file():
                raise PermissionError
            with self.tx(readonly=True) as db:
                if not self.settings(db)["enabled"]:
                    raise PermissionError
                return task_history.records(db,self.scope,c)
        if c.action=="first_preview":
            if not self.path.is_file() or self.path.stat().st_size==0:
                return onboarding.preview(None,self.scope,c,False,now())
            with self.tx(readonly=True) as db:
                return onboarding.preview(db,self.scope,c,self.settings(db)["enabled"],now())
        if c.action=="scene_report":
            if not self.path.is_file():
                raise PermissionError
            with self.tx(readonly=True) as db:
                if not self.settings(db)["enabled"]:
                    raise PermissionError
                return contextual.review(db,self.scope,c,companion.settings(db,self.scope),now())
        if c.action=="companion_poll":
            if not self.path.is_file() or c.title or c.criterion or c.task or c.value or c.rev or c.plan:
                raise PermissionError
            with self.tx(readonly=True) as db:
                if not self.settings(db)["enabled"]:
                    raise PermissionError
                stamp=now()
                return global_access.label_drafts(db,self.scope,companion.view(db,self.scope,stamp),stamp)
        if c.action in ("weekly","monthly"):
            if not self.path.is_file():
                raise PermissionError
            if c.title or c.criterion or c.task or c.value or c.rev:
                raise ValueError("Unexpected report fields")
            with self.tx(readonly=True) as db:
                return self.view(db,(),week=c.plan,monthly=c.action=="monthly")
        if c.action=="view":
            # Rolling back the first attempted grant can leave an empty SQLite file.
            if not self.path.is_file() or self.path.stat().st_size==0:
                return dict(enabled=0,share=0,hooks=0,mode="quiet",tasks=[],entry=onboarding.entry(None,self.scope))
            with self.tx(readonly=True) as db:
                return self.view(db,recommendations() if plans is None else plans)
        if plans is None:
            plans=recommendations()
        with self.tx() as db:
            fresh=work_review.fresh_allowed(db,self.scope,c)
            self.apply(db,c,"app",plans)
            receipt=db.execute("""SELECT task FROM events WHERE scope=? AND nonce=?
                AND origin='app' AND action='finish'""",(self.scope,c.nonce)).fetchone() if fresh else None
            return self.view(db,plans,fresh=receipt[0] if receipt else None)

    def apply(self,db,c,origin,plans):
        scope=self.scope
        flags=self.settings(db)
        if origin!="app" and not (origin=="codex" and flags["enabled"]
                                  and flags["share"]==2 and c.action in ("answer","hint")):
            raise PermissionError
        if c.action=="view":
            return
        if origin=="app":
            if c.action in ("first_quick","first_quick_directory","first_directory"):
                onboarding.start(db,scope,c,flags["enabled"],now())
                return
            if c.action=="enable":
                db.execute("""INSERT INTO permissions(scope,enabled,since) VALUES(?,1,?)
                     ON CONFLICT(scope) DO UPDATE SET enabled=1,since=excluded.since""",(scope,now()))
                return
            if c.action=="disable":
                strategy.clear(db,scope,erase=True)
                long_term.reset(db,scope)
                global_access.stop(db,scope,all_access=True)
                companion.disable(db,scope)
                fieldwork.disable(db,scope)
                experiments.interrupt(db,scope,now())
                routine.disable(db,scope,now())
                impact.disable(db,scope)
                partner_state=partner.Partner(db,scope,now())
                if partner_state.enabled:
                    partner_state.save("disable")
                timer=focus.Focus(db,scope,now())
                if timer.enabled:
                    timer.append("disable")
                db.execute("UPDATE permissions SET enabled=0,share=0,hooks=0,mode='quiet' WHERE scope=?",(scope,))
                return
            if c.action=="erase" and c.value=="erase-growth":
                context_store.erase(db,scope)
                ai_scores.erase(db,scope,all_sources=True)
                strategy.clear(db,scope,erase=True)
                long_term.reset(db,scope,erase=True)
                global_access.stop(db,scope,erase=True)
                companion.disable(db,scope,erase=True)
                fieldwork.erase(db,scope)
                experiments.erase(db,scope)
                routine.erase(db,scope)
                impact.erase(db,scope)
                partner.erase(db,scope)
                focus.erase(db,scope)
                for table in ("outcomes","events","tasks","goals","permissions"):
                    db.execute(f"DELETE FROM {table} WHERE scope=?",(scope,))
                return
        if not flags["enabled"] and not (origin=="app" and c.action=="global_purge"):
            raise PermissionError
        if origin=="app" and c.action.startswith("strategy_"):
            stamp=now()
            strategy.change(db,scope,c,stamp,lambda:self.view(db,plans,stamp=stamp))
            return
        if origin=="app" and c.action.startswith("first_"):
            first_work.change(db,scope,c,now())
            return
        if origin=="app" and c.action.startswith("scene_"):
            contextual.change(db,scope,c,now(),companion.settings(db,scope))
            return
        if origin=="app" and c.action.startswith("memory_"):
            stamp=now()
            long_term.change(db,scope,c,stamp,lambda:self.view(db,plans,stamp=stamp)["memory"])
            strategy.revoke(db,scope,c.action,c.task,previous=c.plan)
            if c.action in ("memory_disable","memory_clear"):
                contextual.reset(db,scope)
            elif c.action in ("memory_ignore","memory_forget"):
                contextual.withdraw(db,scope,topic=c.task,ref=c.value if c.action=="memory_ignore" else None)
            return
        if origin=="app" and c.action.startswith("global_"):
            previous=None
            if c.action=="global_purge":
                previous=long_term.policy(db,scope)["tag"]
                long_term.revoke_source(db,scope,"switch")
            global_access.change(db,scope,c)
            strategy.revoke(db,scope,c.action,previous=previous)
            return
        if origin=="app" and c.action in ("companion_disable","companion_clear","context_mode","context_clear"):
            global_access.stop(db,scope)
        if origin=="app" and c.action in ("companion_defer","companion_restore"):
            stamp=now()
            data=global_access.label_drafts(db,scope,companion.view(db,scope,stamp),stamp)
            review_queue.change(db,scope,c,data,stamp)
            return
        if origin=="app" and c.action.startswith("companion_"):
            companion.change(db,scope,c,now())
            return
        if origin=="app" and c.action.startswith("context_"):
            if c.action in ("context_mode","context_clear"):
                companion.disable(db,scope,erase=c.action=="context_clear")
            fieldwork.change(db,scope,c)
            return
        if origin=="app" and c.action.startswith("trial_"):
            stamp=now()
            experiments.write(db,scope,c,self.identity(c),stamp,
                              lambda week:self.view(db,plans,week=week,stamp=stamp))
            return
        for module in ("impact","focus"):
            if c.action in (module+"_disable",module+"_clear"):
                experiments.interrupt(db,scope,now(),module,clear=c.action.endswith("_clear"))
        if origin=="app" and c.action.startswith("routine_"):
            routine.write(db,scope,c,self.identity(c),now())
            return
        if origin=="app" and c.action.startswith("impact_"):
            impact.write(db,scope,c,self.identity(c),now())
            return
        if origin=="app" and c.action.startswith("partner_"):
            partner.Partner(db,scope,now()).command(self,c,plans)
            if c.action in ("partner_disable","partner_clear"):
                impact.stop_adapting(db,scope)
            return
        if origin=="app" and c.action.startswith("focus_"):
            if c.action=="focus_clear":
                long_term.revoke_source(db,scope,"interrupt")
            focus.Focus(db,scope,now()).command(c,self.identity(c))
            strategy.revoke(db,scope,c.action)
            return
        if origin=="app" and c.action=="preference" and c.value in MODES:
            db.execute("UPDATE permissions SET mode=? WHERE scope=?",(c.value,scope))
            return
        if origin=="app" and c.action=="bridge" and c.value in ("off","read","answer"):
            access=("off","read","answer").index(c.value)
            if not access:
                global_access.stop(db,scope)
                companion.disable(db,scope)
                fieldwork.disable(db,scope)
                partner_state=partner.Partner(db,scope,now())
                if partner_state.until:
                    partner_state.save("revoke")
            db.execute("UPDATE permissions SET share=?,hooks=CASE WHEN ?=0 THEN 0 ELSE hooks END WHERE scope=?",
                       (access,access,scope))
            return
        if origin=="app" and c.action=="hook" and c.value in ("on","off") and flags["share"]:
            db.execute("UPDATE permissions SET hooks=? WHERE scope=?",(int(c.value=="on"),scope))
            return
        if not c.nonce:
            raise ValueError("Request ID required")
        prev=db.execute("SELECT * FROM events WHERE scope=? AND nonce=?",(scope,c.nonce)).fetchone()
        if prev:
            if (prev["action"]!=c.action or prev["origin"]!=origin or
                    json.loads(prev["payload"])["request"]!=self.identity(c)):
                raise ValueError("Reused id")
            return
        payload={"request":self.identity(c),"value":c.value}
        if c.action in ("create","accept","skip","assess","drill","skill_new"):
            title,criterion,source,state=c.title,c.criterion,"manual","active"
            if c.action=="skill_new":
                payload.update(transfer.validate(self.view(db,plans),c,now()))
            elif c.action=="drill":
                if origin!="app":
                    raise PermissionError
                title,spec=drills.start(self.view(db,plans),c)
                payload.update(spec)
                criterion=(f"完成 {len(spec['cases'])} 道到期复习题，核对解释与下一步" if "review" in spec
                           else "完成三道情境题，核对解释与下一步")
                source=drills.VERSION
            elif c.action=="assess":
                offered=self.view(db,plans)["growth"].get("next")
                if (not offered or not offered["ready"] or c.plan!=offered["code"]
                        or title or criterion or c.value):
                    raise ValueError("Assessment not available")
                source=c.plan
                title=growth.LABELS[source]
                criterion="独立作答 5 题，每题仅一次，完成后查看解析"
                payload.update(rubric=growth.VERSION,due=offered["due"])
            elif c.action!="create":
                plan=next((p for p in plans if p["id"]==c.plan),None)
                if not plan or db.execute("SELECT 1 FROM goals WHERE scope=? AND source=? AND status!='cancelled'",
                                          (scope,c.plan)).fetchone():
                    raise ValueError("Plan already handled")
                title,criterion,source=title or plan["title"],criterion or plan["criterion"],c.plan
                if source==LESSON and self.view(db,plans)["growth"].get("prePending"):
                    raise ValueError("Finish or exit baseline first")
                if source==LESSON and c.criterion and c.criterion!=plan["criterion"]:
                    raise ValueError("Fixed exercise")
                payload["basis"]=plan
                if c.action=="skip":
                    state="skipped"
            if not title or not criterion or c.rev or c.task:
                raise ValueError("Incomplete goal")
            task=uuid4().hex
            db.execute("INSERT INTO goals VALUES(?,?,?,?,?,?)",
                       (scope,task,title,criterion,source,state))
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                       (scope,task,task,state,1,now()))
        else:
            task=c.task
            t=db.execute("""SELECT t.*,g.source FROM tasks t JOIN goals g ON t.scope=g.scope AND t.goal=g.id
                            WHERE t.scope=? AND t.id=? AND t.rev=?""",
                         (scope,task,c.rev)).fetchone()
            if not t:
                raise ValueError("Stale task")
            if t["source"]==drills.VERSION and origin!="app":
                raise PermissionError
            if c.action in ("skill_bind","skill_unbind"):
                payload.update(transfer.validate(self.view(db,plans),c,now()))
                state=t["state"]
            elif c.action=="restore" and t["state"]=="skipped":
                state="cancelled"
            elif t["source"]==drills.VERSION and c.action in ("answer","hint") and t["state"]=="active":
                fields,done=drills.attempt(self.view(db,plans),c,now())
                payload.update(fields)
                state="done" if done else "active"
            elif t["source"]==drills.VERSION and c.action=="resume" and self.view(db,plans)["drills"].get("locked"):
                raise ValueError("Independent assessment pending")
            elif t["source"] in growth.FORMS and c.action=="answer" and t["state"]=="active":
                if origin!="app":
                    raise PermissionError
                rows=db.execute("SELECT action FROM events WHERE scope=? AND task=?",(scope,task))
                fields,done=growth.answer(t["source"],rows,c.value)
                payload.update(fields)
                state="done" if done else "active"
            elif c.action in ("answer","hint") and t["source"]==LESSON and t["state"]=="active":
                rows=db.execute("SELECT * FROM events WHERE scope=? AND task=? ORDER BY rev",(scope,task))
                fields,done=attempt(rows,c.action,c.value)
                payload.update(fields)
                state="done" if done else "active"
            elif c.action not in STEPS or t["state"] not in STEPS[c.action][0]:
                raise ValueError("Stale or invalid transition")
            elif (t["source"] in (LESSON,drills.VERSION) or t["source"] in growth.FORMS) and c.action=="submit":
                raise ValueError("Complete the exercise first")
            elif t["source"] in growth.REVIEWS and c.action=="cancel":
                raise ValueError("Pause a review to continue later")
            else:
                state=STEPS[c.action][1]
            if c.action in ("finish","revise") and not c.value:
                raise ValueError("Evidence required")
            db.execute("UPDATE tasks SET state=?,rev=rev+1 WHERE scope=? AND id=?",(state,scope,task))
            db.execute("UPDATE goals SET status=? WHERE scope=? AND id=?",(state,scope,t["goal"]))
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
                   (scope,c.nonce,task,c.rev+1,c.action,json.dumps(payload,ensure_ascii=False),now(),origin))
        if c.action in ("finish","revise"):
            db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",
                       (scope,task,c.rev+1,c.action,c.value,"self_report"))
        elif c.action=="answer":
            result=("recorded" if t["source"] in growth.FORMS else
                    "first" if payload["first"] else "assisted" if payload["correct"] else "retry")
            if t["source"]==drills.VERSION and result!="first":
                result="practice_correct" if payload["correct"] else "practice_miss"
            db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?)",
                       (scope,task,c.rev+1,result,payload["choice"],t["source"]))
        if focus.exists(db) and (c.action in ("assess","resume","pause","interrupt","submit","revise",
                                              "finish","cancel") or state=="done"):
            focus.Focus(db,scope,now()).observe(task,c.action,state,c.rev+1)
        if partner.exists(db) and c.action in ("assess","pause","interrupt","submit","cancel","resume"):
            p=partner.Partner(db,scope,now())
            if p.until and (task==p.current["task"] or focus.assessing(db,scope)):
                p.save("revoke")

    @staticmethod
    def identity(c):
        return sha256(c.model_dump_json().encode()).hexdigest()
