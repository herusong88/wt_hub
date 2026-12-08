"""积木块：一个可独立运行的小模型单元。"""

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .capability import CapabilityCard


@dataclass
class Result:
    block: str
    text: str
    confidence: float
    tokens: int
    latency_ms: int


class Block:
    def __init__(
        self,
        name: str,
        card: CapabilityCard,
        infer: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self.name = name
        self.card = card
        self._infer = infer or self._mock_infer
        self.memory: List[Tuple[str, str]] = []

    def _mock_infer(self, task: str, context: str) -> str:
        skills = [s for s in self.card.skills if s.lower() in task.lower()]
        tag = "+".join(skills) if skills else "通用"
        return "[{}|{}] 任务:{} | 上下文{}字".format(
            self.name, tag, task[:36], len(context)
        )

    def run(self, task: str, context: str = "") -> Result:
        confidence = self.card.can_handle(task)
        text = self._infer(task, context)
        self.memory.append((task, text))
        return Result(
            block=self.name,
            text=text,
            confidence=confidence,
            tokens=max(8, len(text) // 2),
            latency_ms=20 + len(text),
        )

    def grow(self, skill: str, confidence: float = 0.75) -> None:
        self.card.grow(skill, confidence)
