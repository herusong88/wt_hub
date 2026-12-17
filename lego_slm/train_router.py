"""训练难度路由器：人工标注集训练权重与阈值，独立测试集 + 真实基准双重评测。

数据划分（分层，固定随机种子保证可复现）：
  train 38 条 -> 训练逻辑回归权重
  val   12 条 -> 校准决策阈值（日常误触发权重 x2；零损失区间取中点）
  test  16 条 -> 独立测试，不参与任何训练/校准
  ext    6 条 -> benchmark_results.json 的真实 Ollama 基准，纯外部验证
"""

import json
import random
from pathlib import Path
from typing import List, Tuple

from .difficulty import (
    DifficultyModel,
    calibrate_threshold,
    extract_features,
    fit_logistic,
    standardize,
)

ROOT = Path(__file__).resolve().parent.parent
LABELS = Path(__file__).resolve().parent / "labels.json"
BENCHMARK = ROOT / "benchmark_results.json"
MODEL_OUT = Path(__file__).resolve().parent / "difficulty_model.json"

# 阈值护栏：双侧安全余量下限、相邻重训允许的最大变动、触发提醒的上限
MARGIN_FLOOR = 0.10
MAX_THRESHOLD_SHIFT = 0.10
ALERT_THRESHOLD_SHIFT = 0.200
EXTRA_DAILY_PROBES = (
    "帮我总结一句话：这个方案下周再讨论。",
    "总结一下这个方案。",
)


def load_dataset() -> List[Tuple[str, int, str]]:
    d = json.loads(LABELS.read_text(encoding="utf-8"))
    return [(x["task"], x["label"], x.get("category", "")) for x in d["tasks"]]


def split_dataset(
    rows: List[Tuple[str, int, str]], seed: int = 7
) -> Tuple[List[Tuple[str, int, str]], ...]:
    """按标签分层划分 60% train / 20% val / 20% test。"""
    rng = random.Random(seed)
    by_label = {1: [], 3: []}
    for row in rows:
        by_label[row[1]].append(row)
    train, val, test = [], [], []
    for label, items in by_label.items():
        items = items[:]
        rng.shuffle(items)
        n_train = int(len(items) * 0.6)
        n_val = int(len(items) * 0.2)
        train.extend(items[:n_train])
        val.extend(items[n_train : n_train + n_val])
        test.extend(items[n_train + n_val :])
    rng.shuffle(train)
    rng.shuffle(val)
    rng.shuffle(test)
    return train, val, test


def load_external() -> List[Tuple[str, int, str]]:
    if not BENCHMARK.exists():
        return []
    data = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    seen = {}
    for r in data:
        seen[r["task"]] = 1 if r["type"] == "daily" else 3
    return [(t, lab, "外部基准") for t, lab in seen.items()]


def length_baseline(task: str) -> int:
    n = len(task)
    if n < 20:
        return 1
    if n < 60:
        return 2
    if n < 120:
        return 3
    return 4


def evaluate(
    name: str,
    rows: List[Tuple[str, int, str]],
    model: DifficultyModel,
    show: bool = False,
) -> dict:
    if not rows:
        return {}
    hits = 0
    daily_total = daily_false = complex_total = complex_miss = 0
    for task, label, _ in rows:
        pred = model.predict_n(task)
        want = 1 if label == 1 else 3
        ok = pred == want
        hits += ok
        if label == 1:
            daily_total += 1
            daily_false += pred > 1
        else:
            complex_total += 1
            complex_miss += pred == 1
        if show:
            print(
                "  [{}] 预测={} 期望={} score={:.3f} | {}".format(
                    "OK  " if ok else "MISS", pred, want, model.score(task), task[:34]
                )
            )
    acc = hits / len(rows)
    print(
        "{:<10} 准确率 {}/{} = {:.1%} | 日常误触发 {}/{} | 复杂漏触发 {}/{}".format(
            name,
            hits,
            len(rows),
            acc,
            daily_false,
            daily_total,
            complex_miss,
            complex_total,
        )
    )
    return {
        "acc": acc,
        "daily_false": daily_false,
        "complex_miss": complex_miss,
        "n": len(rows),
    }


def check_threshold_safety(
    model: DifficultyModel,
    rows: List[Tuple[str, int, str]],
    prev_threshold: float | None,
) -> List[str]:
    """重训后的阈值护栏：检查双侧余量与相对上次的变动。"""
    daily = [model.score(t) for t, lab, _ in rows if lab == 1]
    daily += [model.score(t) for t in EXTRA_DAILY_PROBES]
    complex_scores = [model.score(t) for t, lab, _ in rows if lab == 3]
    max_daily, min_complex = max(daily), min(complex_scores)
    daily_margin = model.threshold - max_daily
    complex_margin = min_complex - model.threshold

    print("\n=== 阈值护栏 ===")
    print(
        "  最高日常 {:.3f}（含 2 条漂移探针）| 最低复杂 {:.3f}".format(
            max_daily, min_complex
        )
    )
    print(
        "  当前阈值 {:.3f} | 日常余量 {:.3f} | 复杂余量 {:.3f}".format(
            model.threshold, daily_margin, complex_margin
        )
    )

    delta = None
    if prev_threshold is not None:
        delta = abs(model.threshold - prev_threshold)
        print("  上次阈值 {:.3f} | 变动 {:.3f}".format(prev_threshold, delta))
        if delta > ALERT_THRESHOLD_SHIFT:
            print(
                "  [提醒] 阈值变动 {:.3f} 已超过上限 {:.3f}，请立即人工复核！".format(
                    delta, ALERT_THRESHOLD_SHIFT
                )
            )

    problems = []
    if daily_margin < MARGIN_FLOOR:
        problems.append(
            "日常侧余量 {:.3f} < {:.2f}，日常任务有误触发风险".format(
                daily_margin, MARGIN_FLOOR
            )
        )
    if complex_margin < MARGIN_FLOOR:
        problems.append(
            "复杂侧余量 {:.3f} < {:.2f}，复杂任务有漏触发风险".format(
                complex_margin, MARGIN_FLOOR
            )
        )
    if delta is not None and delta > MAX_THRESHOLD_SHIFT:
        problems.append(
            "阈值相对上次变动 {:.3f} > {:.2f}，需人工复核".format(
                delta, MAX_THRESHOLD_SHIFT
            )
        )
    if not problems:
        print("  结果: PASS（双侧余量充足，阈值变动可控）")
    return problems


def main() -> None:
    all_rows = load_dataset()
    train, val, test = split_dataset(all_rows)
    ext = load_external()
    prev_threshold = None
    previous_model_bytes = None
    if MODEL_OUT.exists():
        previous_model_bytes = MODEL_OUT.read_bytes()
        prev_threshold = json.loads(previous_model_bytes.decode("utf-8"))["threshold"]
    print(
        "数据集: {} 条 | train {} / val {} / test {} | 外部基准 {} 条".format(
            len(all_rows), len(train), len(val), len(test), len(ext)
        )
    )

    # 阶段 1：训练集学权重
    w, b = fit_logistic(
        [extract_features(t) for t, _, _ in train], [lab for _, lab, _ in train]
    )
    _, means, stds = standardize([extract_features(t) for t, _, _ in train])
    model = DifficultyModel(w, b, means, stds, 0.5)

    # 阶段 2：验证集校准阈值（不碰测试集和外部基准）
    model.threshold = calibrate_threshold(
        [extract_features(t) for t, _, _ in val],
        [lab for _, lab, _ in val],
        model.w,
        model.b,
        model.means,
        model.stds,
    )
    problems = check_threshold_safety(model, all_rows, prev_threshold)
    if problems:
        print("\n[阈值护栏] 未通过，模型未保存：")
        for p in problems:
            print("  -", p)
        shift_problem = any(p.startswith("阈值相对上次变动") for p in problems)
        if shift_problem and previous_model_bytes is not None:
            MODEL_OUT.write_bytes(previous_model_bytes)
            print(
                "  - 已自动回滚 difficulty_model.json 至上一版（阈值 {:.3f}）".format(
                    prev_threshold
                )
            )
        elif shift_problem:
            print("  - 无上一版模型可回滚；已阻止写入")
        raise SystemExit(1)
    # 记录本次校准前的阈值，供 drift_report 输出相对上次的变动
    model.prev_threshold = prev_threshold
    model.save(MODEL_OUT)

    print("\n=== 权重 ===")
    for name, weight in zip(
        [
            "log_len",
            "domains",
            "steps",
            "clauses",
            "code",
            "verify",
            "retrieve",
            "plan",
            "cross_domain",
            "actions",
        ],
        w,
    ):
        print("  {:>12}: {:+.3f}".format(name, weight))
    print(
        "  threshold: {:.3f} (在 {} 条验证集上校准)".format(model.threshold, len(val))
    )

    # 阶段 3：三段评测
    print("\n=== 评测 ===")
    evaluate("train", train, model)
    evaluate("val", val, model)
    test_res = evaluate("test", test, model, show=True)
    ext_res = evaluate("external", ext, model)

    # 长度基线在同一批数据上的表现（对照）
    print("\n=== 长度基线对照（test 集）===")
    old_hits = old_false = 0
    for task, label, _ in test:
        pred = length_baseline(task)
        want = 1 if label == 1 else 3
        ok = (pred == 1 and want == 1) or (pred > 1 and want == 3)
        old_hits += ok
        if label == 1:
            old_false += pred > 1
    print(
        "长度基线 准确率 {}/{} = {:.1%} | 日常误触发 {}/{}".format(
            old_hits,
            len(test),
            old_hits / len(test),
            old_false,
            sum(1 for _, lab, _ in test if lab == 1),
        )
    )
    print(
        "学习模型 准确率 {:.1%} | 日常误触发 {}".format(
            test_res["acc"], test_res["daily_false"]
        )
    )
    print("\n模型已保存:", MODEL_OUT)


if __name__ == "__main__":
    main()
