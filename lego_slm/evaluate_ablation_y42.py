"""一次性消融评测：X42 照句补词回退，量化 v4 集内过拟合。

纪律声明：
  - 本脚本只读取冻结集做评测，不训练、不调参、不写回定稿模型。
  - 被评测的三个版本在临时目录加载独立副本，主工作区 difficulty.py /
    difficulty_model.json 全程不动。
  - 结果仅用于解释「照着具体句子补词是否泛化」，不构成据 v5 改模型的依据。

三个对照版本：
  current            当前定稿（v4 两轮修复后；X42 照句补词在词典中）
  x42_terms_removed  仅回退 X42 照句补词（plan 域「定主题|排流程」、动作表「列个」），
                     沿用当前模型权重——隔离出「词典本身」的贡献
  v4_baseline        0718d56 的词典 + 模型（两轮修复前），完整回退到 v4 建集基线
"""

import hashlib
import importlib.util
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

SETS = {
    "v2": (
        "frozen_test_v2.json",
        "8e3b595f5b66e561f48d452479d2b0e6a6dc16a80c053fdb94995c9e5476a7ec",
    ),
    "v4": (
        "frozen_test_v4.json",
        "c602b18c79aad34431667fbfd7e40f6093573bb76617eb4e22e8cfded6ddda8c",
    ),
    "v5": (
        "frozen_test_v5.json",
        "efef7916bda9e35a6b77d413165c7ec2b523b3f7b48e22d2f7bb5f4770569f02",
    ),
}
WATCH = {"v4": ("X42",), "v5": ("Y42",)}


def _git_show(rel: str, rev: str = "0718d56") -> str:
    return subprocess.check_output(
        ["git", "-C", str(REPO), "show", "{}:{}".format(rev, rel)],
        text=True,
        encoding="utf-8",
    )


def _load_version(tmp: Path, name: str, source: str, model_text: str):
    d = tmp / name
    d.mkdir()
    (d / "difficulty.py").write_text(source, encoding="utf-8")
    (d / "difficulty_model.json").write_text(model_text, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "difficulty_" + name, d / "difficulty.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    model = mod.DifficultyModel.load(d / "difficulty_model.json")
    # 内容哈希：忽略 Windows CRLF 与 git LF 的差异，只看权重/阈值是否真的不同
    content_md5 = hashlib.md5(
        json.dumps(json.loads(model_text), sort_keys=True, ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()[:12]
    return model, mod, content_md5


def _evaluate(model, mod, version: str) -> dict:
    fname, expected_sha = SETS[version]
    path = ROOT / fname
    # 按建集时的 CRLF 落盘口径校验，跨平台一致（详见 ci_check.py 的 _frozen_sha）
    fb = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    sha = hashlib.sha256(fb).hexdigest()
    if sha != expected_sha:
        raise SystemExit("[冻结校验失败] {} SHA 不符".format(fname))
    tasks = json.loads(path.read_text(encoding="utf-8"))["tasks"]
    hit = daily_false = complex_miss = 0
    daily_total = complex_total = 0
    watched = {}
    for t in tasks:
        want = 1 if t["label"] == 1 else 3
        got = model.predict_n(t["task"])
        info = model.intervene(t["task"])
        if got == want:
            hit += 1
        if t["label"] == 1:
            daily_total += 1
            daily_false += got > 1
        else:
            complex_total += 1
            complex_miss += got == 1
        if t["id"] in WATCH.get(version, ()):
            watched[t["id"]] = {
                "task": t["task"],
                "score": round(info["score"], 3),
                "raw": info["raw_n"],
                "final": info["final_n"],
                "matched_domains": [
                    name
                    for name, pat in mod.DOMAIN_PATTERNS.items()
                    if re.search(pat, t["task"], re.I)
                ],
                "actions": [v for v in mod.ACTION_VERBS if v in t["task"]],
            }
    return {
        "accuracy": "{}/{}={:.1%}".format(hit, len(tasks), hit / len(tasks)),
        "hit": hit,
        "total": len(tasks),
        "daily_false": "{}/{}".format(daily_false, daily_total),
        "complex_miss": "{}/{}".format(complex_miss, complex_total),
        "threshold": round(model.threshold, 3),
        "watched": watched,
    }


def main() -> None:
    src_current = (ROOT / "difficulty.py").read_text(encoding="utf-8")
    model_current = (ROOT / "difficulty_model.json").read_text(encoding="utf-8")

    # 仅回退 X42 照句补词：plan 域两词 + 动作表「列个」（特征表、护栏表各一处）
    src_removed = src_current.replace("|筹划|物料|定主题|排流程", "|筹划|物料")
    src_removed = src_removed.replace(
        '"逐项", "说说", "提点", "列个",', '"逐项", "说说", "提点",'
    )
    assert src_removed != src_current, "回退替换未生效，请检查 difficulty.py 词形"
    assert "定主题|排流程" not in src_removed and '"列个"' not in src_removed

    src_baseline = _git_show("lego_slm/difficulty.py")
    model_baseline = _git_show("lego_slm/difficulty_model.json")

    out = {
        "purpose": "X42 照句补词消融：回退到 v4 补词前，量化 v4 集内虚高与 v5 泛化",
        "discipline": "只读冻结集评测，不训练/不调参/不写回定稿模型；v5 结果不得用于改模型",
        "versions": {},
    }
    with tempfile.TemporaryDirectory(prefix="y42_ablation_") as td:
        tmp = Path(td)
        versions = {
            "current": _load_version(tmp, "current", src_current, model_current),
            "x42_terms_removed": _load_version(
                tmp, "x42_terms_removed", src_removed, model_current
            ),
            "v4_baseline": _load_version(
                tmp, "v4_baseline", src_baseline, model_baseline
            ),
        }
        for name, (model, mod, md5) in versions.items():
            out["versions"][name] = {"model_md5": md5, "sets": {}}
            print("\n=== {} (model md5 {}) ===".format(name, md5))
            for ver in ("v2", "v4", "v5"):
                r = _evaluate(model, mod, ver)
                out["versions"][name]["sets"][ver] = r
                print(
                    "  {} {} | 误触发 {} | 漏触发 {}".format(
                        ver, r["accuracy"], r["daily_false"], r["complex_miss"]
                    )
                )
                for wid, info in r["watched"].items():
                    print(
                        "    [{}] score={} raw={} final={} 域={} 动作={} | {}".format(
                            wid,
                            info["score"],
                            info["raw"],
                            info["final"],
                            "+".join(info["matched_domains"]) or "无",
                            "+".join(info["actions"]) or "无",
                            info["task"],
                        )
                    )

    dest = ROOT / "ablation_y42_result.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n结果已落盘:", dest)


if __name__ == "__main__":
    main()
