"""真模型融合：把多个积木块的答案交给一个小模型综合成最终答案。"""

import json
import time
import urllib.request
from dataclasses import dataclass
from typing import List

from .block import Result

ENDPOINT = "http://127.0.0.1:11434/api/generate"

FUSION_SYSTEM = (
    "你是答案融合器。同一任务由多个专门的助手分别作答，请综合它们的答案，"
    "产出一份给用户的最终答案。\n"
    "要求：\n"
    "1. 取各答案的长处，去掉重复、跑题、空泛和明显错误的内容。\n"
    "2. 需要代码就保留代码，需要步骤就整理成清晰有序的步骤。\n"
    "3. 不要提及助手名称或来源，直接给出面向用户的答案。\n"
    "4. 简洁准确，不要编造原文没有的关键事实。"
)


@dataclass
class FusionResult:
    text: str
    tokens: int
    latency_s: float
    model: str
    fused_blocks: int


class ModelFuser:
    """用一个 Ollama 小模型把多路答案综合成一份。"""

    def __init__(self, model: str = "qwen2.5:3b", endpoint: str = ENDPOINT, timeout: int = 180) -> None:
        self.model = model
        self.endpoint = endpoint
        self.timeout = timeout

    def fuse(self, task: str, results: List[Result]) -> FusionResult:
        usable = [r for r in results if r.text and len(r.text.strip()) >= 4]
        if not usable:
            return FusionResult("所有积木块均未给出有效答案。", 0, 0.0, self.model, 0)
        if len(usable) == 1:
            return FusionResult(usable[0].text.strip(), 0, 0.0, self.model, 1)

        answers = "\n\n".join(
            "【{}】{}".format(r.block, r.text.strip()) for r in usable
        )
        prompt = (
            FUSION_SYSTEM
            + "\n\n任务：\n" + task
            + "\n\n各助手答案：\n" + answers
            + "\n\n最终答案："
        )
        payload = json.dumps(
            {
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "options": {"temperature": 0.2, "num_predict": 640},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint, data=payload, headers={"Content-Type": "application/json"}
        )
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        elapsed = round(time.time() - t0, 2)
        text = body.get("response", "").strip()
        tokens = body.get("eval_count", 0) + body.get("prompt_eval_count", 0)
        return FusionResult(text, tokens, elapsed, self.model, len(usable))
