"""Local, explicit user confirmations. No new tool or grant for an MCP client."""
from datetime import datetime
import re
from uuid import uuid4

import coach
import companion
import fieldwork
import first_work
import global_access as hub
import report_activity
import work_signals


class ReviewError(Exception):
    """Fixed messages safe to show in a chat."""


def candidates(store, db):
    scope = store.scope
    if not store.settings(db)["enabled"] or fieldwork.assessing(db,scope):
        raise ReviewError("工作台未启用或独立测评进行中，暂不可验收。")
    cfg = companion.settings(db,scope)
    policy = hub.policy(db,scope)
    if policy["paused"] or first_work.current(db,scope):
        raise ReviewError("全局记录已暂停或单项试用尚未结束，暂不可在 Codex 中验收。")
    stamp = coach.now()
    selection = {}
    def add(row, kind, at, tested, changes, action, version):
        # Bind to the current installation, exact evidence and settings, never to row order.
        code = hub.key(scope,policy["tag"],action,row["id"],str(row["rev"]),version)[:12]
        if code in selection:
            raise ReviewError("验收编号冲突，请在工作台逐项核对。")
        selection[code] = dict(task=row["id"],rev=row["rev"],action=action,kind=kind,at=at,
                               tested=tested,changes=changes)

    if cfg["enabled"]:
        for row, log, ready in report_activity.drafts(db,scope,stamp):
            if not ready:
                continue
            current = work_signals.current(log)
            at = log[current["marks"]["deliver"]-1]["at"]
            kind = companion.KINDS[row["kind"]]+("" if row["linked"] else "（已断开，限单项）")
            version = hub.key(cfg["tag"],row["kind"],row["log"],str(row["linked"]))
            add(row,kind,at,"有" if "tested" in current["marks"] else "无",current["round"]-1,
                "companion_confirm",version)

    # Submitted manual or previously adopted tasks have their own ledger transition.
    for row in db.execute("""SELECT t.id,t.rev,e.at,
            (SELECT count(*) FROM events r WHERE r.scope=t.scope AND r.task=t.id AND r.action='revise') AS changes
        FROM tasks t JOIN goals g ON g.scope=t.scope AND g.id=t.goal
        JOIN events e ON e.scope=t.scope AND e.task=t.id AND e.rev=t.rev
        WHERE t.scope=? AND t.state='review' AND g.source IN ('manual','verify-v1')
            AND e.action='submit' AND e.at<=? ORDER BY e.at DESC""", (scope,stamp)):
        add(row,"工作台任务（限单项）",row["at"],"—",row["changes"],"finish",row["at"])
    return selection, cfg["tag"]


def pending(store):
    if not store.path.is_file():
        raise ReviewError("尚无成长记录库。")
    with store.tx(readonly=True) as db:
        items,_ = candidates(store,db)
    if not items:
        return "当前没有可在 Codex 中验收的已交付任务。"
    lines = [f"# AHP 待验收 · {len(items)} 项","",
             "| 验收编号 | 任务类型 | 最近交付时间（本机） | 本轮自测 | 返工次数 |",
             "|---|---|---|---|---:|"]
    for code,item in sorted(items.items(),key=lambda pair:pair[1]["at"],reverse=True):
        local = datetime.fromisoformat(item["at"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f'| {code} | {item["kind"]} | {local} | {item["tested"]} | {item["changes"]} |')
    return "\n".join([*lines,"","请先对照原会话核对实际交付。确认通过时明确回复“我已核对，验收通过”并附编号。"
                     "每次最多 5 项，同一批需全部有效。无法辨认的任务请先保留。"])


def accept(store, codes, reviewed):
    if not reviewed or not codes:
        raise ReviewError("需要本人先核对实际交付、明确指定验收编号并确认通过。")
    chosen = [s.strip().lower() for s in codes.split(",")]
    if (not 1<=len(chosen)<=5 or len(set(chosen))!=len(chosen)
            or not all(re.fullmatch("[a-f0-9]{12}",s) for s in chosen)):
        raise ReviewError("一次请指定 1 至 5 个不重复的验收编号。")
    if not store.path.is_file():
        raise ReviewError("尚无成长记录库。")
    with store.tx() as db:
        available,tag = candidates(store,db)
        if not all(code in available for code in chosen):
            raise ReviewError("编号已失效或不在待验收清单中。本次未写入，请重新查看清单。")
        items = [available[code] for code in chosen]
        if len(items)>1:
            if any(row["action"]!="companion_confirm" for row in items):
                raise ReviewError("工作台任务请单独验收。本次未写入。")
            value = ",".join(f'{r["task"]}:{r["rev"]}' for r in items)
            cmd = coach.Command(action="companion_confirm_many",nonce=uuid4().hex,plan=tag,value=value)
        else:
            row = items[0]
            draft = row["action"]=="companion_confirm"
            cmd = coach.Command(action=row["action"],nonce=uuid4().hex,task=row["task"],rev=row["rev"],
                                plan=tag if draft else "",value="confirm" if draft else "本人核对实际交付后在 Codex 确认通过")
        try:
            store.apply(db,cmd,"app",())
        except (ValueError,PermissionError):
            raise ReviewError("无法确认，请刷新清单。已断开的交付请单独验收。本次未写入。") from None
    return f"本人验收通过 {len(chosen)} 项（{'、'.join(chosen)}）。已按本次确认时间记入周报和月报。"
