"""对比聚合方式：启发式（选主+拼片段） vs 真模型融合。

组合模式现在默认走真模型融合，所以启发式对照组需显式 use_fusion=False。
"""

import json
import time
from pathlib import Path

from .benchmark import ENDPOINT, check_server
from .fusion import ModelFuser
from .ollama_block import build_real_blocks
from .orchestrator import Orchestrator

OUT = Path(__file__).resolve().parent.parent / "fusion_results.json"

TASKS = [
    "请检索资料、总结要点并校验结论，然后写一段 Python 代码把结果自动汇总成表格。",
    "设计一个任务调度流程：先拆解需求，再分配代码与校验工作，最后给出可执行的步骤清单。",
    "请审核下面方案的逻辑漏洞，补充遗漏的边界条件，并给出改进后的完整实现思路。",
]


def main() -> None:
    if not check_server():
        raise SystemExit("Ollama 服务未响应，请先启动 ollama serve")

    blocks = build_real_blocks(ENDPOINT)
    fuser = ModelFuser("qwen2.5:3b", ENDPOINT)
    rows = []

    for task in TASKS:
        print("\n任务:", task[:40], "...")

        heur_orch = Orchestrator(blocks, use_fusion=False)
        t0 = time.time()
        plan, results, heur_answer = heur_orch.run(task, force_n=3)
        heur_latency = round(time.time() - t0, 2)
        heur_tokens = sum(r.tokens for r in results)
        print("  启发式聚合 | {:.1f}s | tokens={}".format(heur_latency, heur_tokens))

        fuse_orch = Orchestrator(blocks, fuser=fuser)
        t0 = time.time()
        fplan, fresults, fused_answer = fuse_orch.run(task, force_n=3)
        fuse_latency = round(time.time() - t0, 2)
        fuse_tokens = sum(r.tokens for r in fresults)
        print(
            "  真模型融合 | {:.1f}s | tokens={} (+{}) | 额外耗时={:.1f}s | 融合块={}".format(
                fuse_latency,
                fuse_tokens,
                fuser.model,
                fuse_latency - heur_latency,
                len(fresults),
            )
        )

        rows.append(
            {
                "task": task,
                "selected": plan.selected,
                "heuristic": {
                    "answer": heur_answer,
                    "latency_s": heur_latency,
                    "tokens": heur_tokens,
                },
                "fusion": {
                    "answer": fused_answer,
                    "latency_s": fuse_latency,
                    "tokens": fuse_tokens,
                    "model": fuser.model,
                },
            }
        )

    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n结果已写入:", OUT)


if __name__ == "__main__":
    main()
