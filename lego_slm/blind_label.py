"""双标：用 27B 对冻结集独立标注，与主标注算一致率和 Cohen's Kappa。

第二标注者只看到任务文本和标注规范，不看到主标注标签/理由，
避免锚定效应。结果写入 frozen_blind.json，含逐条对照与一致性统计。

运行：python -m lego_slm.blind_label
"""

import json
import re
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FROZEN = ROOT / "frozen_test.json"
OUT = ROOT / "frozen_blind.json"
ENDPOINT = "http://127.0.0.1:11434/api/generate"
import os

MODEL = os.environ.get(
    "BLIND_MODEL", "qwen3.5:27b"
)  # 显存受限时可 BLIND_MODEL=qwen3:4b

SYSTEM = """你是标注员。请按下面的规范，把每个任务判为 1（单块）或 3（组合），只输出数字。

规范：
- 标签 1：只涉及一个技能域，一个单体小模型可独立完成。
- 标签 3：涉及多个技能域，或含 2 个以上步骤/编排动作，需要多块协同。
- 核心：只看任务要求的技能组合，不看文本长度。长句也可能是日常，短句也可能是复杂。
- 技能域：code(代码/函数/脚本/实现/表格)、verify(校验/审核/检查/核对/边界/验证)、
  retrieve(检索/资料/搜索/查询/调研)、plan(设计/流程/步骤/拆解/分配/规划/方案/清单/安排)、
  general(提醒/改写/文案/润色/翻译/总结/问答/写作)。
- 步骤词：先、再、然后、最后、接着、之后、首先、其次、随后。
- 编排动作：拆解、分配、梳理、制定、跟踪、安排、规划、设计、检查、校验、审核、检索、总结、验证、实现、优化。
- 重要：单词命中不构成组合。若任务只有一个专门域且仅由一个非动作词命中、无 2+ 步骤或 2+ 编排支撑，判 1。
  例如「把这句话改得更正式：下周再讨论这个方案」只有 plan 域单词「方案」弱命中，判 1。

输出格式：每行一条，严格为「编号:标签」，例如 F01:1。不要任何解释、不要表头。"""


def call_model(prompt: str) -> tuple:
    payload = json.dumps(
        {
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.0, "num_predict": 400},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=payload, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return (
        body.get("response", ""),
        round(time.time() - t0, 1),
        body.get("eval_count", 0),
    )


def kappa(pairs: list) -> float:
    """pairs: [(主标签, 盲标标签)]，二分类 Cohen's Kappa。"""
    n = len(pairs)
    if n == 0:
        return 0.0
    po = sum(a == b for a, b in pairs) / n
    labels = {1, 3}
    pa = {x: sum(a == x for a, _ in pairs) / n for x in labels}
    pb = {x: sum(b == x for _, b in pairs) / n for x in labels}
    pe = sum(pa[x] * pb[x] for x in labels)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--v2", action="store_true", help="标注 frozen_test_v2.json（默认 v1）"
    )
    ap.add_argument(
        "--v3", action="store_true", help="标注 frozen_test_v3.json（默认 v1）"
    )
    ap.add_argument(
        "--v4", action="store_true", help="标注 frozen_test_v4.json（默认 v1）"
    )
    ap.add_argument(
        "--v5", action="store_true", help="标注 frozen_test_v5.json（默认 v1）"
    )
    ap.add_argument(
        "--v6", action="store_true", help="标注 frozen_test_v6.json（默认 v1）"
    )
    ap.add_argument(
        "--v7", action="store_true", help="标注 frozen_test_v7.json（默认 v1）"
    )
    ap.add_argument(
        "--v8", action="store_true", help="标注 frozen_test_v8.json（默认 v1）"
    )
    ap.add_argument(
        "--v9", action="store_true", help="标注 frozen_test_v9.json（默认 v1）"
    )
    ap.add_argument(
        "--v10", action="store_true", help="标注 frozen_test_v10.json（默认 v1）"
    )
    ap.add_argument(
        "--v11", action="store_true", help="标注 frozen_test_v11.json（默认 v1）"
    )
    ap.add_argument(
        "--v12", action="store_true", help="标注 frozen_test_v12.json（默认 v1）"
    )
    args = ap.parse_args()
    version = (
        "v12"
        if args.v12
        else (
            "v11"
            if args.v11
            else (
                "v10"
                if args.v10
                else (
                    "v9"
                    if args.v9
                    else (
                        "v8"
                        if args.v8
                        else (
                            "v7"
                            if args.v7
                            else (
                                "v6"
                                if args.v6
                                else (
                                    "v5"
                                    if args.v5
                                    else (
                                        "v4"
                                        if args.v4
                                        else (
                                            "v3"
                                            if args.v3
                                            else ("v2" if args.v2 else "v1")
                                        )
                                    )
                                )
                            )
                        )
                    )
                )
            )
        )
    )
    files = {
        "v1": ("frozen_test.json", "frozen_blind.json"),
        "v2": ("frozen_test_v2.json", "frozen_blind_v2.json"),
        "v3": ("frozen_test_v3.json", "frozen_blind_v3.json"),
        "v4": ("frozen_test_v4.json", "frozen_blind_v4.json"),
        "v5": ("frozen_test_v5.json", "frozen_blind_v5.json"),
        "v6": ("frozen_test_v6.json", "frozen_blind_v6.json"),
        "v7": ("frozen_test_v7.json", "frozen_blind_v7.json"),
        "v8": ("frozen_test_v8.json", "frozen_blind_v8.json"),
        "v9": ("frozen_test_v9.json", "frozen_blind_v9.json"),
        "v10": ("frozen_test_v10.json", "frozen_blind_v10.json"),
        "v11": ("frozen_test_v11.json", "frozen_blind_v11.json"),
        "v12": ("frozen_test_v12.json", "frozen_blind_v12.json"),
    }
    frozen = ROOT / files[version][0]
    out_path = ROOT / files[version][1]
    data = json.loads(frozen.read_text(encoding="utf-8"))
    tasks = data["tasks"]
    lines = [SYSTEM, "\n\n请标注以下 {} 条任务：\n".format(len(tasks))]
    for t in tasks:
        lines.append("{}. {}\n".format(t["id"], t["task"]))
    text, elapsed, tokens = call_model("".join(lines))
    print("27B 标注完成 | {:.1f}s | {} tokens".format(elapsed, tokens))

    # id 前缀：v1=F、v2=V、v3=W、v4=X、v5=Y、v6=Z、v7=Q、v8=P、v9=N、v10=M、v11=K、v12=L，全部解析
    found = dict(re.findall(r"\b([FVWXYZQPNMKL]\d{2})\s*[:：]\s*([13])\b", text))
    rows = []
    pairs = []
    for t in tasks:
        blind = int(found[t["id"]]) if t["id"] in found else None
        rows.append(
            {
                "id": t["id"],
                "task": t["task"],
                "main": t["label"],
                "blind": blind,
                "agree": blind == t["label"] if blind is not None else None,
            }
        )
        if blind is not None:
            pairs.append((t["label"], blind))

    missing = [r["id"] for r in rows if r["blind"] is None]
    agree_n = sum(1 for r in rows if r["agree"] is True)
    valid = len(pairs)
    out = {
        "meta": {
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "frozen_set": "frozen_test_" + version,
            "model": MODEL,
            "latency_s": elapsed,
            "tokens": tokens,
            "count": len(tasks),
            "parsed": valid,
            "missing": missing,
            "agreement": round(agree_n / valid, 4) if valid else 0.0,
            "kappa": round(kappa(pairs), 4) if valid else 0.0,
            "raw_response": text[:2000],
        },
        "rows": rows,
    }
    out_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "解析 {}/{} | 一致 {}/{} = {:.1%} | Kappa {:.3f}".format(
            valid,
            len(tasks),
            agree_n,
            valid,
            out["meta"]["agreement"],
            out["meta"]["kappa"],
        )
    )
    if missing:
        print("未解析:", missing)
    disagreements = [r for r in rows if r["agree"] is False]
    for r in disagreements:
        print(
            "  分歧 {} 主={} 盲={} | {}".format(
                r["id"], r["main"], r["blind"], r["task"]
            )
        )
    print("结果已写入:", out_path)


if __name__ == "__main__":
    main()
