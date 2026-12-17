"""抽查真实基准答案：检测残留任务复述、来源标识、引导语、prompt 标记、空答案。

只检查 combination（mixture）答案——单块答案不经过融合清洗，检测无意义。
相似度比对直接复用融合器 fusion.py 的切句正则与归一化逻辑，避免两套标准漂移。

用法（在项目根目录）：
  python -m lego_slm.audit_fusion_output              # 检查全部组合答案
  python -m lego_slm.audit_fusion_output --limit 3    # 随机抽查 3 条
  python -m lego_slm.audit_fusion_output --seed 7     # 固定随机种子，结果可复现
  python -m lego_slm.audit_fusion_output --file xxx.json

退出码：0 全部干净；1 存在异常（便于接入 CI / 发布前检查）。
"""

import argparse
import json
import random
import re
from difflib import SequenceMatcher
from pathlib import Path

from .fusion import (
    ECHO_MIN_RATIO,
    TASK_ECHO_SENT_RE,
    _purify_for_compare,
)

DEFAULT_RESULT = Path(__file__).resolve().parent.parent / "benchmark_results.json"

# 来源标识泄漏：块名、可引用标签、机械拼接特征
LEAK_RE = re.compile(
    r"小脑[ABCD]|通用块|代码块|校验块|草稿\s*\d|助手|"
    r"综合\s*\d+\s*块|主答案|综合各|作答内容|补充："
)
# 开头引导语残影
LEAD_RE = re.compile(
    r"^(?:好的|当然|没问题|收到|明白了)[，,。.!！]"
    r"|^根据(?:您的?|任务的?)?要求[，,：:]"
    r"|^以下是综合后的答案[：:]"
    r"|^[^。]{4,120}[。]\s*以下是(?:综合后的?)?(?:答案|回答|结果)[：:]"
)
# prompt 收尾标记残影
MARK_RE = re.compile(r"^\*{0,2}(?:最终答案|最终回答|最终输出|答案)\*{0,2}\s*[：:]\s*")


def leading_echo_ratio(task: str, answer: str) -> float:
    """答案首句与原始任务的相似度，复用融合器同一套比对逻辑。"""
    m = TASK_ECHO_SENT_RE.match(answer.strip())
    if not m:
        return 0.0
    return SequenceMatcher(
        None, _purify_for_compare(task), _purify_for_compare(m.group(1))
    ).ratio()


def audit_row(row: dict) -> dict:
    """审计单条答案，返回各项检查结果。"""
    task, answer = row["task"], row["answer"]
    leaks = sorted(set(LEAK_RE.findall(answer)))
    lead = bool(LEAD_RE.match(answer.strip()))
    mark = bool(MARK_RE.match(answer.strip()))
    echo = leading_echo_ratio(task, answer)
    empty = not answer.strip()
    ok = not leaks and not lead and not mark and echo < ECHO_MIN_RATIO and not empty
    return {
        "ok": ok,
        "leaks": leaks,
        "lead": lead,
        "mark": mark,
        "echo": echo,
        "empty": empty,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="抽查真实答案的清洗残留")
    parser.add_argument(
        "--file", type=Path, default=DEFAULT_RESULT, help="基准结果 JSON"
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="随机抽查条数，0=全部组合答案"
    )
    parser.add_argument("--seed", type=int, default=None, help="随机种子，便于复现抽样")
    args = parser.parse_args()

    if not args.file.exists():
        print("结果文件不存在: {}".format(args.file))
        return 1
    rows = json.loads(args.file.read_text(encoding="utf-8"))
    mix = [r for r in rows if r.get("mode") == "mixture"]
    if not mix:
        print("没有组合模式答案可查。")
        return 0

    if args.limit and args.limit < len(mix):
        picked = random.Random(args.seed).sample(mix, args.limit)
    else:
        picked = mix

    print("抽查文件: {}".format(args.file))
    print(
        "组合答案 {} 条，本次抽查 {} 条（复述阈值 {:.2f}）\n".format(
            len(mix), len(picked), ECHO_MIN_RATIO
        )
    )

    counts = {"leak": 0, "lead": 0, "mark": 0, "echo": 0, "empty": 0}
    bad = 0
    for i, row in enumerate(picked, 1):
        a = audit_row(row)
        bad += not a["ok"]
        counts["leak"] += bool(a["leaks"])
        counts["lead"] += a["lead"]
        counts["mark"] += a["mark"]
        counts["echo"] += a["echo"] >= ECHO_MIN_RATIO
        counts["empty"] += a["empty"]

        flags = []
        if a["leaks"]:
            flags.append("来源标识={}".format(a["leaks"]))
        if a["lead"]:
            flags.append("引导语")
        if a["mark"]:
            flags.append("标记残影")
        if a["echo"] >= ECHO_MIN_RATIO:
            flags.append("残留复述={:.3f}".format(a["echo"]))
        if a["empty"]:
            flags.append("空答案")
        print(
            "[{}] {} | {} | 复述相似度 {:.3f} | {}".format(
                "PASS" if a["ok"] else "FAIL",
                row.get("type", "?"),
                row["task"][:32],
                a["echo"],
                "无残留" if not flags else "、".join(flags),
            )
        )
        print("     答案: {}".format(row["answer"][:88].replace("\n", " ")))

    n = len(picked)
    print("\n汇总：{}/{} 条干净，{} 条异常".format(n - bad, n, bad))
    print(
        "来源标识 {}/{} | 引导语 {}/{} | 标记 {}/{} | 残留复述 {}/{} | 空答案 {}/{}".format(
            counts["leak"],
            n,
            counts["lead"],
            n,
            counts["mark"],
            n,
            counts["echo"],
            n,
            counts["empty"],
            n,
        )
    )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
