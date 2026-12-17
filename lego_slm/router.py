"""路由层：按能力卡把任务分配给最合适的积木块。"""

import re
from typing import List, Set

from .block import Block


class Router:
    def __init__(
        self, alpha: float = 1.0, beta: float = 0.1, gamma: float = 0.02
    ) -> None:
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma

    def _tokens(self, text: str) -> Set[str]:
        tokens: Set[str] = set()
        for word in re.split(r"\W+", text.lower()):
            if not word:
                continue
            if any("\u4e00" <= ch <= "\u9fff" for ch in word):
                tokens.update(word[i : i + 2] for i in range(len(word) - 1))
            else:
                tokens.add(word)
        return tokens

    def score(self, block: Block, task: str) -> float:
        tokens = self._tokens(task)
        hits = 0
        for skill in block.card.skills:
            if any(token in skill or skill in token for token in tokens):
                hits += 1
        return (
            self.alpha * block.card.can_handle(task)
            + self.beta * hits
            - self.gamma * block.card.cost
        )

    def select(self, blocks: List[Block], task: str, k: int = 1) -> List[Block]:
        if k == 1:
            blocks = [b for b in blocks if b.card.primary] or blocks
        ranked = sorted(blocks, key=lambda b: self.score(b, task), reverse=True)
        return ranked[: max(1, min(k, len(ranked)))]
