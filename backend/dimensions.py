"""Independent behavioral rubrics. Never infer stable traits from missing signals."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Dimension:
    name: str
    indicators: dict[str, str]
    limit: str

    def prompt(self):
        examples = "，".join(f"{k}（{v}）" for k, v in self.indicators.items())
        return f"{self.name}可选行为为{examples}。{self.limit}"


COGNITION = Dimension("认知行为", {
    "抽象思维":"从具体实例归纳一般原则",
    "问题解决":"分解目标并提出检验步骤",
    "知识迁移":"说明将已有方法用于新问题的条件",
}, "不把要求助手解题视为本人完成解题。")
COMMUNICATION = Dimension("情绪与沟通", {
    "情绪表达":"辨认并说明自身感受",
    "同理行为":"明确考虑他人处境和感受",
    "沟通方式":"澄清诉求、复述分歧或调整表达",
}, "不因简短措辞推断冷漠。")
KNOWLEDGE = Dimension("知识结构", {
    "知识广度":"在同一问题中准确使用多个领域概念",
    "知识深度":"解释机制、限制或例外",
    "跨领域关联":"说明不同领域概念之间的关系",
}, "仅提及术语或引用材料不证明掌握。")
FINANCE = Dimension("金融素养", {
    "金融知识":"解释利率、成本或现金流机制",
    "风险认知":"识别不确定性与损失情境",
    "投资决策知识":"结合期限、分散或流动性比较选择",
}, "不推断收入、资产或信用，不提供投资建议。")
LOGIC = Dimension("逻辑表现", {
    "因果推理":"区分相关与因果并讨论其他解释",
    "论证结构":"给出前提、依据和结论",
    "批判性思维":"检查证据、提出反例或修正观点",
}, "只看用户自己的论证。")
PERSONALITY = Dimension("人格与心理", {
    "开放性相关行为":"主动尝试不同方法",
    "尽责性相关行为":"明确计划并跟踪执行",
    "外向性相关行为":"描述主动发起社交互动",
    "宜人性相关行为":"主动协商合作",
    "情绪稳定性相关行为":"描述压力下的调节行为",
    "决策风格":"说明选择依据与取舍",
    "行为模式":"比较自己在不同情境下的反复行为",
}, "只描述特定场景表现，不作人格定型、心理测验或诊断。")

DIMENSIONS = {d.name:d for d in (COGNITION, COMMUNICATION, KNOWLEDGE, FINANCE, LOGIC, PERSONALITY)}
GUIDE = "\n".join(d.prompt() for d in DIMENSIONS.values())

# Optional growth labels must accompany a base vote on the same excerpt.
GROWTH_TAGS = {
    "独立解决复杂问题": ("问题解决", 5, "本人拆解多步难题、独立实施方案并给出验证结果"),
    "跨领域知识迁移": ("知识迁移", 8, "明确说明两个领域、迁移条件和本人应用后的结果"),
    "主动发现并纠正错误": ("批判性思维", 10, "本人主动发现具体错误、修正并复验"),
    "经验证的原创方案": ("问题解决", 20, "本人提出原创方案，说明相对已有做法的创新点及实际验证结果"),
}
GROWTH_GUIDE = "可选成长标注只用支持。必须在同一片段同时标注对应基础指标的支持，证据不全则省略成长标注。\n" + "\n".join(
    f"{tag}（对应{base}）：{rule}" for tag,(base,_,rule) in GROWTH_TAGS.items())
