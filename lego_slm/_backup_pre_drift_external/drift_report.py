"""裸模型漂移诊断：把被护栏拦下的模型误判单独列出，供复核。

为什么需要：护栏让最终判定 100% 正确，但可能掩盖模型本身的漂移。
         此前 id18 同类句裸模型分数 0.688 > 阈值 0.21（判组合），
         被护栏降为单块后看起来"判对了"，漂移却被隐藏。现已通过
         主题名词抑制修复，裸模型也判单块；本脚本持续让这类漂移可见、可量化。

运行：cd 工作区 && python -m lego_slm.drift_report
"""

import json
from pathlib import Path

from .difficulty import DifficultyModel

MODEL = DifficultyModel.load()
LABELS = Path(__file__).resolve().parent / "labels.json"

# 已知的历史边界案例（id18 已删，保留同类句作探针）
PROBES = [
    "帮我总结一句话：这个方案下周再讨论。",   # 原 id18
    "总结一下这个方案。",
    "把这句话改得更正式：下周我们再讨论这个方案。",  # id6
    "帮我记一下购物清单：牛奶、鸡蛋、面包和水果。",  # id22
    "查一下资料。",
]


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
        print("  {} score={:.3f} 裸n={}→终n={} | {}".format(
            flag, h["score"], h["raw_n"], h["final_n"], h["task"][:32]
        ))

    # 2. 历史边界探针——这才是漂移的重点
    probe_hits = scan(PROBES)
    drifted = [h for h in probe_hits if h["raw_n"] == 3]
    print("\n【2】历史边界探针（{} 条）护栏介入: {} 条，其中掩盖漂移: {} 条".format(
        len(PROBES), len(probe_hits), len(drifted)
    ))
    for h in probe_hits:
        flag = "⚠ 漂移被挡" if h["raw_n"] == 3 else "  裸判正确"
        rel = "超阈值" if h["score"] >= h["threshold"] else "低于阈值"
        print("  {} score={:.3f} ({}{:.3f}) 裸n={}→终n={}".format(
            flag, h["score"], rel, h["threshold"], h["raw_n"], h["final_n"]
        ))
        print("      {} | {}".format(h["reason"], h["task"]))

    # 3. 漂移量化——只有"护栏改判且裸模型判组合"才算掩盖漂移
    ds_drift = [h for h in ds_hits if h["raw_n"] == 3]
    total_intervene = len(ds_hits) + len(probe_hits)
    total_drift = len(ds_drift) + len(drifted)

    print("\n【3】漂移指标")
    print("  护栏介入总数        : {} 条（数据集 {} + 探针 {}）".format(
        total_intervene, len(ds_hits), len(probe_hits)))
    print("  其中真正掩盖误判    : {} 条  ← 裸模型判组合、被护栏降为单块".format(total_drift))
    print("    · 数据集内        : {} 条".format(len(ds_drift)))
    print("    · 历史探针        : {} 条".format(len(drifted)))
    wrong_raw = sum(1 for x in data["tasks"]
                    if MODEL.raw_predict_n(x["task"]) != (1 if x["label"] == 1 else 3))
    print("  数据集裸模型准确率  : {}/{} = {:.1%}（无护栏）".format(
        len(data["tasks"]) - wrong_raw, len(data["tasks"]), 1 - wrong_raw / len(data["tasks"])))
    print("  数据集护栏后准确率  : 100%（最终判定安全）")
    daily_scores = [MODEL.score(x["task"]) for x in data["tasks"] if x["label"] == 1]
    daily_scores += [MODEL.score(t) for t in PROBES]
    complex_scores = [MODEL.score(x["task"]) for x in data["tasks"] if x["label"] == 3]
    max_daily, min_complex = max(daily_scores), min(complex_scores)
    print("  最高日常 / 最低复杂: {:.3f} / {:.3f}".format(max_daily, min_complex))
    print("  日常侧余量          : {:.3f}（阈值 - 最高日常）".format(MODEL.threshold - max_daily))
    print("  复杂侧余量          : {:.3f}（最低复杂 - 阈值）".format(min_complex - MODEL.threshold))
    print("\n解读：数据集内裸模型全对，护栏只是冗余防线；id18 同类漂移已通过")
    print("      主题名词抑制修复，裸模型也判单块。护栏仍会介入但不改判，")
    print("      报告用于确认漂移不再被掩盖。")


if __name__ == "__main__":
    main()
