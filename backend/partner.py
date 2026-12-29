"""Local, opt-in coaching policy. Never export observations or user-authored text."""
import json
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from assessment_bank import SKILLS, ADVICE

VERSION = "partner-v1"
TABLE = """CREATE TABLE IF NOT EXISTS partner_v1(
 scope TEXT NOT NULL, seq INTEGER NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
 at TEXT NOT NULL, action TEXT NOT NULL, data TEXT NOT NULL,
 PRIMARY KEY(scope,seq), UNIQUE(scope,nonce))"""
STYLES = {"auto":"自动调整","brief":"直接给步骤","ask":"先问一个问题","example":"先举例子"}
REASONING = ("alternative","control","predict","revise","transfer")
# title, action, acceptance criterion, question, worked example
CARDS = {
    "alternative": ("验证另一种解释", ADVICE[0], "列出两种解释和一个能区分它们的观察。",
        "除了最先想到的原因，还有什么也能造成这个结果？",
        "页面变慢，可能是网络，也可能是图片。先在同一网络下只替换图片。"),
    "control": ("做一次单变量对照", ADVICE[1], "记录唯一改变的条件和两组测量结果。",
        "如果只能改一个条件，你会改哪一个，其他条件如何固定？",
        "比较两个搜索方案时，使用相同的数据、查询集和设备，交替执行。"),
    "predict": ("先估计，再测量", ADVICE[2], "记录一个带单位的预测、实测值和差异。",
        "在运行之前，你预计结果是多少，单位是什么？",
        "每分钟处理 30 条，4 分钟预计完成 120 条。实测后再看差异来自哪里。"),
    "revise": ("给结论加上适用条件", ADVICE[3], "写下一个成立条件、一个反例和下一次检查。",
        "哪条新证据会让你缩小这个结论的范围？",
        "新版在小文件上更快，只先报告这一点，大文件另测。"),
    "transfer": ("把方法用到另一个场景", ADVICE[4], "记录新场景、对照条件与实测差异。",
        "换到完全不同的任务，原来的检验方法还能保留哪一步？",
        "把性能测试的对照方法用于学习，保持时长和材料相近，只换复习方法。"),
    "verify": ("亲自核验一条 AI 建议", "挑一个容易验证的判断，先预测，再自己做一次最小检查。",
        "留下预测、本人执行步骤和实际结果。", "AI 的哪条判断最值得你亲手验证一次？",
        "AI 说导出后内容完整。先选一条有特殊字符的记录，导出再打开，逐字核对。"),
    "explain": ("补上依据到结论的一步", "把一个判断拆为观察、理由、结论，解释理由为何适用于这次观察。",
        "写下一条观察、一句连接理由和一个有限定条件的结论。", "这条观察通过什么理由支持你的结论？",
        "同一网络下只替换图片后加载更快。因为其他条件保持不变，图片大小可能是这次变化的原因。"),
    "return": ("写一条恢复线索", "离开任务前，留下一句能让自己马上继续的说明。",
        "记录停在哪一步、回来先做什么，以及是否顺利恢复。", "如果现在离开，回来后第一个动作是什么？",
        "已完成数据清洗，回来先核对最后三行，再运行汇总。"),
    "split": ("只验证一个验收条件", "从上次没通过的地方选一项，先约定能观察到的通过条件。",
        "记录一条验收条件、一次检查及其结果。", "如果这次只修一处，什么现象能证明它修好了？",
        "先只检查刷新后输入是否保留，其他界面调整等这项通过后再做。"),
    "goal": ("为当前任务定义完成条件", "选一项正在做的事，把目标改写成一个能观察到的结果。",
        "写下预期结果和一项实际检查。", "你看到什么结果，就可以放心结束这次任务？",
        "把“整理好文档”换成“让同事按文档独立完成一次安装”。"),
}


def guide(method, style):
    title, action, criterion, question, example = CARDS[method]
    return dict(title=title, style=STYLES[style], opening={"ask":question, "brief":action,
                "example":example}[style], action=action, criterion=criterion)


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='partner_v1'").fetchone()


def erase(db, scope):
    if exists(db):
        db.execute("DELETE FROM partner_v1 WHERE scope=?", (scope,))


def locked(tasks):
    return any(t["source"].startswith("logic-") and t["state"] in ("active","paused","interrupted")
               for t in tasks)


def candidates(state, plans):
    """Return priorities, evidence and simple explanations. No personality inference."""
    result = {}
    def add(key, rank, why):
        if rank > result.get(key, (0,))[0]:
            result[key] = (rank, why)
    growth = state["growth"]
    points = growth.get("points", [])[-3:]
    if points:
        for i, key in enumerate(REASONING):
            if points[-1]["evidence"][i]["passed"]:
                continue
            missed = [p["label"] for p in points if not p["evidence"][i]["passed"]]
            delta = growth["delta"]
            trend = "" if delta is None else f"。最近一次较起点 {delta:+d} 分"
            add(key, 80+10*len(missed), f"最近 {len(points)} 轮中，{SKILLS[i]}在{'、'.join(missed)}未通过{trend}。可在成长评分中核对第 {i+1} 题。")
    if growth.get("practice") and not growth["completed"]:
        for i, item in enumerate(growth["practice"]["evidence"]):
            if not item["passed"]:
                add(REASONING[i], 65, f"指导练习第 {i+1} 题「{SKILLS[i]}」未独立通过。可在练习记录中核对。")
    counts = {}
    for t in state["tasks"]:
        if t["state"] not in ("active","review","paused","interrupted"):
            continue
        edits = [e["rev"] for e in t["events"] if e["action"] == "revise"]
        if len(edits) >= 2:
            add("split", 95, f"任务 {t['id'][:8]} 有 {len(edits)} 次返工，最近一次为记录 {edits[-1]}。")
    f = state["focus"]
    if f["enabled"]:
        for event in f["trace"]:
            kind = event["reason"]
            if kind not in ("return","revise") or kind in counts:
                continue
            counts[kind] = event["response"]
        total = f["totals"]
        if total["interruptions"] >= 2:
            add("return", 75, f"近 7 天已结束的 {total['blocks']} 个计时段中，手动记录了 {total['interruptions']} 次中断。")
        for kind, reaction in counts.items():
            key = "return" if kind == "return" else "split"
            if key in result:
                rank, why = result[key]
                if reaction == "helpful":
                    result[key] = (rank+25, why+" 最近一条同类提醒被标记为有帮助。")
                elif reaction in ("mute","dismiss"):
                    result.pop(key)
    for p in plans:
        if not p["refs"] or p["id"] not in ("reasoning-v1","verify-v1"):
            continue
        if any(t["source"]==p["id"] and t["state"] not in ("cancelled",) for t in state["tasks"]):
            continue
        key = "verify" if p["id"] == "verify-v1" else "explain"
        label = "本人验证" if key == "verify" else "论证过程"
        add(key, 45, f"联合画像的{label}记录有 {len(p['refs'])} 个可复核位置。表达可能有省略，可在建议练习中查看依据。")
    add("goal", 10, "通用起步练习，不推断个人短板。")
    if not any(t["source"]=="verify-v1" and t["state"]!="cancelled" for t in state["tasks"]):
        add("verify", 5, "通用核验练习，不依赖画像或测评。")
    return result


class Partner:
    def __init__(self, db, scope, at):
        self.db, self.scope, self.at = db, scope, at
        self.rev = 0
        self.enabled = False
        self.style = "auto"
        self.excluded = set()
        self.history = []
        self.until = self.current = None
        if exists(db):
            for row in db.execute("SELECT * FROM partner_v1 WHERE scope=? ORDER BY seq", (scope,)):
                self.rev = row["seq"]
                self.reduce(row["action"], json.loads(row["data"]), row["at"])
        if self.until and not self.until-timedelta(hours=24) <= datetime.fromisoformat(at) < self.until:
            self.until = None

    def reduce(self, op, data, at):
        if op == "enable":
            self.enabled = True
        elif op == "disable":
            self.enabled = False
            self.until = None
        elif op == "style":
            self.style = data["value"]
        elif op == "exclude":
            self.excluded.add(data["method"])
        elif op == "restore":
            self.excluded.clear()
        elif op == "adopt":
            self.current = data
        elif op == "feedback":
            self.history.append(dict(**self.current,response=data["value"],at=at))
            self.current = self.until = None
        elif op == "correct":
            item = next(h for h in reversed(self.history) if h["task"]==data["task"])
            item["response"] = data["value"]
        elif op == "share":
            self.until = datetime.fromisoformat(at)+timedelta(hours=24)
        elif op == "revoke":
            self.until = None

    def save(self, op, data=None, nonce=None, digest=""):
        self.db.execute(TABLE)
        self.db.execute("INSERT INTO partner_v1 VALUES(?,?,?,?,?,?,?)",
            (self.scope,self.rev+1,nonce or uuid4().hex,digest,self.at,op,json.dumps(data or {})))

    def proposal(self, state, plans):
        options = candidates(state, plans)
        for key in self.excluded:
            options.pop(key, None)
        if not options:
            return None
        recent = self.history[-5:]
        def priority(key):
            # Prefer another skill after an unhelpful or just-finished experiment.
            past = [r for r in recent if r["method"] == key]
            penalty = 120 if past and past[-1]["response"] == "unhelpful" else 0
            if recent and recent[-1]["method"] == key:
                penalty += 110
            return options[key][0]-penalty
        method = max(options,key=priority)
        style, note = self.style, "按你指定的方式指导。"
        if style == "auto":
            votes = {k:0 for k in ("brief","ask","example")}
            for h in recent:
                votes[h["style"]] += {"helpful":1,"unhelpful":-1,"skip":0}[h["response"]]
            decline = (state["growth"].get("previousDelta") or 0) < 0
            default = ("ask" if state["mode"] in ("counter","check") else
                       "example" if decline else "brief")
            order = list(dict.fromkeys([default,"example","ask","brief"]))
            style = max(order,key=votes.get)
            if any(votes.values()):
                last = next(h for h in reversed(recent) if h["response"]!="skip")
                rating = "有帮助" if last["response"]=="helpful" else "不合适"
                note = f"上次你把「{STYLES[last['style']]}」评为{rating}。结合最近 {len(recent)} 次复盘，这次{STYLES[style]}。"
            else:
                note = ("上轮测评分数下降，先看一个例子再动手。" if default=="example"
                        else "按当前教练偏好选择起始方式。")
            review = state.get("impact",{})
            if review.get("adapt"):
                match = next((g for g in review["guidance"] if g["method"]==method),None)
                if match and match["preferred"] and votes[match["preferred"]]>=0:
                    style = match["preferred"]
                    note = f"同类练习的延迟复盘中，「{STYLES[style]}」的独立复用比例较高，本轮优先尝试。"
        _, why = options[method]
        key = sha256(json.dumps([VERSION,method,style,why,self.rev]).encode()).hexdigest()
        return dict(method=method,form=style,token=key,why=why,styleReason=note,**guide(method,style))

    def view(self, state, plans):
        result = dict(enabled=self.enabled,rev=self.rev)
        if not self.enabled:
            return result
        busy = locked(state["tasks"])
        result.update(version=VERSION,style=self.style,excluded=[CARDS[k][0] for k in sorted(self.excluded)],
                      locked=busy,sharedUntil=self.until.isoformat() if self.until else None,
                      expiresIn=(self.until-datetime.fromisoformat(self.at)).total_seconds() if self.until else 0,
                      history=[dict(title=CARDS[h["method"]][0],style=STYLES[h["style"]],
                                    task=h["task"],response=h["response"],at=h["at"],
                                    editable=any(t["id"]==h["task"] and t["state"]=="done" for t in state["tasks"]))
                               for h in self.history[-5:][::-1]])
        if not busy:
            if self.current:
                cur = self.current
                t = next(t for t in state["tasks"] if t["id"]==cur["task"])
                result["active"] = dict(task=t["id"],state=t["state"],**guide(cur["method"],cur["style"]))
            else:
                result["offer"] = self.proposal(state,plans)
        return result

    def command(self, store, c, plans):
        op = c.action.removeprefix("partner_")
        if not c.nonce or c.task or c.title or c.criterion:
            raise ValueError("Unexpected partner fields")
        if self.rev:
            row = self.db.execute("SELECT digest FROM partner_v1 WHERE scope=? AND nonce=?",
                                  (self.scope,c.nonce)).fetchone()
            if row:
                if row["digest"] != store.identity(c):
                    raise ValueError("Reused id")
                return
        if c.rev != self.rev or (op not in ("adopt","exclude","feedback","share","correct") and c.plan):
            raise ValueError("Stale partner action")
        if op == "clear" and c.value == "erase-partner":
            erase(self.db,self.scope)
            return
        if not self.enabled and op != "enable":
            raise PermissionError
        data = {}
        if op not in ("style","feedback","correct") and c.value:
            raise ValueError("Unexpected value")
        if (op == "enable" and not self.enabled) or op == "disable":
            pass
        elif op == "revoke" and self.until:
            pass
        elif op == "restore" and self.excluded:
            pass
        elif op == "style" and c.value in STYLES:
            data["value"] = c.value
        elif op == "correct" and c.value in ("helpful","unhelpful","skip"):
            if not any(h["task"]==c.plan for h in self.history[-5:]) or not self.db.execute(
                "SELECT 1 FROM tasks WHERE scope=? AND id=? AND state='done'",(self.scope,c.plan)
            ).fetchone():
                raise ValueError("Cannot change this review")
            data.update(task=c.plan,value=c.value)
        elif op in ("adopt","exclude","feedback","share"):
            state = store.view(self.db,plans)
            panel = state["partner"]
            if panel["locked"]:
                raise PermissionError
            offer = panel.get("offer")
            active = panel.get("active")
            if op in ("feedback","share") and (not active or c.plan!=active["task"]):
                raise ValueError("Wrong practice")
            if op in ("adopt","exclude") and offer and c.plan == offer["token"]:
                data["method"] = offer["method"]
                if op == "adopt":
                    cmd = type(c)(action="create",nonce=uuid4().hex,title=offer["title"],criterion=offer["criterion"])
                    store.apply(self.db,cmd,"app",plans)
                    task = self.db.execute("SELECT task FROM events WHERE scope=? AND nonce=?",
                                           (self.scope,cmd.nonce)).fetchone()["task"]
                    data.update(task=task,style=offer["form"])
            elif op == "feedback" and active and active["state"] in ("done","cancelled"):
                allowed = ("skip",) if active["state"]=="cancelled" else ("helpful","unhelpful","skip")
                if c.value not in allowed:
                    raise ValueError("Invalid feedback")
                data["value"] = c.value
            elif op == "share" and active and active["state"]=="active" and state["share"] and not self.until:
                pass
            else:
                raise ValueError("Unavailable recommendation")
        else:
            raise ValueError("Invalid partner command")
        self.save(op,data,c.nonce,store.identity(c))
