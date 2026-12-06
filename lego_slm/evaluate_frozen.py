"""冻结集只读评测：唯一被允许读取 frozen_test.json 的判定脚本。

用途：
  - 检验路由模型在从未参与训练/校准/护栏开发的数据上的真实泛化能力。
  - 校验冻结文件 SHA256，任何改动（包括标注修订）都会阻断。
  - 训练脚本 train_router.py、回归 test_regression.py、漂移 drift_report.py
    一律不得读取本文件，避免冻结集被间接用于调参。

运行：python -m lego_slm.evaluate_frozen
"""

import hashlib
import json
from pathlib import Path

from .difficulty import DifficultyModel

ROOT = Path(__file__).resolve().parent
FROZEN = ROOT / "frozen_test.json"
MODEL = ROOT / "difficulty_model.json"

# 冻结时记录的哈希；任何对 frozen_test.json 的修改都会导致校验失败。
EXPECTED_SHA = "b5df6cddf2b7e56469bc49cf9948ecb9fe9c4ba54824d9243e6f665c9c473d1c"


def verify_frozen() -> bool:
    if not FROZEN.exists():
        print("[冻结校验] 缺少 frozen_test.json")
        return False
    sha = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    if sha != EXPECTED_SHA:
        print("[冻结校验] SHA256 不符！期望 {}，实际 {}".format(EXPECTED_SHA, sha))
        print("             冻结集不可修改；若确需换集，请新建 frozen_test_v2 并同步更新哈希。")
        return False
    print("[冻结校验] SHA256 一致，文件未被改动")
    return True


def main() -> None:
    if not verify_frozen():
        raise SystemExit(1)
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    tasks = data["tasks"]
    model = DifficultyModel.load()

    hits = daily_false = complex_miss = 0
    daily_total = complex_total = 0
    print("\n=== 冻结集评测（{} 条，训练/调参全程未接触）===".format(len(tasks)))
    print("阈值 {:.3f} | 模型 md5 {}".format(
        model.threshold, hashlib.md5(MODEL.read_bytes()).hexdigest()[:12]))
    for t in tasks:
        want = 1 if t["label"] == 1 else 3
        got = model.predict_n(t["task"])
        ok = got == want
        hits += ok
        if t["label"] == 1:
            daily_total += 1
            daily_false += got > 1
        else:
            complex_total += 1
            complex_miss += got == 1
        if not ok:
            print("  [MISS] {} 预测={} 期望={} score={:.3f} | {}".format(
                t["id"], got, want, model.score(t["task"]), t["task"]))

    print("\n准确率 {}/{} = {:.1%} | 日常误触发 {}/{} | 复杂漏触发 {}/{}".format(
        hits, len(tasks), hits / len(tasks), daily_false, daily_total, complex_miss, complex_total))
    print("结论: {}".format(
        "冻结集通过，模型具备独立泛化能力 ✅" if hits == len(tasks)
        else "冻结集存在误判，说明此前的 100% 含过拟合成分 ⚠"))


if __name__ == "__main__":
    main()
