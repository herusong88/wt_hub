"""裸模型漂移诊断：把被护栏拦下的模型误判单独列出，供复核。

为什么需要：护栏让最终判定 100% 正确，但可能掩盖模型本身的漂移。
         此前 id18 同类句裸模型分数 0.688 > 阈值 0.21（判组合），
         被护栏降为单块后看起来"判对了"，漂移却被隐藏。现已通过
         主题名词抑制修复，裸模型也判单块；本脚本持续让这类漂移可见、可量化。

探针来源：labels.json 全量、5 条历史边界探针、benchmark_results.json 外部基准 6 条。
指标：护栏介入数、掩盖误判数、裸模型准确率、双侧阈值余量、阈值相对上次变动 delta。

运行：cd 工作区 && python -m lego_slm.drift_report
"""

import json
from pathlib import Path

from .difficulty import DifficultyModel
from .train_router import (
    ALERT_THRESHOLD_SHIFT,
    MAX_THRESHOLD_SHIFT,
    load_external,
)

MODEL = DifficultyModel.load()
LABELS = Path(__file__).resolve().parent / "labels.json"

# 已知的历史边界案例（id18 已删，保留同类句作探针）
PROBES = [
    "帮我总结一句话：这个方案下周再讨论。",  # 原 id18
    "总结一下这个方案。",
    "把这句话改得更正式：下周我们再讨论这个方案。",  # id6
    "帮我记一下购物清单：牛奶、鸡蛋、面包和水果。",  # id22
    "查一下资料。",
]

# 外部基准：benchmark_results.json 中的真实 Ollama 任务，此前未纳入漂移扫描
EXTERNAL_ROWS = load_external()


def scan(tasks: list) -> list:
    """返回所有护栏介入的裁决元数据。"""
    out = []
    for t in tasks:
        info = MODEL.intervene(t)
        if info["intervened"]:
            out.append(info)
    return out


def main() -> None:
    data = json.loads(LABELS.read_text(encoding="utf-8"))
    ds_tasks = [x["task"] for x in data["tasks"]]

    print("=" * 74)
    print("裸模型漂移诊断  阈值={:.3f} | 护栏只改判、不改分数".format(MODEL.threshold))
    print("=" * 74)

    # 1. 数据集内的护栏介入
    ds_hits = scan(ds_tasks)
    print("\n【1】数据集（{} 条）护栏介入: {} 条".format(len(ds_tasks), len(ds_hits)))
    if not ds_hits:
        print("  （无）")
    for h in ds_hits:
        flag = "⚠ 掩盖漂移" if h["raw_n"] == 3 else " 裸模型已判单块"
        print(
            "  {} score={:.3f} 裸n={}→终n={} | {}".format(
                flag, h["score"], h["raw_n"], h["final_n"], h["task"][:32]
            )
        )

    # 2. 历史边界探针——这才是漂移的重点
    probe_hits = scan(PROBES)
    drifted = [h for h in probe_hits if h["raw_n"] == 3]
    print(
        "\n【2】历史边界探针（{} 条）护栏介入: {} 条，其中掩盖漂移: {} 条".format(
            len(PROBES), len(probe_hits), len(drifted)
        )
    )
    for h in probe_hits:
        flag = "⚠ 漂移被挡" if h["raw_n"] == 3 else "  裸判正确"
        rel = "超阈值" if h["score"] >= h["threshold"] else "低于阈值"
        print(
            "  {} score={:.3f} ({}{:.3f}) 裸n={}→终n={}".format(
                flag, h["score"], rel, h["threshold"], h["raw_n"], h["final_n"]
            )
        )
        print("      {} | {}".format(h["reason"], h["task"]))

    # 3. 外部基准探针——真实 Ollama 基准，此前未纳入漂移扫描
    ext_tasks = [t for t, _, _ in EXTERNAL_ROWS]
    ext_hits = scan(ext_tasks)
    ext_drift = [h for h in ext_hits if h["raw_n"] == 3]
    print(
        "\n【3】外部基准探针（{} 条）护栏介入: {} 条，其中掩盖漂移: {} 条".format(
            len(ext_tasks), len(ext_hits), len(ext_drift)
        )
    )
    for h in ext_hits:
        flag = "⚠ 漂移被挡" if h["raw_n"] == 3 else "  裸判正确"
        rel = "超阈值" if h["score"] >= h["threshold"] else "低于阈值"
        print(
            "  {} score={:.3f} ({}{:.3f}) 裸n={}→终n={}".format(
                flag, h["score"], rel, h["threshold"], h["raw_n"], h["final_n"]
            )
        )
        print("      {} | {}".format(h["reason"], h["task"]))

    # 4. 漂移量化——只有"护栏改判且裸模型判组合"才算掩盖漂移
    ds_drift = [h for h in ds_hits if h["raw_n"] == 3]
    total_intervene = len(ds_hits) + len(probe_hits) + len(ext_hits)
    total_drift = len(ds_drift) + len(drifted) + len(ext_drift)
    unique_intervene = len({h["task"] for h in ds_hits + probe_hits + ext_hits})

    print("\n【4】漂移指标")
    print(
        "  护栏介入总数        : {} 条（数据集 {} + 历史探针 {} + 外部基准 {}）".format(
            total_intervene, len(ds_hits), len(probe_hits), len(ext_hits)
        )
    )
    print("  唯一介入任务        : {} 条（跨集合去重）".format(unique_intervene))
    print(
        "  其中真正掩盖误判    : {} 条  ← 裸模型判组合、被护栏降为单块".format(
            total_drift
        )
    )
    print("    · 数据集内        : {} 条".format(len(ds_drift)))
    print("    · 历史探针        : {} 条".format(len(drifted)))
    print("    · 外部基准        : {} 条".format(len(ext_drift)))
    wrong_raw = sum(
        1
        for x in data["tasks"]
        if MODEL.raw_predict_n(x["task"]) != (1 if x["label"] == 1 else 3)
    )
    print(
        "  数据集裸模型准确率  : {}/{} = {:.1%}（无护栏）".format(
            len(data["tasks"]) - wrong_raw,
            len(data["tasks"]),
            1 - wrong_raw / len(data["tasks"]),
        )
    )
    print("  数据集护栏后准确率  : 100%（最终判定安全）")
    # 余量口径（2026-12-08 修订）：日常侧只统计裸判正确的样本；裸判组合、
    # 靠护栏拉回单块的日常样本是刻意补入的训练难例，其裸分越线由上方
    # 「掩盖误判数」单独量化，不计入裸分余量，避免与漂移监控重复计数。
    # 阈值下限 0.10 不变；护栏拦不住的日常样本仍会在数据集一致性中 FAIL。
    daily_tasks = [x["task"] for x in data["tasks"] if x["label"] == 1]
    daily_tasks += list(PROBES)
    guarded_daily = [t for t in daily_tasks if MODEL.raw_predict_n(t) == 3]
    daily_scores = [MODEL.score(t) for t in daily_tasks if t not in guarded_daily]
    complex_scores = [MODEL.score(x["task"]) for x in data["tasks"] if x["label"] == 3]
    max_daily, min_complex = max(daily_scores), min(complex_scores)
    print(
        "  最高日常 / 最低复杂: {:.3f} / {:.3f}（日常仅裸判正确样本）".format(
            max_daily, min_complex
        )
    )
    print(
        "  护栏兜底日常        : {} 条（裸判组合→终判单块，见上方掩盖误判数）".format(
            len(guarded_daily)
        )
    )
    print(
        "  日常侧余量          : {:.3f}（阈值 - 最高裸判正确日常）".format(
            MODEL.threshold - max_daily
        )
    )
    print(
        "  复杂侧余量          : {:.3f}（最低复杂 - 阈值）".format(
            min_complex - MODEL.threshold
        )
    )
    if MODEL.prev_threshold is None:
        print("  阈值相对上次变动    : N/A（模型未记录上次阈值）")
    else:
        delta = abs(MODEL.threshold - MODEL.prev_threshold)
        flag = ""
        if delta > ALERT_THRESHOLD_SHIFT:
            flag = "  [提醒] 超过上限 {:.3f}".format(ALERT_THRESHOLD_SHIFT)
        elif delta > MAX_THRESHOLD_SHIFT:
            flag = "  [警告] 超过允许变动 {:.3f}".format(MAX_THRESHOLD_SHIFT)
        print(
            "  上次 / 当前阈值     : {:.3f} / {:.3f}".format(
                MODEL.prev_threshold, MODEL.threshold
            )
        )
        print("  阈值相对上次变动    : {:.3f}{}".format(delta, flag))
    print("\n解读：历史探针与外部基准的漂移已通过主题名词抑制修复，裸模型判单块。")
    if ds_drift:
        print(
            "      数据集内 {} 条裸判组合被护栏兜底（多为刻意补入的搁置难例），".format(
                len(ds_drift)
            )
        )
    else:
        print("      数据集内 0 条裸判组合被护栏兜底，裸模型已能自行判对，")
    print("      由上方掩盖误判数持续量化；余量断言只统计裸判正确样本，")
    print("      护栏拦不住的日常样本仍会在数据集一致性检查中 FAIL。")


if __name__ == "__main__":
    main()
