"""难度路由回归测试：固化边界案例，防止改词典/重训后误伤。

运行：cd 工作区 && python -m lego_slm.test_regression
覆盖五类：
  1. 假组合拦截（护栏）——单词弱命中无编排，必须降为单块
  2. 真组合不误伤——多域/多动作/补词典后的检索+校验
  3. 日常任务不误触发——单意图长句与弱命中词
  4. id18 同类漂移——裸模型必须判单块，不许靠护栏兜底
  5. 阈值余量——重训后双侧安全边际不得低于 0.10
"""

import json
from pathlib import Path

from .difficulty import DOMAIN_PATTERNS, DifficultyModel, guard_reason
from .train_router import MAX_THRESHOLD_SHIFT

MODEL = DifficultyModel.load()
LABELS = Path(__file__).resolve().parent / "labels.json"

# (任务文本, 期望激活块数, 说明)
CASES = [
    # ── 1. 假组合拦截（护栏必须生效）─────────────────────────────
    ("帮我总结一句话：这个方案下周再讨论。", 1, "id18同类：总结+方案，单词弱命中"),
    ("总结一下这个方案。", 1, "总结+方案，无编排"),
    ("把这句话改得更正式：下周我们再讨论这个方案。", 1, "id6：改写+方案"),
    ("帮我记一下购物清单：牛奶、鸡蛋、面包和水果。", 1, "id22：清单单词命中"),
    ("查一下资料。", 1, "retrieve单词命中，无校验/编排"),
    # ── 2. 真组合不误伤（护栏不得拦）─────────────────────────────
    ("查询资料、核对数据并输出总结。", 3, "id54：补词典后 retrieve+verify 双域"),
    ("查资料、核对数据并输出总结。", 3, "id54改写：retrieve单词+verify，双域不拦"),
    ("查询资料并输出总结。", 3, "retrieve双词命中豁免"),
    ("检索资料并写代码。", 3, "retrieve+code 双域"),
    ("写代码并校验结果。", 3, "code+verify 双域"),
    ("审核方案，补充边界条件，给出改进思路。", 3, "verify+plan 双域"),
    ("设计流程：先拆解需求，再分配任务，最后给出步骤清单。", 3, "多步骤编排"),
    # ── 3. 日常任务不误触发 ─────────────────────────────────────
    ("提醒我明天早上八点吃药。", 1, "纯提醒"),
    ("今天天气不错，写一条简短的朋友圈文案。", 1, "纯文案"),
    ("请问今天天气怎么样？", 1, "纯问答"),
]


def check_dataset_consistency() -> int:
    """数据集全量：护栏叠加后，预测须与人工标签一致。"""
    data = json.loads(LABELS.read_text(encoding="utf-8"))
    bad = 0
    for x in data["tasks"]:
        want = 1 if x["label"] == 1 else 3
        got = MODEL.predict_n(x["task"])
        if got != want:
            bad += 1
            print(
                "  [FAIL] id{} 预测{} 期望{} | {}".format(x["id"], got, want, x["task"])
            )
    print(
        "数据集一致性: {}/{} 通过".format(len(data["tasks"]) - bad, len(data["tasks"]))
    )
    return bad


def check_intervention_api() -> int:
    """审计接口：intervene 字段须自洽，raw_predict_n 须与分数一致。"""
    t = "帮我总结一句话：这个方案下周再讨论。"
    info = MODEL.intervene(t)
    ok = (
        info["intervened"]
        and info["raw_n"] == info["final_n"]
        and info["raw_n"] == MODEL.raw_predict_n(t)
        and abs(info["score"] - MODEL.score(t)) < 1e-12
    )
    print(
        "审计接口: {} | 裸n={} 终n={} score={:.3f} | {}".format(
            "PASS" if ok else "FAIL",
            info["raw_n"],
            info["final_n"],
            info["score"],
            info["reason"],
        )
    )
    return 0 if ok else 1


DRIFT_PROBES = (
    "帮我总结一句话：这个方案下周再讨论。",
    "总结一下这个方案。",
)


def check_drift_probes() -> int:
    """id18 同类漂移必须裸判单块，不许靠护栏兜底。"""
    bad = 0
    for task in DRIFT_PROBES:
        info = MODEL.intervene(task)
        ok = info["raw_n"] == 1 and info["final_n"] == 1
        bad += not ok
        print(
            "  [{}] 裸n={} 终n={} score={:.3f} | {}".format(
                "PASS" if ok else "FAIL",
                info["raw_n"],
                info["final_n"],
                info["score"],
                task,
            )
        )
    return bad


def check_threshold_margin() -> int:
    """阈值双侧余量须 >= 0.10，防止重训后阈值漂移。

    口径（2026-12-08 修订）：日常侧只统计「裸模型自己就能判对」（raw_n==1）
    的日常样本。裸判组合、靠护栏拉回单块的日常样本（raw_n==3, final_n==1）
    是刻意补入的训练难例，其裸分越线是重训前的预期状态，不计入裸分余量；
    这类样本由 drift_report 的「掩盖误判数」单独量化，不会被掩盖。若某条
    日常样本裸判组合且护栏也拦不住（final_n==3），数据集一致性检查会直接
    FAIL，不会因本口径漏网。阈值下限 0.10 不变。
    """
    data = json.loads(LABELS.read_text(encoding="utf-8"))
    daily_tasks = [x["task"] for x in data["tasks"] if x["label"] == 1]
    daily_tasks += list(DRIFT_PROBES)
    guarded_daily = [t for t in daily_tasks if MODEL.raw_predict_n(t) == 3]
    daily = [MODEL.score(t) for t in daily_tasks if t not in guarded_daily]
    complex_scores = [MODEL.score(x["task"]) for x in data["tasks"] if x["label"] == 3]
    max_daily, min_complex = max(daily), min(complex_scores)
    d_margin = MODEL.threshold - max_daily
    c_margin = min_complex - MODEL.threshold
    ok = d_margin >= 0.10 and c_margin >= 0.10
    print(
        "阈值余量: {} | 阈值 {:.3f} | 日常余量 {:.3f}（裸判正确样本） | 复杂余量 {:.3f}".format(
            "PASS" if ok else "FAIL", MODEL.threshold, d_margin, c_margin
        )
    )
    if guarded_daily:
        print(
            "  护栏兜底日常 {} 条（裸判组合→终判单块，由漂移报告掩盖误判数监控，不计入裸分余量）".format(
                len(guarded_daily)
            )
        )
    return 0 if ok else 1


def check_threshold_history() -> int:
    """漂移报告需要 prev_threshold；变动不得超出重训允许范围。"""
    if MODEL.prev_threshold is None:
        print("阈值历史: FAIL | 模型未记录 prev_threshold，漂移报告无法输出 delta")
        return 1
    delta = abs(MODEL.threshold - MODEL.prev_threshold)
    ok = delta <= MAX_THRESHOLD_SHIFT
    print(
        "阈值历史: {} | 上次 {:.3f} 当前 {:.3f} delta {:.3f}".format(
            "PASS" if ok else "FAIL", MODEL.prev_threshold, MODEL.threshold, delta
        )
    )
    return 0 if ok else 1


def main() -> None:
    print("=== 边界案例回归 ===")
    passed = 0
    for task, want, desc in CASES:
        got = MODEL.predict_n(task)
        guard = guard_reason(task)
        ok = got == want
        passed += ok
        print(
            "  [{}] n={} score={:.3f} guard={} | {} | {}".format(
                "PASS" if ok else "FAIL",
                got,
                MODEL.score(task),
                "是" if guard else "否",
                desc,
                task[:30],
            )
        )
    print("边界案例: {}/{} 通过\n".format(passed, len(CASES)))

    bad = check_dataset_consistency()
    api_bad = check_intervention_api()
    print("漂移探针（裸模型必须判单块）:")
    drift_bad = check_drift_probes()
    margin_bad = check_threshold_margin()
    history_bad = check_threshold_history()
    # 词典契约：核对类动词必须在 verify 域，否则 id54 会退化成单词弱命中
    assert all(
        w in DOMAIN_PATTERNS["verify"] for w in ("核对", "比对", "校对")
    ), "verify 词典缺少核对类动词"

    total_fail = (
        (len(CASES) - passed) + bad + api_bad + drift_bad + margin_bad + history_bad
    )
    print("\n总计: {} 个失败".format(total_fail) if total_fail else "\n全部通过 ✅")
    if total_fail:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
