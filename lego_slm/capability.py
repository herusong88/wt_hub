"""能力卡：每个积木块对自己「能做什么、做得多好、成本多少」的自描述。"""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CapabilityCard:
    name: str
    skills: List[str] = field(default_factory=list)
    confidence: Dict[str, float] = field(default_factory=dict)
    cost: float = 1.0
    age: int = 0
    primary: bool = True

    def can_handle(self, task: str) -> float:
        """估算当前块处理该任务的适配度，替代不可靠的模型自评。"""
        text = task.lower()
        score = 0.0
        for skill in self.skills:
            if skill.lower() in text:
                score += self.confidence.get(skill, 0.6)
        return min(1.0, score) if score else 0.25

    def grow(self, skill: str, confidence: float = 0.75) -> None:
        """一次成长事件：新增或强化一项技能，对应 LoRA 技能库扩张。"""
        if skill not in self.skills:
            self.skills.append(skill)
        old = self.confidence.get(skill, 0.0)
        self.confidence[skill] = min(0.99, max(old, confidence))
        self.age += 1
