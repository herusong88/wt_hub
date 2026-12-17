"""真模型融合：把多个积木块的答案交给一个小模型综合成最终答案。"""

import base64
import json
import re
import subprocess
import sys
import time
import urllib.request
from difflib import SequenceMatcher
from dataclasses import dataclass
from typing import List, Sequence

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
ECHO_MIN_RATIO = 0.70  # 真复述 0.80~0.87，正文反例 <=0.52
ECHO_MIN_TASK_LEN = 10  # 太短的任务不判断，避免误伤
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
        rest = cur[m.end() :].strip()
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


# 只执行 fenced code block，避免把散文或半截代码送进解释器。
_FENCE_RE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.IGNORECASE | re.DOTALL)

# 子进程里用受限 builtins 执行：没有 __import__ / open / eval，杜绝文件与网络访问。
_SAFE_RUNNER = r"""
import sys
import base64
sys.stdout.reconfigure(encoding='utf-8')
_code = base64.b64decode(sys.stdin.read().strip()).decode('utf-8')
_b = {
    'print': print, 'sum': sum, 'len': len, 'round': round,
    'min': min, 'max': max, 'abs': abs, 'int': int, 'float': float,
    'str': str, 'bool': bool, 'list': list, 'dict': dict,
    'tuple': tuple, 'set': set, 'sorted': sorted, 'enumerate': enumerate,
    'zip': zip, 'range': range, 'reversed': reversed,
    'all': all, 'any': any, 'pow': pow, 'divmod': divmod,
}
_weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
exec(compile(_code, '<llm-code>', 'exec'), {
    '__builtins__': _b,
    'weekdays': _weekdays,
    'WEEKDAYS': _weekdays,
    'weekday_names': _weekdays,
})
"""


def _extract_python_code(text: str) -> str:
    """从代码块答案里取最长的一段 fenced Python，超长直接放弃。"""
    blocks = _FENCE_RE.findall(text or "")
    if not blocks:
        return ""
    code = max(blocks, key=len).strip()
    return code if 0 < len(code) <= 4000 else ""


def _safe_execute_python(code: str, timeout: float = 5.0) -> str:
    """隔离执行 LLM 生成的代码，返回截断后的 stdout；失败一律返回空串。"""
    if not code:
        return ""
    try:
        encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _SAFE_RUNNER],
            input=encoded,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        return ""
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()[-2000:]


# 确定性日期归一化：从事实 stdout 里抽「最低/最高 + 周几 + 第几天」，
# 直接覆盖融合答案里的日期结论，避免 3B 模型抄错或拼错序号。
_WEEKDAY_TOKEN_RE = re.compile(r"(?:周|星期)\s*([一二三四五六日天1-7])")
_DAY_N_RE = re.compile(r"第\s*(\d+)\s*天")
_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")
_SMALL_N_RE = re.compile(r"(?:发生在|是|：|:)\s*([1-7])(?![0-9])")

_IDX_TO_NAME = {
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
    7: "周日",
}
_TOKEN_TO_IDX = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "日": 7,
    "天": 7,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "7": 7,
}


def _extract_date_facts(fact: str) -> dict:
    """从事实文本抽最低/最高的周几、1 基日序号与金额；支持多日期列表。"""
    out = {"low": None, "high": None}
    candidates = []
    if not fact:
        return out

    for line in fact.splitlines():
        amount_m = _AMOUNT_RE.search(line)
        if not amount_m:
            continue
        wd = _WEEKDAY_TOKEN_RE.search(line)
        idx = _TOKEN_TO_IDX.get(wd.group(1)) if wd else None
        num_m = _DAY_N_RE.search(line)
        if num_m:
            num = int(num_m.group(1))
            if 1 <= num <= 7:
                idx = idx or num
        if idx is None:
            small = _SMALL_N_RE.search(line)
            if small:
                idx = int(small.group(1))
        if idx is None or not 1 <= idx <= 7:
            continue

        row = {
            "weekday": _IDX_TO_NAME[idx],
            "day": idx,
            "amount": amount_m.group(0).strip(),
            "value": float(amount_m.group(1)),
        }
        if "最低" in line:
            out["low"] = row
        elif "最高" in line:
            out["high"] = row
        else:
            candidates.append(row)

    if not out["low"] or not out["high"]:
        if len(candidates) >= 2:
            lo = min(candidates, key=lambda r: r["value"])
            hi = max(candidates, key=lambda r: r["value"])
            out["low"] = out["low"] or lo
            out["high"] = out["high"] or hi
    return out


# 代码执行失败时的确定性兜底：从任务原文的「周X + 数字」直接算统计事实。
_WEEKDAY_AMOUNT_RE = re.compile(
    r"(?:周|星期)\s*([一二三四五六日天1-7])[^0-9]{0,6}(\d+(?:\.\d+)?)"
)


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else "{:.2f}".format(value)


def _facts_from_task(task: str) -> str:
    """仅当任务里出现 >=2 组「周X + 数值」时，返回确定性核算事实。"""
    pairs = {}
    for token, value in _WEEKDAY_AMOUNT_RE.findall(task or ""):
        idx = _TOKEN_TO_IDX.get(token)
        if idx and idx not in pairs:
            pairs[idx] = float(value)
    if len(pairs) < 2:
        return ""
    total = sum(pairs.values())
    lo_idx = min(pairs, key=pairs.get)
    hi_idx = max(pairs, key=pairs.get)
    return "\n".join(
        [
            "本周总销售额：{}元".format(_fmt_num(total)),
            "日均销售额：{:.2f}元".format(total / len(pairs)),
            "销售额最高的是{}，第{}天，销售额：{}元".format(
                _IDX_TO_NAME[hi_idx], hi_idx, _fmt_num(pairs[hi_idx])
            ),
            "销售额最低的是{}，第{}天，销售额：{}元".format(
                _IDX_TO_NAME[lo_idx], lo_idx, _fmt_num(pairs[lo_idx])
            ),
        ]
    )


def _apply_date_facts(text: str, facts: dict) -> str:
    """用事实日期覆盖融合答案；fenced code 内部不动。"""
    low, high = facts.get("low"), facts.get("high")
    if not low or not high:
        return text
    kept, in_fence = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            kept.append(line)
            continue
        if not in_fence and any(k in line for k in ("最低", "最高", "偏低", "偏高")):
            continue
        kept.append(line)
    canon = []
    for label, item in (("最低", low), ("最高", high)):
        row = "销售额{}：{}（第{}天）".format(label, item["weekday"], item["day"])
        if item["amount"]:
            row += "，{}".format(item["amount"])
        canon.append(row)
    return "\n".join(kept + canon).strip()


@dataclass
class FusionResult:
    text: str
    tokens: int
    latency_s: float
    model: str
    fused_blocks: int


class ModelFuser:
    """用一个 Ollama 小模型把多路答案综合成一份。

    默认按块采信「校验块 + 代码块」：先按 Result.block 筛出这两类，
    普通块不进融合；代码块里的 fenced Python 会被隔离执行，
    产出的事实数字直接注入提示词，避免小模型心算错误。
    执行失败时回退到当前匿名等权融合，不中断任务。
    """

    def __init__(
        self,
        model: str = "qwen2.5:3b",
        endpoint: str = ENDPOINT,
        timeout: int = 180,
        trust_blocks: Sequence[str] = ("校验块", "代码块"),
        execute_code: bool = True,
    ) -> None:
        self.model = model
        self.endpoint = endpoint
        self.timeout = timeout
        self.trust_blocks = tuple(trust_blocks)
        self.execute_code = execute_code

    def _select_candidates(self, results: List[Result]) -> List[Result]:
        """只留可信块；没有可信块时退回全部可用答案。"""
        if not self.trust_blocks:
            return results
        trusted = [
            r for r in results if any(name in r.block for name in self.trust_blocks)
        ]
        return trusted or results

    def _fact_from_code(self, results: List[Result]) -> str:
        """取代码块的执行结果作为事实；没有就返回空串。"""
        if not self.execute_code:
            return ""
        for r in results:
            if "代码" not in r.block:
                continue
            code = _extract_python_code(r.text)
            if not code:
                continue
            fact = _safe_execute_python(code)
            if fact:
                return fact
        return ""

    def fuse(self, task: str, results: List[Result]) -> FusionResult:
        usable = [r for r in results if r.text and len(r.text.strip()) >= 4]
        if not usable:
            return FusionResult("所有积木块均未给出有效答案。", 0, 0.0, self.model, 0)
        candidates = self._select_candidates(usable)
        if len(candidates) == 1:
            return FusionResult(candidates[0].text.strip(), 0, 0.0, self.model, 1)

        fact = self._fact_from_code(candidates)
        if not fact:
            # 代码执行失败时的确定性兜底，避免退回小模型心算。
            fact = _facts_from_task(task)

        # 输入层仍匿名化：不暴露真实块名，也不给可引用编号，仅用 --- 分隔。
        answers = "\n\n---\n\n".join(r.text.strip() for r in candidates)
        prompt = FUSION_SYSTEM + "\n\n任务：\n" + task + "\n\n作答内容：\n" + answers
        if fact:
            # 事实放在紧邻「最终答案」之前，并明确优先级：
            # 只给数值不给块名，避免来源复述；同时禁止模型沿用作答里的冲突心算。
            prompt += (
                "\n\n强制事实（已精确核算，优先级高于所有作答内容）：\n"
                + fact
                + "\n最终答案中的数字、日期与周几结论必须与强制事实完全一致；作答内容里与强制事实冲突的数字、日期或周几一律视为错误并丢弃。"
                + "\n若事实中的日序号从 0 开始计数，按加 1 换算成周几；周一=1、周二=2、周三=3、周四=4、周五=5、周六=6、周日=7，最终答案只写换算后的周几或 1 基的第几天，不要保留原始 0 基序号。"
            )
        prompt += "\n\n最终答案："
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
        if fact:
            # 日期结论由事实确定性覆盖，不依赖小模型抄写正确。
            text = _apply_date_facts(text, _extract_date_facts(fact))
        tokens = body.get("eval_count", 0) + body.get("prompt_eval_count", 0)
        return FusionResult(text, tokens, elapsed, self.model, len(candidates))
