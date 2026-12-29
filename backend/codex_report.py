"""Project-local Markdown for an explicit Codex request. No HTTP, model or MCP grant."""
import argparse
from datetime import date, datetime, timedelta
from pathlib import Path
import re
import sys

import coach
import ai_scores
import codex_review
import codex_sync
import global_access
import model_stats
from dimensions import DIMENSIONS
import weekly

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"joint":"AHP", "chatgpt":"ChatGPT", "codex":"Codex"}
TIPS = {
    "work":"下次交付前，先用一个反例检查最容易漏掉的验收条件。",
    "field":"先用小样验证不确定的步骤，再批量处理。",
}


class Unavailable(Exception):
    """Only fixed, non-private status messages may reach the caller."""


def select_period(read, monthly, period):
    if period == "current":
        return read("current")
    if period == "previous":
        # The existing default falls back to the current period for new accounts.
        result = read("")
        if not result["closed"]:
            raise Unavailable("没有上一期的记录范围。请查看本期。")
        return result
    try:
        if monthly and re.fullmatch(r"[0-9]{4}-[0-9]{2}",period):
            start = date.fromisoformat(period+"-01")
        elif not monthly and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",period):
            target = date.fromisoformat(period)
            # Respect the active plan's week boundary, which need not be Monday.
            latest = read("current")
            current = date.fromisoformat(latest["start"])
            start = target-timedelta(days=(target-current).days % 7)
            if current == start:
                return latest
        else:
            raise ValueError
    except (ValueError, OverflowError):
        raise Unavailable("周报请用 YYYY-MM-DD，月报请用 YYYY-MM。也可选 current 或 previous。") from None
    try:
        return read(start.isoformat())
    except ValueError as exc:
        if str(exc) not in ("Invalid report week","Invalid calendar month"):
            raise
        raise Unavailable("所选日期超出可查询的报告范围。") from None


def example(monthly, requested):
    # Feed fictitious accepted events through exactly the same calendar and aggregation.
    tasks = []
    for i,(day,changes) in enumerate((("2025-12-19",1),("2026-01-07",0),("2026-01-12",1),
                                      ("2026-01-13",1),("2026-01-19",0),("2026-01-21",1),
                                      ("2026-01-22",0),("2026-01-23",0))):
        events = [dict(action="create",at=day+"T08:00:00"),dict(action="submit",at=day+"T09:00:00")]
        if changes:
            events += [dict(action="revise",at=day+"T10:00:00"),dict(action="submit",at=day+"T11:00:00")]
        events.append(dict(action="finish",at=day+"T12:00:00",rev=3+changes*2))
        tasks.append(dict(id=str(i),rev=events[-1]["rev"],state="done",source="manual",events=events))
    state = dict(tasks=tasks,focus=dict(enabled=False),impact=dict(enabled=False),
                 fieldwork=dict(observations=[]),growth={},drills={})
    return weekly.report(state,[],datetime(2026,1,24,17).isoformat(),requested,monthly=monthly)


def score_metrics(summary):
    if "growth" not in summary:
        return "旧版记录未保存积分和证据可信度。"
    delta = summary.get("growthDelta")
    movement = "" if delta is None else f'（较{summary["basis"]} {delta:+d}）'
    value = "证据不足" if summary["score"] is None else f'{summary["score"]:g} / 100'
    return (f'成长积分 {summary["growth"]}{movement} · 能力表现 {value} · '
            f'证据可信度 {summary["credibility"]:g}%')


def render_period(r, detailed):
    name = {"calendar":"周报 · 自然周","routine":"周报 · 计划周","month":"月报 · 自然月"}[r["basis"]]
    status = "已结束" if r["closed"] else "进行中"
    u,o,q = r["usage"],r["output"],r["quality"]
    def rate(value):
        return "—" if value is None else f"{value:g}%"
    usage = ("暂无已同步的活动统计" if u["days"] is None else
             f'活跃 {u["days"]} 天 · {u["threads"]} 个会话 · 用户消息 {u["messages"]} 条')
    warning = {"failed":"最近同步失败","paused":"同步已暂停","running":"正在同步"}.get(u["status"])
    if warning:
        usage += "（"+warning+"）"
    if u["syncedAt"]:
        usage += " · 最近同步 "+u["syncedAt"]
    lines = [f'## {name}　{r["start"]} 至 {r["end"]}（{status}）',"",
             "| 维度 | 本期记录 |","|---|---|",
             f'| 使用活跃度 | {usage} |',
             f'| 工作产出 | 创建 {o["started"]} 项 · 自测 {o["tested"]} 次 · 交付 {o["delivered"]} 项 · 返工 {o["changes"]} 次 · 仍待验收 {o["pending"]} 项 |',
             f'| 成果质量 | 本人验收 {q["accepted"]} 项 · 首次通过率 {rate(q["firstRate"])} · 独立核验率 {rate(q["checkRate"])}（已填 {q["known"]} 项） |',""]
    if q["accepted"] or r["prior"]:
        lines.extend(["| 时段 | 验收 | 首次通过 | 返工任务 | 验收任务返工次数 |",
                      "|---|---:|---:|---:|---:|"])
        for label,s in (("本期",r["summary"]),("上期",r["prior"])):
            if s is not None:
                lines.append(f'| {label} | {s["completed"]} | {s["first"]} | '
                             f'{s["reworked"]} | {s["revisions"]} |')
        lines.append("")
    if r["prior"]:
        diff = r["summary"]["revisions"]-r["prior"]["revisions"]
        lines.append(f"与上个完整周期相比，返工次数变化 {diff:+d}。两个周期的任务量和天数可能不同。")
    if ai:=r.get("ai"):
        value = "证据不足" if ai["score"] is None else f'{ai["score"]:g} / 100'
        if ai["sample"]:
            count = sum(m.get("included",m["score"] is not None) for m in ai["dimensions"].values())
            lines.extend(["",f'### Codex 累计评分 · {value}',"",score_metrics(ai),"",ai["progress"],""])
            lines.append(f'累计复核 {ai["sample"]} 条用户片段，覆盖 {ai["reviewed"]} 个会话。可计分 {count} / 6 个维度。')
            lines.append("证据来源为 "+" + ".join(ai["sources"])+"。周报和月报共用累计评分。")
            lines.append(ai["analysis"])
        else:
            lines.extend(["","### Codex 累计评分","",ai["progress"]])
        if detailed:
            for dimension,metric in ai["dimensions"].items():
                if metric["score"] is not None:
                    change = ai["changes"].get(dimension)
                    comparison = ""
                    if change is not None:
                        movement = f" {change:+g} 分" if change else "持平"
                        comparison = f' · 较{ai["basis"]}{movement}'
                    lines.append(f'- {dimension} {metric["score"]:g} 分 · 置信度{metric["confidence"]}{comparison}')
    if not (u["days"] or any(o.values()) or q["accepted"] or r["field"]["conversations"] or r.get("ai")):
        lines.append("本期暂无可汇总记录。")
    if detailed:
        if r["field"]["conversations"]:
            lines.append(f'旧版工作台另有 {r["field"]["conversations"]} 条对话行为记录。')
        if r["work"]:
            for group in r["work"]["groups"]:
                changes = group["delta"]
                if changes:
                    category = weekly.CATEGORIES[group["kind"]]+" · "+weekly.MODES[group["approach"]]
                    metrics = (("minutes","耗时中位数","分钟"),("turns","AI 轮数中位数","轮"),
                               ("once","首次通过率","个百分点"),("checked","独立核验比例","个百分点"))
                    values = [f"{label} {changes[k]:+g} {unit}" for k,label,unit in metrics if k in changes]
                    lines.append(f'\n- {category}，与上一期相比，'+"，".join(values)+"。")
        days = [d for d in r["chart"] if not d["future"] and any(
            d[k] for k in ("tasks","messages","started","tested","delivered","changes"))]
        if days:
            lines.extend(["","| 日期 | 用户消息 | 创建 | 自测 | 交付 | 返工 | 验收 |",
                          "|---|---:|---:|---:|---:|---:|---:|"])
            for d in days:
                messages = d["messages"] if u["days"] is not None else "—"
                lines.append(f'| {d["day"]} | {messages} | {d["started"]} | {d["tested"]} | {d["delivered"]} | '
                             f'{d["changes"]} | {d["tasks"]} |')
    # Never relay references, task or event text, user labels, model output or paths.
    if not r["locked"]:
        tips = [TIPS[a["section"]] for a in r["actions"] if a["section"] in TIPS]
        for tip in tips[:3 if detailed else 1]:
            lines.extend(["","- "+tip])
    return "\n".join(lines)


def periods(kind, period, demo, root):
    both = kind == "overview"
    if both and period not in ("current","previous"):
        raise Unavailable("指定日期时请选择 weekly 或 monthly。")

    def build(get):
        output = []
        for monthly in ((False,True) if both else (kind=="monthly",)):
            try:
                report = select_period(lambda request:get(monthly,request),monthly,period)
                output.append(render_period(report,not both))
            except Unavailable as exc:
                if not both:
                    raise
                output.append(("月报" if monthly else "周报")+" · "+str(exc))
        title = "# AHP 虚构示例 · 2026-01-24" if demo else "# AHP 成长报告"
        return "\n\n".join([title,*output,"使用活跃度统计 Codex 用户消息。工作产出按发生日统计，交付按任务去重。"
                              "独立核验率只看已填写核验结果的 AI 协作任务。"
                              "验收按本人确认日统计。"
                              "— 表示未启用或缺少样本。工作统计只比较已结束的周期。"])

    if demo:
        return build(example)
    store = coach.local_store(root)
    if not store.path.is_file() or not store.path.stat().st_size:
        raise Unavailable("尚无成长记录库。可用 -Demo 查看虚构示例，或用 -Browser 打开设置，自愿启用本机报告。")
    # In CLI-only use, honor the same opt-in and interval as the background worker.
    with store.tx(readonly=True) as db:
        auto = global_access.policy(db,store.scope)["sync"]==1
    if auto and codex_sync.due(store):
        try:
            codex_sync.synchronize(store,None)
        except Exception:
            # A concurrent worker, revocation or failed source must not hide prior work.
            # Read back the status and authorization below. Never echo a source error.
            pass
    with store.tx(readonly=True) as db:
        if not store.settings(db)["enabled"]:
            raise Unavailable("本机报告未启用或已关闭。请在设置中确认授权。可用 -Demo 查看虚构示例。")
        stamp = coach.now()
        return build(lambda monthly,request:store.view(db,(),week=request,monthly=monthly,stamp=stamp))


def profile(source):
    store = coach.local_store(ROOT)
    state = ai_scores.execute(store,ai_scores.Request(action="view"))
    history = state.get("history",{})
    if source in history or (source=="joint" and history):
        labels = " + ".join(h["label"] for h in history.values()) if source=="joint" else history[source]["label"]
        items = history.get(source,{}).get("items",[])
        saved = state["current"] if source=="joint" else ai_scores.describe(items[0])
        lines = [f"# AHP 我的评分 · {labels}","",score_metrics(saved),""]
        if saved.get("sample"):
            lines.extend([f'Codex 抽样 {saved["sample"]} 条用户片段，覆盖 {saved["reviewed"]} 个会话。',""])
        lines.extend(["| 维度 | 证据强度 | 会话 | 指标 | 置信度 |","|---|---:|---:|---:|---|"])
        for name,m in saved["dimensions"].items():
            points = "证据不足" if m["score"] is None else f'{m["score"]:g}'
            lines.append(f'| {name} | {points} | {m["chats"]} | {len(m["counts"])} | {m.get("confidence","—")} |')
        lines.extend(["",saved["analysis"],""])
        for key,h in history.items():
            if source in ("joint",key):
                values = ["—" if s["score"] is None else f'{s["score"]:g}' for s in h["items"][:5]]
                lines.append(f'{h["label"]} 最近评分（最新在前） · '+" / ".join(values))
        return "\n".join([*lines,"","评分仅反映样本中重复出现的行为证据，不能用于能力排名或心理诊断。"])
    from export_review import export
    label = SOURCES[source]
    try:
        saved = export(label)["items"][0]["dimensions"]
    except (FileNotFoundError,IndexError,ValueError):
        raise Unavailable("所选画像未保存、未配对或无法核对。请确认来源。") from None
    lines = [f"# AHP 我的评分 · {label} · 旧版已保存报告（仅供查阅）","",
             "| 维度 | 证据强度 | 有记录的会话 | 覆盖指标 |","|---|---:|---:|---:|"]
    for name,definition in DIMENSIONS.items():
        strength = saved[name]["strength"]
        score = strength["index"]
        if score is not None and (type(score) not in (int,float) or not 0<=score<=100):
            raise ValueError
        n,covered = strength["n"],strength["covered"]
        if type(n) is not int or type(covered) is not int or n<0 or not 0<=covered<=len(definition.indicators):
            raise ValueError
        value = "证据不足" if score is None else f"{score:g}"
        lines.append(f"| {name} | {value} | {n} | {covered}/{len(definition.indicators)} |")
    if source=="joint":
        from unified import overall, analysis_confidence
        metrics = {name:saved[name] for name in DIMENSIONS}
        total = overall(metrics)["score"]
        level = analysis_confidence(metrics)["level"]
        value = "证据不足" if total is None else f"{total:g} / 100"
        lines[2:2] = [f"综合评分 {value} · 分析置信度 {level} · 按可计分维度的证据强度等权平均。",""]
    return "\n".join([*lines,"","证据强度只描述已复核样本的行为记录，不能据此推断能力排名或心理诊断。"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("kind",nargs="?",default="overview",choices=["overview","weekly","monthly","profile","models","pending","accept"])
    parser.add_argument("--refresh",action="store_true")
    parser.add_argument("--codes")
    parser.add_argument("--reviewed",action="store_true")
    parser.add_argument("--period",default="current")
    parser.add_argument("--source",choices=SOURCES)
    parser.add_argument("--demo",action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.kind!="accept" and (args.codes is not None or args.reviewed):
            raise Unavailable("查询与验收请分开执行。")
        if args.refresh and args.kind!="models":
            raise Unavailable("仅模型报告支持 -Refresh。")
        if args.kind=="models":
            if args.source or args.demo or args.period!="current":
                raise Unavailable("模型统计仅支持本机已同步的 Codex 历史。")
            store=coach.local_store(ROOT)
            if args.refresh:
                try:
                    model_stats.refresh(store)
                except PermissionError:
                    raise Unavailable("请确认已启用本机报告，未暂停且已完成同一账号的 Codex 同步。") from None
            result=model_stats.render(model_stats.view(store))
        elif args.kind in ("pending","accept"):
            if args.demo or args.source or args.period!="current":
                raise Unavailable("待验收清单和验收不接受周期、来源或示例选项。")
            store = coach.local_store(ROOT)
            result = (codex_review.pending(store) if args.kind=="pending" else
                      codex_review.accept(store,args.codes,args.reviewed))
        elif args.kind=="profile":
            if args.demo or args.period!="current":
                raise Unavailable("已有画像不接受周期或示例选项。")
            result = profile(args.source or "joint")
        else:
            if args.source:
                raise Unavailable("仅查询画像时可指定来源。")
            result = periods(args.kind,args.period,args.demo,ROOT)
    except (Unavailable,codex_review.ReviewError) as exc:
        print("AHP ·",exc)
        return 1
    except Exception:
        # Exception messages from storage and validation can include personal text.
        print("AHP · 暂时无法读取报告，请核对本机数据、来源和版本。未输出私人内容。")
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
