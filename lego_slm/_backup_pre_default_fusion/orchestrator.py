"""编排层：单块直接跑日常任务；复杂任务按需激活多块并聚合。"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .block import Block, Result
from .difficulty import DifficultyModel
from .router import Router


@dataclass
class Plan:
    mode: str
    task: str
    selected: List[str]
    cost_units: int
    fused: bool = False


class Orchestrator:
    def __init__(self, blocks: List[Block], learned: bool = True, fuser=None) -> None:
        self.blocks = blocks
        self.router = Router()
        self.fuser = fuser
        self.difficulty: Optional[DifficultyModel] = None
        if learned:
            try:
                self.difficulty = DifficultyModel.load()
            except (FileNotFoundError, ValueError, KeyError):
                pass

    def estimate_n(self, task: str) -> int:
        """难度估计：优先用学习模型，回退到长度启发式。"""
        if self.difficulty is not None:
            return self.difficulty.predict_n(task)
        length = len(task)
        if length < 20:
            return 1
        if length < 60:
            return 2
        if length < 120:
            return 3
        return 4

    def aggregate(self, task: str, results: List[Result]) -> str:
        usable = [r for r in results if r.text and len(r.text.strip()) >= 4]
        if not usable:
            return "所有积木块均未给出有效答案。"
        best = max(usable, key=lambda r: r.confidence)
        extras = []
        for r in usable:
            if r.block == best.block:
                continue
            snippet = r.text.strip().replace("\n", " ")[:60]
            if snippet and snippet not in best.text:
                extras.append("{}: {}".format(r.block, snippet))
        head = "综合 {} 块，主答案 {}：\n".format(len(usable), best.block)
        body = best.text.strip()
        return head + body + ("\n补充：" + " | ".join(extras[:2]) if extras else "")

    def run(
        self,
        task: str,
        force_n: Optional[int] = None,
        context: str = "",
    ) -> Tuple[Plan, List[Result], str]:
        n = force_n or self.estimate_n(task)
        if n == 1:
            selected = self.router.select(self.blocks, task, 1)
            results = [b.run(task, context) for b in selected]
            return Plan("single", task, [b.name for b in selected], 1), results, results[0].text
        chosen = self.router.select(self.blocks, task, n)
        with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
            results = list(pool.map(lambda b: b.run(task, context), chosen))
        if self.fuser is not None:
            fused = self.fuser.fuse(task, results)
            return (
                Plan("mixture", task, [b.name for b in chosen], len(chosen), fused=True),
                results,
                fused.text,
            )
        return (
            Plan("mixture", task, [b.name for b in chosen], len(chosen)),
            results,
            self.aggregate(task, results),
        )
