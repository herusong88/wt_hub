"""真模型融合：把多个积木块的答案交给一个小模型综合成最终答案。"""

import json
import re
import time
import urllib.request
from dataclasses import dataclass
from typing import List

from .block import Result

ENDPOINT = "http://127.0.0.1:11434/api/generate"

FUSION_SYSTEM = (
    "你是答案融合器。下面将给出同一任务的若干份作答内容，彼此用 --- 分隔。"
    "请综合它们，产出一份直接给用户的最终答案。\n"
    "硬性要求：\n"
    "1. 最终答案只讲任务本身的结论。不得提及这些作答内容、它们的份数或编号，"
    "也不得使用「根据」「综合」「参考」「上述」等指向来源的措辞。"
    "把综合后的结论当作你自己的答案，直接写出来。\n"
    "2. 取各处分长处，去掉重复、跑题、空泛和明显错误的内容。\n"
    "3. 需要代码就保留代码，需要步骤就整理成清晰有序的步骤。\n"
    "4. 简洁准确，不要编造原文没有的关键事实。"
)


# 模型偶尔会把 prompt 的收尾标记复述进输出（如「最终答案：」「最终答案:\n\n」），
# 只在开头精确匹配并剥掉，避免误伤正文里的正常措辞。
PROMPT_MARKER_RE = re.compile(
    r"^\*{0,2}(?:最终答案|最终回答|最终输出|答案)\*{0,2}\s*[：:]\s*\*{0,2}\s*"
)


def strip_prompt_marker(text: str) -> str:
    return PROMPT_MARKER_RE.sub("", text.strip()).strip()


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

        # 输入层匿名化：不暴露真实块名（小脑C/校验块），也不给可引用的编号，
        # 仅用 --- 分隔多份作答，从源头堵住模型复述来源。
        answers = "\n\n---\n\n".join(r.text.strip() for r in usable)
        prompt = (
            FUSION_SYSTEM
            + "\n\n任务：\n" + task
            + "\n\n作答内容：\n" + answers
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
        text = strip_prompt_marker(body.get("response", ""))
        tokens = body.get("eval_count", 0) + body.get("prompt_eval_count", 0)
        return FusionResult(text, tokens, elapsed, self.model, len(usable))
