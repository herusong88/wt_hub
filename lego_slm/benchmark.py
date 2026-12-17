"""真实基准：对比单体与组合模式在 Ollama 小模型上的表现。"""

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from .ollama_block import build_real_blocks
from .orchestrator import Orchestrator

ENDPOINT = "http://127.0.0.1:11434/api/generate"
OUT = Path(__file__).resolve().parent.parent / "benchmark_results.json"

DAILY = [
    "提醒我下午三点开会，并提前十分钟准备会议室。",
    "把这句话改得更正式：下周我们再讨论这个方案。",
    "今天天气不错，帮我写一条简短的朋友圈文案。",
]

COMPLEX = [
    "请检索资料、总结要点并校验结论，然后写一段 Python 代码把结果自动汇总成表格。",
    "设计一个任务调度流程：先拆解需求，再分配代码与校验工作，最后给出可执行的步骤清单。",
    "请审核下面方案的逻辑漏洞，补充遗漏的边界条件，并给出改进后的完整实现思路。",
]


def check_server() -> bool:
    try:
        with urllib.request.urlopen(
            ENDPOINT.replace("/api/generate", "/api/tags"), timeout=5
        ):
            return True
    except (urllib.error.URLError, TimeoutError):
        return False


def main() -> None:
    if not check_server():
        raise SystemExit("Ollama 服务未响应，请先启动 ollama serve")

    blocks = build_real_blocks(ENDPOINT)
    orch = Orchestrator(blocks)
    rows = []

    for task in DAILY + COMPLEX:
        is_daily = task in DAILY
        for mode, force_n in (("single", 1), ("mixture", 3)):
            t0 = time.time()
            plan, results, final = orch.run(task, force_n=force_n)
            elapsed = round(time.time() - t0, 2)
            rows.append(
                {
                    "type": "daily" if is_daily else "complex",
                    "mode": mode,
                    "task": task,
                    "selected": plan.selected,
                    "blocks": len(results),
                    "latency_s": elapsed,
                    "tokens": sum(r.tokens for r in results),
                    "answer": final[:300],
                }
            )
            print(
                "[{}] {} | 激活={} | {:.1f}s | tokens={}".format(
                    mode,
                    "日常" if is_daily else "复杂",
                    plan.selected,
                    elapsed,
                    sum(r.tokens for r in results),
                )
            )

    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    for kind in ("daily", "complex"):
        subset = [r for r in rows if r["type"] == kind]
        s = next(r for r in subset if r["mode"] == "single")
        m = next(r for r in subset if r["mode"] == "mixture")
        print(
            "== {} | 单体 {:.1f}s / {} tokens，组合 {:.1f}s / {} tokens".format(
                kind, s["latency_s"], s["tokens"], m["latency_s"], m["tokens"]
            )
        )
    print("结果已写入:", OUT)


if __name__ == "__main__":
    main()
