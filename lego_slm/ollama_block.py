"""接入本地 Ollama 小模型，作为积木块的推理后端。"""

import json
import urllib.request
from typing import Callable, Optional

from .block import Block
from .capability import CapabilityCard


def make_ollama_infer(
    model: str,
    endpoint: str = "http://127.0.0.1:11434/api/generate",
    system: str = "",
    timeout: int = 180,
) -> Callable[[str, str], str]:
    def infer(task: str, context: str) -> str:
        prompt = system
        if context:
            prompt += "\n\n已知上下文:\n" + context
        prompt += "\n\n任务:\n" + task
        payload = json.dumps(
            {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "options": {"temperature": 0.2, "num_predict": 512},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body.get("response", "").strip()

    return infer


def available_models(endpoint: str) -> set:
    url = endpoint.replace("/api/generate", "/api/tags")
    with urllib.request.urlopen(url, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {item["name"] for item in data.get("models", [])}


def build_real_blocks(endpoint: str) -> list:
    names = available_models(endpoint)
    if "qwen2.5:3b" in names:
        primary = "qwen2.5:3b"
    elif "qwen3:4b" in names:
        primary = "qwen3:4b"
    else:
        primary = "qwen3:0.6b"
    verifier = "qwen3:0.6b" if "qwen3:0.6b" in names else primary
    specs = [
        (
            "通用块",
            primary,
            "你是通用助手，擅长日程、提醒、问答与总结。回答简洁。",
            ["日程", "提醒", "问答", "总结", "规划"],
            0.65,
        ),
        (
            "代码块",
            primary,
            "你是代码助手，只输出必要的代码或调试建议。回答简洁。"
            "若任务涉及日期、星期或第几天，代码必须使用 1 基序号："
            "周一=1、周二=2、周三=3、周四=4、周五=5、周六=6、周日=7；"
            "禁止直接输出 list.index() 的 0 基结果，必须用 enumerate(..., start=1) 或加 1 后输出。"
            "打印最低/最高对应的日期时，必须同时打印「周几」和「第N天」（N 从 1 开始），"
            "并且只输出换算后的结果，不要保留 0 基序号。"
            "代码必须自包含：所需映射直接写成列表或字典常量（如 weekdays = ['周一','周二','周三','周四','周五','周六','周日']），"
            "不要调用未定义的辅助函数，不要使用 import。",
            ["代码", "调试", "函数", "编程"],
            0.65,
        ),
        (
            "校验块",
            verifier,
            "你是校验助手。若没有前序答案，请直接给出检查要点或简短建议。",
            ["校验", "审核", "置信", "检查"],
            0.7,
            False,
        ),
    ]
    blocks = []
    for spec in specs:
        name, model, system, skills, conf = spec[:5]
        is_primary = spec[5] if len(spec) > 5 else True
        card = CapabilityCard(
            name=name,
            skills=skills,
            confidence={s: conf for s in skills},
            cost=1.0,
            primary=is_primary,
        )
        blocks.append(Block(name, card, make_ollama_infer(model, endpoint, system)))
    return blocks
