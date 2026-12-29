"""Choose up to three optional clarifications after a report has been scored."""
from hashlib import sha256
import json


def clarifications(plan_id, cases, counter, recurring):
    questions = []
    used = set()

    def add(kind, candidates, title, why, prompt, options):
        choices = [i for i in candidates if (cases[i]["chat"], cases[i]["item"]) not in used]
        if not choices or len(questions) >= 3:
            return
        ref = next((i for i in choices if all(cases[i]["chat"] != c for c, _ in used)), choices[0])
        case = cases[ref]
        used.add((case["chat"],case["item"]))
        questions.append(dict(kind=kind,ref=ref,title=title,why=why,prompt=prompt,
                              options=[dict(label=k,note=v) for k,v in options]))

    add("meaning", [i for i,c in enumerate(cases) if c["quote"] in counter],
        "澄清原意", "初评把这段话列为反例，转述或求证也可能有相似的写法。",
        "你当时说这句话，主要想表达什么？", [
            ("这是我当时的判断", "保留为当时的观点，判断依据仍需结合上下文核对。"),
            ("我在向助手求证", "你将原句说明为待验证的假设。解读原报告时，应谨慎采用这条反例。"),
            ("我在转述别人的说法", "你说明了观点来源。这句话不足以代表你本人的立场。"),
            ("记不清了", "原意仍有不确定性。")])

    positive = [i for i,c in enumerate(cases) if c["quote"] not in counter]
    add("agency", [i for i in positive if "提出方案" in cases[i]["facts"]
                   and not {"亲自执行","本人复核"} <= set(cases[i]["facts"])],
        "区分分工", "这段记录提到了具体办法，但没有同时写明谁执行、谁核对。",
        "就这一次任务，你实际参与了哪些步骤？", [
            ("我亲自执行并核对了结果", "你补充了本人操作与复核的经历，结果尚未独立验证。"),
            ("我执行了，尚未核对结果", "你补充了实施步骤，下一步可以记录复核结果。"),
            ("助手或他人执行，我检查了结果", "这次更能说明你的验收参与，执行由其他人或工具完成。"),
            ("我只提出方案或需求", "这段材料适合用来说明你怎样提出方案，不能据此判断执行能力。"),
            ("分工不同或记不清", "具体分工仍不确定。")])

    for r in recurring:
        weak = [x for x in r["checks"] if not x["repeatable"]]
        if not weak:
            continue
        scene=weak[0]["context"]
        before=len(questions)
        add("context",[i for i in r["refs"] if cases[i]["context"]==scene],
            "核对适用场景", f"去掉「{scene}」的记录后，「{r['action']}」不再达到跨场景复现门槛。",
            f"除了{scene}，你在其他任务里也会这样做吗？", [
                ("其他任务里也经常这样做", "你认为这项做法能迁移到其他任务，可以用另一个具体例子继续核对。"),
                ("主要在这类任务里", "你认为做法受情境影响，建议把结论限定在这类任务内。"),
                ("取决于时间、成本或风险", "你的做法有适用条件，可补充一次改变做法的情境。"),
                ("暂时说不准", "保留原报告中的场景限制。")])
        if len(questions)>before:
            break

    add("reason", [i for i in positive if {"主张","依据"} <= set(cases[i]["facts"])
                   and "推理连接" not in cases[i]["facts"]],
        "补充判断依据", "这段话提出了判断和理由，但摘录没有完整呈现两者之间的关系。",
        "你当时主要根据什么作出这个判断？", [
            ("实际观察或测试", "你说明依据来自观察，可记录当时比较了哪些结果。"),
            ("过往经验或类比", "你指出了经验来源，可补充两种情境的共同条件。"),
            ("暂时的假设", "你说明这只是待检验的想法，尚不能作为确定结论。"),
            ("其他依据或记不清", "判断依据仍需补充。")])

    fingerprint = json.dumps(questions, ensure_ascii=False, sort_keys=True)
    return dict(key=sha256((plan_id+fingerprint).encode()).hexdigest()[:24], questions=questions)

