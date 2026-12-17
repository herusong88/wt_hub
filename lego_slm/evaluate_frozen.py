"""冻结集只读评测：唯一被允许读取 frozen_test.json 的判定脚本。

用途：
  - 检验路由模型在从未参与训练/校准/护栏开发的数据上的真实泛化能力。
  - 校验冻结文件 SHA256，任何改动（包括标注修订）都会阻断。
  - 训练脚本 train_router.py、回归 test_regression.py、漂移 drift_report.py
    一律不得读取本文件，避免冻结集被间接用于调参。

运行：python -m lego_slm.evaluate_frozen           （v1 诊断集）
      python -m lego_slm.evaluate_frozen --v2      （v2 验证集）
      python -m lego_slm.evaluate_frozen --v3      （v3 第二轮诊断集）
      python -m lego_slm.evaluate_frozen --v4      （v4 第三轮验证集）
      python -m lego_slm.evaluate_frozen --v5      （v5：Y28 修复后已被污染，94% 非纯验证）
      python -m lego_slm.evaluate_frozen --v6      （v6 纯验证集：检验「写几条」修法泛化，74%）
      python -m lego_slm.evaluate_frozen --v7      （v7：先冻结测基线再改，改后验证集 92%）
      python -m lego_slm.evaluate_frozen --v8      （v8 纯泛化验证集：检验 v7 三大改动的独立泛化）
      python -m lego_slm.evaluate_frozen --v9      （v9：先冻结测基线再改，改后验证集）
      python -m lego_slm.evaluate_frozen --v10     （v10：删除 15 词后的全新纯泛化集）
      python -m lego_slm.evaluate_frozen --v11     （v11：补搁置样本重训后的全新纯泛化集）
      python -m lego_slm.evaluate_frozen --v12     （v12：v11 三条改词表并重训后的全新纯泛化集）
"""

import argparse
import hashlib
import json
from pathlib import Path

from .difficulty import DifficultyModel

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "difficulty_model.json"

# 冻结时记录的哈希；任何对冻结集的修改都会导致校验失败。
FROZEN_SETS = {
    "v1": (
        "frozen_test.json",
        "b5df6cddf2b7e56469bc49cf9948ecb9fe9c4ba54824d9243e6f665c9c473d1c",
    ),
    "v2": (
        "frozen_test_v2.json",
        "8e3b595f5b66e561f48d452479d2b0e6a6dc16a80c053fdb94995c9e5476a7ec",
    ),
    "v3": (
        "frozen_test_v3.json",
        "bb4ee0e6b27cb0fd63a8dbd6565896c28ac9d2277bed5f35663418f355152299",
    ),
    "v4": (
        "frozen_test_v4.json",
        "c602b18c79aad34431667fbfd7e40f6093573bb76617eb4e22e8cfded6ddda8c",
    ),
    "v5": (
        "frozen_test_v5.json",
        "efef7916bda9e35a6b77d413165c7ec2b523b3f7b48e22d2f7bb5f4770569f02",
    ),
    "v6": (
        "frozen_test_v6.json",
        "b21339df462b3958e27346585e7ec74d75e78e5d0159f542af6a77cd9d890871",
    ),
    "v7": (
        "frozen_test_v7.json",
        "14a3a4f5b24e6d0a1348915b482f333572da6667f769a328f70bef8004aeb19a",
    ),
    "v8": (
        "frozen_test_v8.json",
        "2c2b5e6ef20109738fc444a62af5ffb925e1ae23c78bb044d3d158a7282119d4",
    ),
    "v9": (
        "frozen_test_v9.json",
        "71dcd11f826a20aa5766437f3a6c762e151b9f1404ec2a9563be708e09e7af36",
    ),
    "v10": (
        "frozen_test_v10.json",
        "39e2fcecfc0b1711cb386eede57727b13d82a646b9ec63e7593b4c2837274d08",
    ),
    "v11": (
        "frozen_test_v11.json",
        "25c414115a1da620d453c67353f22c308ad994f905f7ad8800bb4678c1a04fa6",
    ),
    "v12": (
        "frozen_test_v12.json",
        "c25f72dc169802981a87e9712e02f118673725a653f7f0f082d2ab1b65383492",
    ),
}


def _frozen_sha(path: Path) -> str:
    """按建集时的 CRLF 落盘口径计算 SHA256，跨平台一致（详见 ci_check.py）。"""
    data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return hashlib.sha256(data).hexdigest()


def verify_frozen(frozen: Path, expected_sha: str) -> bool:
    if not frozen.exists():
        print("[冻结校验] 缺少 {}".format(frozen.name))
        return False
    sha = _frozen_sha(frozen)
    if sha != expected_sha:
        print("[冻结校验] SHA256 不符！期望 {}，实际 {}".format(expected_sha, sha))
        print("             冻结集不可修改；若确需换集，请新建下一版本并同步更新哈希。")
        return False
    print("[冻结校验] {} SHA256 一致，文件未被改动".format(frozen.name))
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--v2", action="store_true", help="评测 v2 验证集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--v3", action="store_true", help="评测 v3 第二轮诊断集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--v4", action="store_true", help="评测 v4 第三轮验证集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--v5", action="store_true", help="评测 v5（Y28 修复后已污染，非纯验证）"
    )
    ap.add_argument(
        "--v6", action="store_true", help="评测 v6 纯验证集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--v7", action="store_true", help="评测 v7（先冻结测基线再改的改后验证集）"
    )
    ap.add_argument(
        "--v8", action="store_true", help="评测 v8 纯泛化验证集（默认 v1 诊断集）"
    )
    ap.add_argument(
        "--v9", action="store_true", help="评测 v9（先冻结测基线再改的改后验证集）"
    )
    ap.add_argument(
        "--v10", action="store_true", help="评测 v10（删除 15 词后的全新纯泛化集）"
    )
    ap.add_argument(
        "--v11", action="store_true", help="评测 v11（补搁置样本重训后的全新纯泛化集）"
    )
    ap.add_argument(
        "--v12",
        action="store_true",
        help="评测 v12（v11 三条改词表并重训后的全新纯泛化集）",
    )
    ap.add_argument(
        "--tag", default="", help="结果标签，用于区分改进前/后基线，如 '改进前基线'"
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
    fname, expected_sha = FROZEN_SETS[version]
    frozen = ROOT / fname

    if not verify_frozen(frozen, expected_sha):
        raise SystemExit(1)
    data = json.loads(frozen.read_text(encoding="utf-8"))
    tasks = data["tasks"]
    model = DifficultyModel.load()

    hits = daily_false = complex_miss = 0
    daily_total = complex_total = 0
    tag = " | {}".format(args.tag) if args.tag else ""
    print(
        "\n=== 冻结集 {} 评测（{} 条，训练/调参全程未接触）{} ===".format(
            version, len(tasks), tag
        )
    )
    print(
        "阈值 {:.3f} | 模型 md5 {}".format(
            model.threshold, hashlib.md5(MODEL.read_bytes()).hexdigest()[:12]
        )
    )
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
            print(
                "  [MISS] {} 预测={} 期望={} score={:.3f} | {}".format(
                    t["id"], got, want, model.score(t["task"]), t["task"]
                )
            )

    print(
        "\n准确率 {}/{} = {:.1%} | 日常误触发 {}/{} | 复杂漏触发 {}/{}".format(
            hits,
            len(tasks),
            hits / len(tasks),
            daily_false,
            daily_total,
            complex_miss,
            complex_total,
        )
    )
    print(
        "结论: {}".format(
            "冻结集通过，模型具备独立泛化能力 ✅"
            if hits == len(tasks)
            else "冻结集存在误判，说明此前的 100% 含过拟合成分 ⚠"
        )
    )


if __name__ == "__main__":
    main()
