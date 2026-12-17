"""就地同步 ANNOTATION_RECORD.md 中的「当前生效阈值」数字。

不再从 labels.json 整篇重新生成——整篇生成会回退第六节手工维护的段落
（最终阈值说明、回归测试说明、漂移诊断说明）。本脚本只读文档、替换阈值数字、
写回，其余文字一律不动。

用法：
  python -m lego_slm.gen_annotation_doc                    # 从 difficulty_model.json 读阈值并同步
  python -m lego_slm.gen_annotation_doc --threshold 0.500  # 手动指定目标阈值
  python -m lego_slm.gen_annotation_doc --check            # 只检查是否一致，不写文件（CI 可用）
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "ANNOTATION_RECORD.md"
MODEL = ROOT / "difficulty_model.json"

# 只匹配「当前生效阈值」的上下文，历史数值不在其中：
#   0.33（早期版本）、0.325/0.215（删除样本时）、0.210–0.725（零损失区间）、0.10（余量下限）
THRESHOLD_PATTERNS = (
    r"(当前生效阈值\s*)\d+\.\d+",
    r"(远低于阈值\s*)\d+\.\d+",
    r"(高于阈值\s*)\d+\.\d+",
    r"(最终阈值\s*)\d+\.\d+",
    r"(上调至\s*)\d+\.\d+",
)

# 防御性护栏：这些历史数字出现次数不得因替换而改变
HISTORICAL_NUMBERS = ("0.33", "0.210", "0.725", "0.325", "0.215", "0.10")


def load_threshold() -> float:
    d = json.loads(MODEL.read_text(encoding="utf-8"))
    return float(d["threshold"])


def sync_threshold(text: str, threshold: float) -> tuple[str, int]:
    """返回（替换后的文本, 替换处数）；只改数字，不动其他字符。"""
    new = "{:.3f}".format(threshold)
    result = text
    hits = 0
    for pattern in THRESHOLD_PATTERNS:
        result, n = re.subn(pattern, lambda m, v=new: m.group(1) + v, result)
        hits += n

    if hits == 0:
        raise RuntimeError(
            "未匹配到任何「当前生效阈值」上下文，文档格式可能已变，拒绝写入"
        )

    # 历史数字计数必须保持不变，防止误伤
    for hist in HISTORICAL_NUMBERS:
        if hist == new:
            continue
        if text.count(hist) != result.count(hist):
            raise RuntimeError(
                "历史数值 {} 出现次数由 {} 变为 {}，疑似误伤，拒绝写入".format(
                    hist, text.count(hist), result.count(hist)
                )
            )
    return result, hits


def main() -> None:
    parser = argparse.ArgumentParser(description="就地同步标注文档的生效阈值")
    parser.add_argument(
        "--threshold",
        type=float,
        default=None,
        help="目标阈值；默认从 difficulty_model.json 读取",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查是否已同步，不写文件；不一致时退出码 1",
    )
    args = parser.parse_args()

    threshold = args.threshold if args.threshold is not None else load_threshold()
    with OUT.open("r", encoding="utf-8", newline="") as f:
        original = f.read()
    updated, hits = sync_threshold(original, threshold)

    if updated == original:
        print("阈值已一致: {:.3f}（{} 处上下文），无需写入".format(threshold, hits))
        return

    if args.check:
        print(
            "阈值未同步: 文档为旧值，目标 {:.3f}（{} 处上下文）".format(threshold, hits)
        )
        sys.exit(1)

    # 字节级写回，保持原有换行风格
    OUT.write_bytes(updated.encode("utf-8"))
    print(
        "已同步阈值 -> {:.3f}（{} 处上下文），就地替换，未重新生成".format(
            threshold, hits
        )
    )


if __name__ == "__main__":
    main()
