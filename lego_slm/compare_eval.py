"""P0 对照评测：单块(3b) vs 组合(3b多块+融合) vs 大模型(27b)。

三方在同一批冻结任务上作答，答案匿名化为 A/B/C 交给 27B 裁判盲评，
按 rubric 打 1-5 分（任务完成度 / 准确性 / 结构清晰 / 简洁度），
同时记录每方的 token 与延迟。裁判看不到答案来自哪一方。

运行：python -m lego_slm.compare_eval [--limit N]
结果：compare_results.json + 控制台摘要
"""

import argparse
import hashlib
import json
import random
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from .ollama_block import build_real_blocks
from .orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parent
ENDPOINT = "http://127.0.0.1:11434/api/generate"
BIG_MODEL = "qwen3.5:27b"
JUDGE_MODEL = "qwen3.8:27b"  # 裁判与作答大模型不同，降低自我偏好
FROZEN_SETS = {
    "v1": (
        "frozen_test.json",
        "compare_results.json",
        "b5df6cddf2b7e56469bc49cf9948ecb9fe9c4ba54824d9243e6f665c9c473d1c",
    ),
    "v2": (
        "frozen_test_v2.json",
        "compare_results_v2.json",
        "8e3b595f5b66e561f48d452479d2b0e6a6dc16a80c053fdb94995c9e5476a7ec",
    ),
}

JUDGE_SYSTEM = """你是严格的答案评审员。下面是一批任务，每个任务有三份匿名答案（标记 A/B/C）。
请逐条按 4 个维度打分，每项 1-5 的整数分，然后给出总分（四项相加，满分 20）。

评分维度：
1. 任务完成度：是否真正完成了任务要求的全部内容，有没有漏项。
2. 准确性：事实、逻辑、术语是否正确，有没有编造或自相矛盾。
3. 结构清晰：是否便于用户直接使用，步骤/格式是否清楚。
4. 简洁度：有没有冗余、客套、复述任务、无关发挥。

要求：
- 三份答案一视同仁，不要猜测来源，不要因为风格偏好打分。
- 只输出 JSON，格式：{"任务编号":{"A":[完成度,准确性,结构,简洁],"B":[...],"C":[...]},...}
  任务编号直接用题目里的编号（可能是 F01 或 V01），原样照抄。
- 不输出任何解释文字、不加代码块标记。"""


def call(model: str, prompt: str, max_tokens: int, timeout: int = 600) -> tuple:
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2, "num_predict": max_tokens},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=payload, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return (
        body.get("response", "").strip(),
        body.get("eval_count", 0) + body.get("prompt_eval_count", 0),
        round(time.time() - t0, 2),
    )


def big_answer(task: str) -> tuple:
    prompt = (
        "请直接完成以下任务，给出可用的最终答案，不要复述任务，不要客套：\n\n" + task
    )
    return call(BIG_MODEL, prompt, 512)


def build_answers(tasks: list, limit: int) -> list:
    blocks = build_real_blocks(ENDPOINT)
    orch = Orchestrator(blocks)
    rows = []
    for i, t in enumerate(tasks[:limit], 1):
        task = t["task"]
        print("[{}/{}] {}".format(i, limit, t["id"]), flush=True)
        row = {"id": t["id"], "task": task, "label": t["label"]}

        t0 = time.time()
        _, results, single = orch.run(task, force_n=1)
        row["single"] = {
            "answer": single[:600],
            "tokens": sum(r.tokens for r in results),
            "latency_s": round(time.time() - t0, 2),
        }

        t0 = time.time()
        plan, results, mixture = orch.run(task, force_n=3)
        mix_tokens = sum(r.tokens for r in results)
        mix_latency = round(time.time() - t0, 2)
        # 融合 token 需另计：ModelFuser 的输出不在 Result 里，用一次额外调用统计不便，
        # 这里按实际融合结果长度近似估算（4 汉字≈1 token），并在报告注明为估算。
        fuse_tokens_est = len(mixture) // 2
        row["mixture"] = {
            "answer": mixture[:600],
            "blocks": len(results),
            "tokens": mix_tokens + fuse_tokens_est,
            "tokens_note": "含融合约 {} tokens（按字数估算）".format(fuse_tokens_est),
            "latency_s": mix_latency,
        }

        ans, tok, lat = big_answer(task)
        row["big"] = {
            "answer": ans[:600],
            "tokens": tok,
            "latency_s": lat,
            "model": BIG_MODEL,
        }
        print(
            "  单块 {:.1f}s/{}tok | 组合 {:.1f}s/{}tok | 27B {:.1f}s/{}tok".format(
                row["single"]["latency_s"],
                row["single"]["tokens"],
                mix_latency,
                row["mixture"]["tokens"],
                lat,
                tok,
            ),
            flush=True,
        )
        rows.append(row)
    return rows


def blind_judge(rows: list, batch_size: int = 5) -> dict:
    """把三方答案匿名映射为 A/B/C，分批交裁判（避免 prompt 超出上下文）。

    2026-12-08：v2 全量 50 条一次性提交时 27B 裁判返回 HTTP 400
    （prompt longer than context length）。改为每批 batch_size 条独立调用，
    单批仍超限则自动二分重试。各批分数/mapping 合并后返回，口径不变。
    """
    mapping = {}
    prepared = []
    for r in rows:
        order = ["single", "mixture", "big"]
        random.Random(r["id"]).shuffle(order)
        letters = "ABC"
        mapping[r["id"]] = {letters[i]: key for i, key in enumerate(order)}
        seg = ["\n【{}】{}\n".format(r["id"], r["task"])]
        for i, key in enumerate(order):
            seg.append(
                "{}: {}\n".format(letters[i], r[key]["answer"].replace("\n", " "))
            )
        prepared.append((r["id"], "".join(seg)))

    scores = {}
    tok_total = 0
    lat_total = 0.0
    raws = []

    def run_batch(items, depth=0):
        nonlocal tok_total, lat_total
        prompt = "".join([JUDGE_SYSTEM, "\n\n任务与答案：\n"] + [x[1] for x in items])
        try:
            text, tok, lat = call(JUDGE_MODEL, prompt, 12000, timeout=1200)
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and len(items) > 1 and depth < 5:
                body = exc.read().decode("utf-8", "replace")[:160]
                print(
                    "[裁判] 400 上下文超限，二分重试：{} 条 -> {} + {} | {}".format(
                        len(items), len(items) // 2, len(items) - len(items) // 2, body
                    ),
                    flush=True,
                )
                mid = len(items) // 2
                run_batch(items[:mid], depth + 1)
                run_batch(items[mid:], depth + 1)
                return
            raise
        tok_total += tok
        lat_total += lat
        raws.append(text[:300])
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                scores.update(json.loads(text[start : end + 1]))
            except json.JSONDecodeError as exc:
                print(
                    "[裁判] JSON 解析失败（{} 条批次）: {}".format(len(items), exc),
                    flush=True,
                )
                print(text[:300], flush=True)

    nbatch = (len(prepared) + batch_size - 1) // batch_size
    for i in range(0, len(prepared), batch_size):
        batch = prepared[i : i + batch_size]
        print(
            "裁判批次 {}/{}（{} 条）...".format(
                i // batch_size + 1, nbatch, len(batch)
            ),
            flush=True,
        )
        run_batch(batch)

    print(
        "裁判累计 {:.1f}s | {} tokens | 解析 {}/{} 条".format(
            lat_total, tok_total, len(scores), len(rows)
        ),
        flush=True,
    )
    return {
        "scores": scores,
        "mapping": mapping,
        "tokens": tok_total,
        "latency_s": lat_total,
        "raw": "".join(raws[:3]),
    }


def summarize(rows: list, judge: dict) -> dict:
    scores, mapping = judge["scores"], judge["mapping"]
    out = []
    for r in rows:
        item = {"id": r["id"], "label": r["label"]}
        m = mapping[r["id"]]
        for letter, key in m.items():
            sc = scores.get(r["id"], {}).get(letter)
            item[key] = {
                "blind_letter": letter,
                "scores": sc,
                "total": sum(sc) if isinstance(sc, list) and len(sc) == 4 else None,
                "tokens": r[key]["tokens"],
                "latency_s": r[key]["latency_s"],
                "answer": r[key]["answer"],
            }
        out.append(item)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50, help="评测条数，默认 50")
    ap.add_argument(
        "--v2", action="store_true", help="评测 v2 验证集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--judge-only",
        action="store_true",
        help="只重跑裁判，复用已有三方答案（裁判 JSON 被截断时用）",
    )
    ap.add_argument(
        "--from-answers",
        action="store_true",
        help="复用中间落盘的三方作答，只重跑裁判（作答已完成但裁判失败时用）",
    )
    args = ap.parse_args()
    version = "v2" if args.v2 else "v1"
    fname, outname, expected_sha = FROZEN_SETS[version]
    frozen = ROOT / fname
    out = ROOT.parent / outname
    answers_out = ROOT.parent / "compare_answers_{}.json".format(version)

    # 按建集时的 CRLF 落盘口径校验，跨平台一致（详见 ci_check.py 的 _frozen_sha）
    frozen_bytes = frozen.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if hashlib.sha256(frozen_bytes).hexdigest() != expected_sha:
        raise SystemExit("冻结集 SHA256 不符，拒绝评测")

    if args.from_answers:
        prev = json.loads(answers_out.read_text(encoding="utf-8"))
        rows = prev["rows"]
        print(
            "复用 {} 中 {} 条三方作答，仅重跑裁判".format(answers_out.name, len(rows)),
            flush=True,
        )
    elif args.judge_only:
        prev = json.loads(out.read_text(encoding="utf-8"))
        by_id = {
            t["id"]: t for t in json.loads(frozen.read_text(encoding="utf-8"))["tasks"]
        }
        rows = []
        for p in prev["rows"]:
            rows.append(
                {
                    "id": p["id"],
                    "task": by_id[p["id"]]["task"],
                    "label": p["label"],
                    "single": {
                        k: p["single"][k] for k in ("answer", "tokens", "latency_s")
                    },
                    "mixture": {
                        k: p["mixture"][k] for k in ("answer", "tokens", "latency_s")
                    },
                    "big": {k: p["big"][k] for k in ("answer", "tokens", "latency_s")},
                }
            )
        print("复用已有 {} 条三方答案，仅重跑裁判".format(len(rows)), flush=True)
    else:
        data = json.loads(frozen.read_text(encoding="utf-8"))
        rows = build_answers(data["tasks"], min(args.limit, len(data["tasks"])))
        # 作答先落盘：盲评失败时可 --from-answers 复用，避免昂贵的 27B 作答白跑
        answers_out.write_text(
            json.dumps(
                {
                    "meta": {
                        "frozen_set": version,
                        "frozen_sha": expected_sha,
                        "n": len(rows),
                    },
                    "rows": rows,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            "三方作答已落盘: {}（裁判失败可用 --from-answers 复用）".format(
                answers_out.name
            ),
            flush=True,
        )

    print("\n开始盲评（{} 条 × 3 方）...".format(len(rows)))
    judge = blind_judge(rows)
    if not judge["scores"]:
        raise SystemExit("裁判未返回可解析 JSON；可用 --judge-only 重试")
    summary = summarize(rows, judge)

    result = {
        "meta": {
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "frozen_set": version,
            "frozen_sha": expected_sha,
            "n": len(rows),
            "big_model": BIG_MODEL,
            "judge_model": JUDGE_MODEL,
            "judge_tokens": judge["tokens"],
            "judge_latency_s": judge["latency_s"],
            "judge_parsed": len(judge["scores"]),
        },
        "rows": summary,
        "blind_mapping": judge["mapping"],
    }
    out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("\n=== 盲评汇总（满分 20）===")
    for label, name in (
        ("single", "单块3B"),
        ("mixture", "组合3B"),
        ("big", "大模型27B"),
    ):
        vals = [r[label]["total"] for r in summary if r[label]["total"] is not None]
        toks = [r[label]["tokens"] for r in summary]
        lats = [r[label]["latency_s"] for r in summary]
        if vals:
            print(
                "{:<10} 平均分 {:.2f}/20 | 平均 token {:.0f} | 平均延迟 {:.1f}s | n={}".format(
                    name,
                    sum(vals) / len(vals),
                    sum(toks) / len(toks),
                    sum(lats) / len(lats),
                    len(vals),
                )
            )
    print("\n结果已写入:", out)


if __name__ == "__main__":
    main()
