"""搁置护栏真实分数试跑：从 v10 冻结基线读取真实条目与分数，重放护栏规则。

用途：改动搁置护栏（HOLD_OFF_DAILY_RE）前后，用**真实分数**验证
「该拦的拦住、不该拦的放行」，并做反事实对照（屏蔽护栏后会掉回什么）。
只读运行：不改模型、不改词表、不改冻结集、不重训。

数据来源：frozen_v10_baseline.json 的 items（含每条真实 score / raw / final / want）。
重放时核对「当前模型算出的分数 == 基线记录的真实分数」，若不一致说明模型已被改动。

运行：
  python -m lego_slm.probe_hold_off_guard                    # 默认 10 条代表条目
  python -m lego_slm.probe_hold_off_guard --ids M13,M14,M29  # 指定条目
  python -m lego_slm.probe_hold_off_guard --all               # 全部 50 条

退出码：全部 PASS 且分数与基线一致为 0；否则为 1（可用于 CI）。
"""

import argparse
import hashlib
import json
from pathlib import Path

import lego_slm.difficulty as D
from .difficulty import DifficultyModel, guard_reason

MODEL = DifficultyModel.load()
ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "frozen_v10_baseline.json"

# 默认代表条目：护栏介入 / 搁置日常 / 唯一域弱命中 / 真编排 / 纯日常
DEFAULT_IDS = ("M13", "M14", "M10", "M11", "M12", "M27", "M29", "M33", "M35", "M01")


class _NoMatch:
    """屏蔽护栏用的假正则对象：search 永远返回 None。"""

    def search(self, text):
        return None


def _final_without_hold_off(task):
    """内存态屏蔽搁置护栏，返回 (final, reason)；不改变任何文件。"""
    original = D.HOLD_OFF_DAILY_RE
    D.HOLD_OFF_DAILY_RE = _NoMatch()
    try:
        reason = guard_reason(task)
        final = 1 if reason else (3 if MODEL.score(task) >= MODEL.threshold else 1)
        return final, reason
    finally:
        D.HOLD_OFF_DAILY_RE = original


def _scenario(reason):
    if "搁置类" in reason:
        return "搁置护栏"
    if "提醒类" in reason:
        return "提醒护栏"
    if "唯一专门域" in reason:
        return "通用弱命中"
    return "无护栏"


def probe(items, ids=None):
    """对每条重放护栏，返回审计行。"""
    rows = []
    for it in items:
        if ids is not None and it["id"] not in ids:
            continue
        task = it["task"]
        info = MODEL.intervene(task)
        cf_final, cf_reason = _final_without_hold_off(task)
        rows.append(
            {
                "id": it["id"],
                "scenario": _scenario(info["reason"]),
                "base_score": it["score"],
                "score": info["score"],
                "raw": info["raw_n"],
                "final": info["final_n"],
                "cf_final": cf_final,
                "cf_reason": cf_reason,
                "reason": info["reason"],
                "want": it["want"],
                # 基线 score 保留 4 位小数，容差按基线精度取 5e-5
                "score_ok": abs(info["score"] - it["score"]) < 5e-5,
                "ok": info["final_n"] == it["want"],
                "task": task,
            }
        )
    return rows


def print_table(rows):
    print(
        "{:<5} {:<10} {:<8} {:<8} {:<10} {:<11} {:<8} {:<6}".format(
            "ID",
            "场景",
            "基线分",
            "重放分",
            "raw→final",
            "去护栏final",
            "分数一致",
            "判定",
        )
    )
    for r in rows:
        print(
            "{:<5} {:<10} {:<8.4f} {:<8.4f} {:<10} {:<11} {:<8} {:<6}".format(
                r["id"],
                r["scenario"],
                r["base_score"],
                r["score"],
                "{}→{}".format(r["raw"], r["final"]),
                str(r["cf_final"]),
                "是" if r["score_ok"] else "否",
                "PASS" if r["ok"] else "FAIL",
            )
        )
        print("      理由: {}".format(r["reason"] or "(无)"))
        print("      {}".format(r["task"]))


def main():
    parser = argparse.ArgumentParser(description="搁置护栏真实分数试跑")
    parser.add_argument("--ids", help="逗号分隔的条目 ID，如 M13,M14,M29")
    parser.add_argument("--all", action="store_true", help="跑全部 50 条")
    args = parser.parse_args()

    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    items = data["items"]
    ids = set(args.ids.split(",")) if args.ids else None
    if not args.all and ids is None:
        ids = set(DEFAULT_IDS)

    md5 = hashlib.md5(D.MODEL_PATH.read_bytes()).hexdigest()[:12]
    base_md5 = data["model_fingerprint"]["md5"]
    rows = probe(items, None if args.all else ids)

    print("=== 搁置护栏真实分数试跑（数据源：frozen_v10_baseline.json）===")
    print(
        "模型 md5: {} (基线记录 {}) | 阈值 {:.3f} | 试跑 {} 条".format(
            md5, base_md5, MODEL.threshold, len(rows)
        )
    )
    if md5 != base_md5:
        print("[警告] 当前模型 md5 与基线记录不一致，分数对齐检查可能失败。")
    print()
    print_table(rows)

    rescued = [r for r in rows if r["cf_final"] == 3 and r["final"] == 1]
    intervened = [r for r in rows if r["raw"] == 3 and r["final"] == 1]
    bad_verdict = [r for r in rows if not r["ok"]]
    bad_score = [r for r in rows if not r["score_ok"]]

    print()
    print(
        "汇总：护栏拉回 {} 条（{}），反事实掉回组合 {} 条（{}），"
        "真编排放行 {} 条".format(
            len(intervened),
            ",".join(r["id"] for r in intervened) or "无",
            len(rescued),
            ",".join(r["id"] for r in rescued) or "无",
            sum(1 for r in rows if r["raw"] == 3 and r["final"] == 3),
        )
    )
    print(
        "判定 {}PASS / {}FAIL | 分数与基线一致 {}/{}".format(
            len(rows) - len(bad_verdict),
            len(bad_verdict),
            len(rows) - len(bad_score),
            len(rows),
        )
    )
    if bad_verdict or bad_score:
        print("[FAIL] 判定或分数偏离基线，请检查护栏改动与模型状态。")
        raise SystemExit(1)
    print("[PASS] 护栏行为与基线一致，未改任何文件。")


if __name__ == "__main__":
    main()
