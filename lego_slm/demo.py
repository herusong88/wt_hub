"""可直接运行的原型演示：python -m lego_slm.demo"""

from .block import Block
from .capability import CapabilityCard
from .orchestrator import Orchestrator


def build_blocks():
    specs = [
        ("小脑A", ["日程", "提醒", "问答"]),
        ("小脑B", ["代码", "调试", "函数"]),
        ("小脑C", ["检索", "资料", "总结"]),
        ("小脑D", ["校验", "审核", "置信"]),
    ]
    return [
        Block(name, CapabilityCard(name, skills, {s: 0.55 for s in skills}, cost=1.0))
        for name, skills in specs
    ]


def main() -> None:
    blocks = build_blocks()
    orch = Orchestrator(blocks)
    tasks = [
        "提醒我下午三点开会",
        "请检索资料、总结要点并校验结论，然后写一段代码做自动汇总",
    ]
    for task in tasks:
        plan, results, final = orch.run(task)
        print("任务:", task)
        print(
            "模式:",
            plan.mode,
            "| 激活块:",
            plan.selected,
            "| 算力单位:",
            plan.cost_units,
        )
        print(final)
        print("-" * 64)

    first = blocks[0]
    print("成长前:", first.card.skills, "age=", first.card.age)
    first.grow("规划", 0.8)
    first.grow("规划", 0.9)
    print("成长后:", first.card.skills, "age=", first.card.age)


if __name__ == "__main__":
    main()
