"""真模型融合：把多个积木块的答案交给一个小模型综合成最终答案。"""

import json
import re
import time
import urllib.request
from difflib import SequenceMatcher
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


# 开头的过渡语/引导语：礼貌确认、依据宣告、过程铺垫。
# 只锚定开头匹配，且剥完剩余过短时回退原文，避免误伤正文。
LEAD_IN_RE = re.compile(
    r"^(?:"
    # 任务复述 + 答案宣告：如「需要检索资料…。以下是综合后的答案：」整体剥掉
    r"(?:[^。.!！\n]{4,120}[。.!！]\s*)?(?:以下|下面)(?:是|为)\s*(?:综合(?:后的?)?|最终的?)?\s*"
    r"(?:答案|回答|结果|内容)[：:]\s*"
    r"|(?:好的|好的|当然|没问题|收到|明白了)[，,。.!！]\s*"
    r"|(?:根据|按照|依据)(?:您的?|任务的?|题目|要求|上述|以上)?(?:要求|需求|描述|任务)?[，,：:]\s*"
    r"|(?:以下|下面)(?:是|为)?\s*(?:综合(?:后的?)?|最终的?)?\s*(?:答案|回答|结果|内容)?[：:]\s*"
    r"|(?:综合|基于)(?:以上|上述)(?:内容|信息|答案)?[，,：:]\s*"
    r"|为了(?:完成|满足|实现)(?:这个|该|此)?(?:任务|要求)[，,]\s*(?:我)?(?:将|会)?\s*"
    r")"
)

# 剥完之后若正文短于这个长度，视为可能误剥，保留原文。
MIN_AFTER_STRIP = 5


# 开头任务复述：模型常把原始任务改述一遍再作答。手里有 task 原文，
# 直接与答案首句做相似度比对即可精准识别，不必靠正则猜句子结构。
ECHO_MIN_RATIO = 0.70          # 真复述 0.80~0.87，正文反例 <=0.52
ECHO_MIN_TASK_LEN = 10         # 太短的任务不判断，避免误伤
TASK_ECHO_SENT_RE = re.compile(
    r"^(.*?(?:[。！？!?\n]+|(?:比如|例如|如下|以下)[：:]|：(?=[\"'“])))"
)


def _purify_for_compare(text: str) -> str:
    """比对用的轻量归一化：只去标点和空白，保留实词。"""
    return re.sub(r"[\s，,。！？!?：:、；;\"'`（）()\[\]【】*#]+", "", text)


def strip_task_echo(text: str, task: str) -> str:
    """剥掉开头与原始任务高度相似的任务复述句，最多 2 句。

    安全兜底：只比对开头；剥完过短回退；相似度不到阈值不剥。
    """
    if not task or len(task.strip()) < ECHO_MIN_TASK_LEN:
        return text
    cur = text.strip()
    task_key = _purify_for_compare(task)
    for _ in range(2):
        m = TASK_ECHO_SENT_RE.match(cur)
        if not m:
            break
        rest = cur[m.end():].strip()
        if not rest or len(rest) < MIN_AFTER_STRIP:
            break
        sim = SequenceMatcher(None, task_key, _purify_for_compare(m.group(1))).ratio()
        if sim < ECHO_MIN_RATIO:
            break
        cur = rest
    return cur


def strip_prompt_marker(text: str) -> str:
    return PROMPT_MARKER_RE.sub("", text.strip()).strip()


def strip_lead_in(text: str) -> str:
    """循环剥掉开头的过渡语，最多 3 轮；剥完过短或与原文相同则停止。"""
    original = text.strip()
    cur = original
    for _ in range(3):
        nxt = LEAD_IN_RE.sub("", cur, count=1).strip()
        if not nxt or len(nxt) < MIN_AFTER_STRIP or nxt == cur:
            break
        cur = nxt
    return cur


def clean_fusion_output(text: str, task: str = "") -> str:
    """融合输出清洗：剥收尾标记 → 剥开头引导语 → 剥任务复述。"""
    cur = strip_lead_in(strip_prompt_marker(text))
    return strip_task_echo(cur, task)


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
        text = clean_fusion_output(body.get("response", ""), task)
        tokens = body.get("eval_count", 0) + body.get("prompt_eval_count", 0)
        return FusionResult(text, tokens, elapsed, self.model, len(usable))
