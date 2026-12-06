"""从 labels.json 与特征提取器生成标注复核记录（Markdown）。"""

import json
import re
from pathlib import Path

from .difficulty import DOMAIN_PATTERNS, STEP_MARKERS, ACTION_VERBS, extract_features, FEATURE_NAMES, guard_reason

ROOT = Path(__file__).resolve().parent
LABELS = ROOT / "labels.json"
OUT = ROOT / "ANNOTATION_RECORD.md"

# 逐条判定理由：键为任务 id
REASONS = {
    1: "单一提醒意图，只需通用块的日程能力",
    2: "单一提醒意图",
    3: "单一提醒意图",
    4: "单一提醒意图",
    5: "单一记录意图（帮我记一下）",
    6: "单一改写意图；'方案'弱命中 plan 域但无规划动作，模型分数 0.16 远低于阈值 0.33，不触发组合",
    7: "单一改写意图",
    8: "单一润色意图",
    9: "单一改写意图（语态转换）",
    10: "单一缩写/改写意图",
    11: "单一翻译意图",
    12: "单一翻译意图",
    13: "单一文案创作意图",
    14: "单一文案创作意图",
    15: "单一文案创作意图",
    16: "单一文案创作意图",
    17: "单一应用文写作意图",
    19: "单一概括意图",
    21: "长日常样本：38 字但只涉及单一提醒意图，刻意收录以打破'长=复杂'",
    22: "长日常样本：'清单'弱命中 plan 域但只是物品罗列，无编排动作；单一记录意图，模型分数 0.13 远低于阈值 0.33，不触发组合",
    23: "单一问答意图",
    24: "单一问答/创意意图",
    25: "单一描述写作意图",
    26: "单一改写意图",
    27: "单一改写意图",
    28: "单一提醒意图",
    29: "单一翻译意图",
    30: "单一文案创作意图",
    31: "检索+总结+校验+代码+表格，5 个动作、4 个域命中",
    32: "检索域 + 校验域，跨域组合",
    33: "检索域 + 总结（general），跨域",
    34: "检索域 + 代码域，跨域",
    35: "检索域 + 校验域，跨域",
    36: "代码域 + 校验域，跨域",
    37: "代码域 + 校验域（边界条件），模型分数 0.97",
    38: "校验（审核/漏洞）+ 代码（实现）+ 规划（思路），3 域",
    39: "校验域（审核/边界）+ 规划域（方案/改进），模型分数 0.83",
    40: "校验域（审核/漏洞/边界）+ 规划域，模型分数 0.91",
    41: "校验 + 规划 + 代码（实现），长复杂任务",
    42: "规划 + 代码 + 校验 3 域，且含先/再/最后 3 个步骤词",
    43: "规划域 + 3 个步骤词，纯编排任务",
    44: "3 个步骤词（先/再/最后）+ 拆解/分配动作",
    45: "短复杂样本：仅 11 字，但 3 个步骤词 + 校验动作，模型分数 0.98 高于阈值 0.33，触发组合激活 3 块",
    46: "短复杂样本：调研（检索）+ 验证（校验）+ 实现（代码）",
    47: "检索 + 校验 + 代码 3 域",
    48: "短复杂样本：总结 + 校验 + 实现 3 动作",
    49: "短复杂样本：4 域命中（检索/总结/校验/代码）",
    50: "4 个步骤词 + 检索 + 校验，多步骤编排",
    51: "代码域 + 校验域（漏洞/边界），模型分数 0.95",
    52: "校验域（验证）+ 代码域（汇总成表）",
    53: "校验域（检查异常）+ 规划域（改进方案）",
    54: "检索域（查询资料）+ 校验域（核对）",
    55: "检索域（搜索）+ 校验域（验证真实性）",
    56: "3 个步骤词 + 校验动作，多步骤编排",
    57: "代码域 + 校验域（验证）+ 规划域（改进方案）",
    58: "规划域 + 校验域；无显式步骤词，靠 4 个编排动作识别",
    59: "规划域（制定/拆解/分配）+ 校验域（检查）",
    60: "检索 + 总结 + 校验 + 规划 4 域",
    61: "补录：纯规划多步骤，修复 val 中同类任务漏判",
    62: "补录：纯规划多步骤，强化 steps 特征权重",
    63: "补录：规划 + 校验，强化 plan 域权重",
    64: "补录：规划 + 校验，同类样本去重验证",
    65: "补录：纯规划多步骤（订票/订酒店/景点），生活化场景补充",
    66: "补录：纯规划多步骤（目标/步骤/时间表）",
    67: "补录：无步骤词的编排任务——整理/分配/设定/跟踪 4 动作，直接催生 actions 特征",
    68: "补录：纯规划多步骤（流程/职责/手册）",
}


def domain_hits(task: str) -> str:
    text = task.strip()
    hits = [name for name, pat in DOMAIN_PATTERNS.items() if re.search(pat, text, re.I)]
    if not hits:
        return "—"
    return "+".join(hits)


def action_hits(task: str) -> str:
    found = [v for v in ACTION_VERBS if v in task]
    return "+".join(found) if found else "—"


def step_hits(task: str) -> str:
    found = [m for m in STEP_MARKERS if m in task]
    return "+".join(dict.fromkeys(found)) if found else "—"


def main() -> None:
    data = json.loads(LABELS.read_text(encoding="utf-8"))
    tasks = data["tasks"]

    lines: list[str] = []
    lines.append("# 难度路由标注记录（复核用）\n")
    lines.append("> 生成脚本：`python -m lego_slm.gen_annotation_doc`  \n")
    lines.append("> 数据源：`lego_slm/labels.json`（66 条）  \n")
    lines.append("> 特征来源：`lego_slm/difficulty.py`  \n")
    lines.append("> 注：判定理由中出现的「阈值 0.33」为标注当时的历史阈值（早期版本），当前生效阈值见第六节。\n")

    lines.append("\n## 一、标注规范\n")
    lines.append("- **标签 1（单块）**：任务只涉及一个技能域，单体小模型可独立完成。\n")
    lines.append("- **标签 3（组合）**：任务涉及多个技能域，或包含 2 个以上步骤/编排动作，需要搭积木协同。\n")
    lines.append("- **核心原则**：只看任务要求的技能组合，**不看文本长度**。长日常与短复杂均刻意收录。\n")
    lines.append("- **技能域词典**：\n")
    for name, pat in DOMAIN_PATTERNS.items():
        lines.append("  - `{}`: {}\n".format(name, pat))
    lines.append("- **步骤词**：{}。\n".format("、".join(STEP_MARKERS)))
    lines.append("- **编排动作**：{}。\n".format("、".join(ACTION_VERBS)))
    lines.append("- **域判定**：按技能域词典直接匹配，不做语境消歧。原消歧规则（总结/概括 + 方案）已随 id 18 一并删除。\n")
    lines.append("- **处理原则（生效规则）**：单词命中不构成组合。推理时由 `difficulty.guard_reason` 一票否决——若任务只有**唯一专门域**、且该域仅由**一个非动作词**命中、又**无 2+ 步骤词或 2+ 编排动作**支撑，则强制降为单块。此规则只做减法（组合→单块），不参与训练，重训后依然生效，用于防止「总结…方案」这类假组合误触发组合。\n")

    lines.append("\n## 二、数据划分与用途\n")
    lines.append("| 子集 | 条数 | 用途 |\n|---|---|---|\n")
    lines.append("| train | 38 | 训练逻辑回归权重 |\n")
    lines.append("| val | 12 | 校准决策阈值（日常误触发惩罚 x2）|\n")
    lines.append("| test | 16 | 独立测试，不参与训练/校准 |\n")
    lines.append("| external | 6 | `benchmark_results.json` 真实 Ollama 基准，纯外部验证 |\n")
    lines.append("\n划分方式：按标签分层，固定随机种子 `seed=7`，60/20/20 切分。\n")

    for label, title, desc in (
        (1, "三、标签 1：单块任务（28 条）", "以下任务均为单一技能域，单体小模型可独立完成。"),
        (3, "四、标签 3：组合任务（38 条）", "以下任务涉及跨域或编排动作，需多块协同。"),
    ):
        lines.append("\n## {}\n".format(title))
        lines.append("{}\n\n".format(desc))
        lines.append("| id | 任务文本 | 类别 | 判定理由 | 命中域 | 步骤词 | 编排动作 | 护栏 |\n")
        lines.append("|---|---|---|---|---|---|---|---|\n")
        for t in tasks:
            if t["label"] != label:
                continue
            tid = t["id"]
            task = t["task"].replace("|", "\\|")
            reason = REASONS.get(tid, "—").replace("|", "\\|")
            guard = guard_reason(t["task"]) or "—"
            lines.append("| {} | {} | {} | {} | {} | {} | {} | {} |\n".format(
                tid, task, t["category"], reason,
                domain_hits(t["task"]), step_hits(t["task"]), action_hits(t["task"]), guard,
            ))

    lines.append("\n## 五、边界案例与修订记录\n")
    lines.append("标注过程中发现并修订的问题，按时间顺序：\n\n")
    lines.append("1. **纯规划任务漏判**（初版 60 条，val/test 各漏 1 条）\n")
    lines.append("   - 案例：`设计流程：先拆解需求，再分配任务，最后给出步骤清单。`\n")
    lines.append("   - 原因：训练集纯规划样本不足，`plan` 权重仅 +0.026。\n")
    lines.append("   - 修订：补录 id 61–68 共 8 条纯规划/编排样本，总集一度扩至 68 条；后应用户要求删除 id 18、20，最终 66 条。\n")
    lines.append("2. **无步骤词的编排任务漏判**（val 集 1 条）\n")
    lines.append("   - 案例：`整理任务清单，分配负责人，设定截止时间并跟踪状态。`（id 67）\n")
    lines.append("   - 原因：原 9 维特征只统计固定步骤词，该句用'并'连接多个动作，无'先/再/最后'。\n")
    lines.append("   - 修订：新增第 10 维特征 `actions`（编排型动作动词数），权重 +0.94。\n")
    lines.append("3. **单意图总结误判为组合**（历史案例，样本 id 18 已按用户要求删除）\n")
    lines.append("   - 案例：`帮我总结一句话：这个方案下周再讨论。`（原 id 18）\n")
    lines.append("   - 原因：'总结'命中 general、'方案'命中 plan，产生跨域假象。\n")
    lines.append("   - 修订：先试移除'方案'关键词，但导致测试集 `审核方案，补充边界条件` 漏判；最终改用语境消歧规则，两者兼顾。该规则已随 id 18 删除一并移除。\n")
    lines.append("4. **校准间隔过大**：`calibrate_threshold` 的 margin 由 0.35 调至 0.15，避免日常(0.04)与复杂(0.45)分数无法分开。\n")
    lines.append("5. **复核中发现的表述修正**：此前称任务 6 被语境消歧规则覆盖，实测并未命中——该规则只匹配'总结/概括/写一句话/润色/改写 … 方案/计划'的固定搭配，而任务 6 是'改得更正式 … 方案'。全量扫描确认标为单块却命中复杂域的共 3 条：id 6、18、22（均因'方案'或'清单'弱命中 plan）；id 18 与消歧规则已一并删除，现存 id 6、22。**处理原则**：单词命中不构成组合，必须同时有跨域、2+ 步骤词或 2+ 编排动作，才标为 3。\n")
    lines.append("6. **应用户要求删除样本**（id 18、20）：id 18 为单意图总结边界案例，id 20 为含'并'的提醒案例。数据集由 68 条减至 66 条，模型重新训练，阈值由 0.325 调整为 0.215，四组评测仍全部 100%。\n")
    lines.append("7. **处理原则代码化**（防重训误触发）：id 18 删除后，「总结…方案」类句子因 plan 单词命中仍会被模型判为组合（实测 score 0.757）。应用户要求，将文档中的处理原则落地为 `difficulty.guard_reason` 生效规则——推理时若唯一专门域仅由单个非动作词命中且无编排支撑，一票否决降为单块。该规则只做减法、不参与训练，重训后依然生效；66 条标注 + 6 条外部基准全量验证零误伤，四组评测仍全部 100%，权重与阈值不变。\n")
    lines.append("8. **补校验动词词典**：复核发现 id 54「查询资料、核对数据并输出总结」标注类别为「检索+校验」，但『核对』不在 verify 词典，实际只命中 retrieve 域，靠「查询/资料」双词豁免才没被护栏误拦——改成「查资料」单词命中即误判单块。应用户要求将 `核对|比对|校对` 加入 verify 词典，id 54 恢复为 verify+retrieve 双域，与标注类别一致；全库扫描确认新词只影响 id 54，重训后四组评测仍全 100%，新增 `test_regression.py` 固化 15 条边界案例（含「查资料」改写句），全部通过。\n")

    lines.append("\n## 六、质量检查（最终结果）\n")
    lines.append("| 数据集 | 准确率 | 日常误触发 | 复杂漏触发 |\n|---|---|---|---|\n")
    lines.append("| train | 38/38 = 100% | 0/16 | 0/22 |\n")
    lines.append("| val | 12/12 = 100% | 0/5 | 0/7 |\n")
    lines.append("| **test（独立）** | **16/16 = 100%** | **0/7** | **0/9** |\n")
    lines.append("| **external（真实基准）** | **6/6 = 100%** | **0/3** | **0/3** |\n")
    lines.append("| 长度基线（test 对照） | 9/16 = 56.2% | 1/7 | — |\n")
    lines.append("\n最终阈值 0.210。权重最高三项：`steps +1.23`、`actions +0.91`、`verify +0.73`；`log_len` 仅 +0.30，印证长度非可靠信号。\n")
    lines.append("\n附：`python -m lego_slm.test_regression` 为回归测试，固化 15 条边界案例（假组合拦截 / 真组合不误伤 / 日常不误触发）+ 66 条数据集一致性，改词典或重训后应复跑。\n")
    lines.append("附：`python -m lego_slm.drift_report` 为漂移诊断，单独列出被护栏拦下的样本及其裸模型分数/判定。护栏让最终判定 100% 正确，但会掩盖模型本身的漂移——本报告让这份依赖可见、可跟踪。当前结果：数据集内裸模型全对，漂移仅存在于已删 id18 的同义探针（2 条，分数 0.688/0.236 超阈值）。\n")

    lines.append("\n## 七、复核建议与已知局限\n")
    lines.append("- **复核方式**：随机抽 10 条，遮住标签按第二节规范独立判定，与本记录比对。\n")
    lines.append("- **重点抽查**：id 21、22、45、48、49、58、67、68（边界与修订相关；原 id 18、20 已删除）。\n")
    lines.append("- **局限 1**：66 条样本偏小，100% 准确率只说明在该集内可分，不代表泛化到真实用户分布。\n")
    lines.append("- **局限 2**：全部为单人标注，未做标注者一致性检验（如 Cohen's Kappa）。\n")
    lines.append("- **局限 3**：标签只有 1/3 两档，未区分 2 块与 4 块；当前复杂任务统一激活 3 块。\n")
    lines.append("- **局限 4**：词典是人工编写的，遇到新领域任务需同步维护。\n")

    OUT.write_text("".join(lines), encoding="utf-8")
    print("已生成:", OUT)
    print("标注条目:", len(tasks), "| 单块:", sum(1 for t in tasks if t["label"] == 1), "| 组合:", sum(1 for t in tasks if t["label"] == 3))


if __name__ == "__main__":
    main()
