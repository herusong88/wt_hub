"""CI 统一检查入口：任一硬检查失败即退出码 1，阻断提交/合并。

平台无关——GitHub Actions / GitLab CI / pre-commit 都只调用这一个脚本。

硬检查（失败即阻断）：
  1. test_regression  回归测试 + 阈值余量断言
  2. audit_fusion_output  融合输出五项扫描（来源/引导语/标记/复述/空答案）
  3. drift_report 中的阈值余量（从报告文本提取；该脚本本身只打印不返回非零）
  4. 标注文档阈值同步检查（gen_annotation_doc --check，防止整篇重生成导致回退）
  5. 冻结集完整性：v1 / v2 / v3 / v4 / v5 / v6 / v7 / v8 / v9 / v10 / v11 / v12 的 SHA256 均未被改动，且训练/回归/漂移脚本未读取任一冻结集

信息性步骤（不阻断）：drift_report 全文输出；冻结集评测结果（v1 诊断集 100%、v2 验证集 90%、v3 诊断集 96%、v4 100% 经两轮调整、v5 纯验证集为两轮修复的独立泛化结论，均为已知证据）。

用法（项目根目录）：
  python lego_slm/ci_check.py
  python -m lego_slm.ci_check
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

MARGIN_FLOOR = 0.10  # 与 train_router.py / test_regression.py 保持一致

CHECKS = [
    ("回归测试 + 阈值余量", [PY, "-m", "lego_slm.test_regression"], True),
    ("融合输出审计", [PY, "-m", "lego_slm.audit_fusion_output"], True),
    ("漂移诊断（信息）", [PY, "-m", "lego_slm.drift_report"], False),
    ("标注文档阈值同步", [PY, "-m", "lego_slm.gen_annotation_doc", "--check"], True),
]

MARGIN_RE = re.compile(r"(日常侧余量|复杂侧余量)\s*:\s*(-?\d+\.\d+)")

FROZEN_SETS = {
    "frozen_test.json": "b5df6cddf2b7e56469bc49cf9948ecb9fe9c4ba54824d9243e6f665c9c473d1c",
    "frozen_test_v2.json": "8e3b595f5b66e561f48d452479d2b0e6a6dc16a80c053fdb94995c9e5476a7ec",
    "frozen_test_v3.json": "bb4ee0e6b27cb0fd63a8dbd6565896c28ac9d2277bed5f35663418f355152299",
    "frozen_test_v4.json": "c602b18c79aad34431667fbfd7e40f6093573bb76617eb4e22e8cfded6ddda8c",
    "frozen_test_v5.json": "efef7916bda9e35a6b77d413165c7ec2b523b3f7b48e22d2f7bb5f4770569f02",
    "frozen_test_v6.json": "b21339df462b3958e27346585e7ec74d75e78e5d0159f542af6a77cd9d890871",
    "frozen_test_v7.json": "14a3a4f5b24e6d0a1348915b482f333572da6667f769a328f70bef8004aeb19a",
    "frozen_test_v8.json": "2c2b5e6ef20109738fc444a62af5ffb925e1ae23c78bb044d3d158a7282119d4",
    "frozen_test_v9.json": "71dcd11f826a20aa5766437f3a6c762e151b9f1404ec2a9563be708e09e7af36",
    "frozen_test_v10.json": "39e2fcecfc0b1711cb386eede57727b13d82a646b9ec63e7593b4c2837274d08",
    "frozen_test_v11.json": "25c414115a1da620d453c67353f22c308ad994f905f7ad8800bb4678c1a04fa6",
    "frozen_test_v12.json": "c25f72dc169802981a87e9712e02f118673725a653f7f0f082d2ab1b65383492",
}
# 这些脚本在训练/调参/回归/漂移阶段运行，绝不允许读取任一冻结集
FROZEN_FORBIDDEN_READERS = (
    "train_router.py",
    "test_regression.py",
    "drift_report.py",
    "gen_annotation_doc.py",
)


def _frozen_sha(path: Path) -> str:
    """按建集时的 CRLF 落盘口径计算 SHA256，跨平台一致。

    冻结集由 Windows 建集脚本写入，基准哈希取自 CRLF 字节；而 git blob
    与 Linux 工作区均为 LF。校验前先统一换行符为 CRLF，使本地与 CI 得到
    同一哈希，避免因行尾差异误判为冻结集被篡改。
    """
    import hashlib

    data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return hashlib.sha256(data).hexdigest()


def check_frozen() -> list:
    """冻结集只能被 evaluate_frozen.py / compare_eval.py 读取。"""
    import hashlib

    problems = []
    for fname, expected in FROZEN_SETS.items():
        frozen = ROOT / "lego_slm" / fname
        if not frozen.exists():
            problems.append("缺少 {}".format(fname))
            continue
        sha = _frozen_sha(frozen)
        if sha != expected:
            problems.append("{} SHA256 不符：{}".format(fname, sha))
    for name in FROZEN_FORBIDDEN_READERS:
        path = ROOT / "lego_slm" / name
        if path.exists():
            txt = path.read_text(encoding="utf-8")
            for fname in FROZEN_SETS:
                if fname.replace(".json", "") in txt:
                    problems.append("{} 不应读取 {}".format(name, fname))
    return problems


def run(cmd: list) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def check_margins(output: str) -> list:
    """从 drift_report 文本里提取双侧余量，低于下限则记为失败。"""
    found = {name: float(val) for name, val in MARGIN_RE.findall(output)}
    problems = []
    for key in ("日常侧余量", "复杂侧余量"):
        if key not in found:
            problems.append("未能在漂移报告中找到 {}，无法校验".format(key))
        elif found[key] < MARGIN_FLOOR:
            problems.append("{} {:.3f} < {:.2f}".format(key, found[key], MARGIN_FLOOR))
    return problems


def main() -> int:
    print("=" * 68)
    print("lego_slm CI 检查")
    print("工作目录:", ROOT)
    print("=" * 68)

    failures = []
    drift_output = ""
    for name, cmd, blocking in CHECKS:
        print("\n>>> {} {}".format(name, "(阻断)" if blocking else "(仅信息)"))
        proc = run(cmd)
        out = proc.stdout + proc.stderr
        if out.strip():
            print(out.rstrip())
        if name.startswith("漂移诊断"):
            drift_output = out
        if proc.returncode != 0:
            msg = "{} 退出码 {}".format(name, proc.returncode)
            if blocking:
                failures.append(msg)
            else:
                print("[warn] {}，但不阻断".format(msg))

    # 漂移报告本身永远返回 0，这里补一道余量硬断言
    print("\n>>> 漂移报告余量断言 (阻断)")
    margin_problems = check_margins(drift_output)
    if margin_problems:
        for p in margin_problems:
            print("  FAIL:", p)
        failures.append("漂移报告余量不达标")
    else:
        print("  双侧余量均 >= {:.2f}，PASS".format(MARGIN_FLOOR))

    print("\n>>> 冻结集完整性 (阻断)")
    frozen_problems = check_frozen()
    if frozen_problems:
        for p in frozen_problems:
            print("  FAIL:", p)
        failures.append("冻结集完整性检查失败")
    else:
        print(
            "  v1/v2/v3/v4/v5/v6/v7/v8/v9/v10/v11/v12 SHA256 一致，训练/回归脚本未读取任一冻结集，PASS"
        )

    print("\n" + "=" * 68)
    if failures:
        print("CI 检查失败，阻断提交：")
        for f in failures:
            print("  -", f)
        return 1
    print("CI 检查全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
