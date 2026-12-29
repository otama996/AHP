"""Evidence-linked plans and a deterministic, versioned two-context exercise."""
import json

LESSON = "reasoning-v1"
STEPS = [
    ("寻找另一种解释", "武器标称伤害没变，同一敌人的击杀时间却翻倍。现在能断定单发伤害不足吗？",
     ["能，直接提高伤害", "还不能，实际命中率下降也可能导致变慢", "能，改成自动开火就能证明"],
     1, "区分每发造成的伤害和实际打中的次数。", "击杀时间还受命中率、射速和防御影响。先保留多个假设。"),
    ("设计对照", "想检验命中率这一解释，哪种办法最能区分原因？",
     ["固定敌人、射速和伤害，只切换命中率并重复测试", "提高伤害并降低防御再测", "只比较两次不同地图的录像"],
     0, "如果两个条件一起变了，你能把结果归因给谁？", "一次只改变命中率，记录多轮结果，才能隔离它在该条件下的影响。"),
    ("核对预测", "无护甲和换弹。每秒 10 发，每发 20 点，命中率由 50% 变为 100%。平均每秒伤害怎么变？",
     ["100 → 150", "200 → 200", "100 → 200"],
     2, "每秒发射次数 × 命中率 × 每发伤害。", "每秒平均命中数由 5 变为 10。这个预测只适用于给定条件。"),
    ("根据证据修正", "控制其他条件后，修复命中率让伤害恢复；上线后只有装甲目标仍然异常。下一步怎么做？",
     ["认定命中率是唯一原因", "保留已验证结论，另测护甲减伤", "否认之前的命中率实验"],
     1, "一次实验能否覆盖所有目标类型？", "保留适用范围，针对新现象设计下一项实验。"),
    ("换场景复测", "网页同时开启缓存和图片压缩后加载快了。怎样检验缓存的贡献？",
     ["固定压缩设置和网络，分别开关缓存，多次比较", "同时关掉两项，再比较", "只记录最快的一次"],
     0, "寻找两次测试间唯一需要改变的条件。", "换到网页性能问题，同样需要控制其他变量。一次选择题不能证明长期掌握。")
]


def recommendations(report=None):
    plans=[]
    def add(code,title,criterion,trigger,reason,refs):
        plans.append(dict(id=code,title=title,criterion=criterion,trigger=trigger,reason=reason,
                          refs=refs,revision=report["portrait"]["planId"] if report and refs else None))
    if report:
        cases=report["behavior"]["cases"]
        for row in report["behavior"]["scales"]:
            if row["name"] not in ("论证完整性","独立解决问题"):
                continue
            logic=row["name"]=="论证完整性"
            start=1 if logic else 0
            counts=row["cumulative"]
            missing=counts[start]-counts[2]
            if missing<=0:
                continue
            indices=[i for group in row["bins"][start:2] for i in group]
            refs=[{k:cases[i][k] for k in ("chat","item","revision","start","end")} for i in indices]
            if not refs:
                continue
            if logic:
                add(LESSON,"从击杀时间找出真正的原因","完成四步推理和一次网页性能迁移题",
                    "准备修改参数时",f"{counts[1]} 个会话提出依据，{missing} 个未写明依据如何支持结论。可能是表达省略。",refs)
            else:
                add("verify-v1","亲自验证一次 AI 的方案","记录预测、本人执行步骤与实测差异",
                    "收到第一版成果时",f"{counts[0]} 个会话有方案，{missing} 个没有完整的本人执行与复核记录。",refs)
    if not any(p["id"]==LESSON for p in plans):
        add(LESSON,"从击杀时间找出真正的原因","完成四步推理和一次网页性能迁移题",
            "想练习控制变量时","通用示例 · 未依据个人材料推断短板。",[])
    plans.sort(key=lambda p:p["id"]!=LESSON)
    return plans


def exercise(events):
    attempts=[e for e in events if e["action"] in ("answer","hint")]
    index=sum(e["action"]=="answer" and json.loads(e["payload"])["correct"] for e in attempts)
    assisted=bool(attempts and json.loads(attempts[-1]["payload"])["index"]==index)
    independent=sum(json.loads(e["payload"]).get("first",False) for e in attempts)
    result=dict(index=index,total=len(STEPS),assisted=assisted,first=independent)
    if index<len(STEPS):
        title,prompt,options,_,hint,_=STEPS[index]
        result.update(title=title,prompt=prompt,options=options,hint=hint if assisted else None)
    else:
        result["transfer"]=json.loads(attempts[-1]["payload"])["first"]
    return result


def attempt(events,action,value):
    lesson=exercise(events)
    index=lesson["index"]
    if (index>=len(STEPS) or action not in ("hint","answer")
            or (action=="answer" and value not in ("0","1","2"))
            or (action=="hint" and lesson["assisted"])):
        raise ValueError("Invalid exercise step")
    _,_,options,answer,hint,explanation=STEPS[index]
    correct=action=="answer" and int(value)==answer
    return dict(index=index,correct=correct,first=correct and not lesson["assisted"],
                choice=options[int(value)] if action=="answer" else "请求提示",
                feedback=explanation if correct else hint), correct and index==len(STEPS)-1
