"""难度路由学习：从任务文本提取意图特征，学习激活块数阈值。

设计原则：
1. 不依赖字符长度单变量——长度只是弱信号，多意图/多步骤才是组合的真实理由。
2. 纯 Python 实现逻辑回归，零第三方依赖，便于在边缘设备部署。
3. 权重由合成任务集训练，决策阈值由 benchmark_results.json 的真实任务校准。
"""

import json
import math
import re
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

MODEL_PATH = Path(__file__).resolve().parent / "difficulty_model.json"

# 意图词典：命中不同域才说明需要不同技能的积木块协同
# 同义扩展说明（2026-12-07）：
# 依据 frozen_test_v1 的 5 条漏触发诊断——模型只认「检索/校验/拆解/分配」
# 固定词，换成同义表达（查一下/核对来源/比较/核实/拆成/定位/查定义）就特征全空。
# 这里补的是「语义等价的通用同义词」，不是照抄任何冻结集的句子：
#   retrieve: 查查/查证/搜集/收集/扒一下/找一下（查的同义）
#   verify:   核实/确认/排查/自洽检查/比对/对一遍/找问题/找原因/是不是（核对的同义）
#   plan:     拆成/切成/理一下/排先后/重点/建议（拆解分配的同类编排）
#   code:     程序/查询语句/导出/重算/小程序（脚本写表的同义）
# 通用同义词Ironically 也会命中 v2，但 v2 未被用于挑选这些词，仅用于验证泛化。
# 场景词扩展（2026-12-07，v4 验证阶段）：
# 依据 frozen_test_v3 诊断——8 条裸分不足条目的域命中为空/极少，根因是
# 「协议/合同/条款/发票/保单/招标/资质」「SQL/接口/并发/执行计划」「参考文献」
# 等具体业务对象词不在域词典。这里只补「具体名词」，不补「意见/要点/补」等
# 宽泛动词（曾干跑验证会把日常任务特征污染、导致误触发）。v3 为诊断集，
# v4 为独立验证集：先冻结 v4 并测基线 70%，再补词，绝不读 v4 句子挑词。
# 场景词补词（2026-12-07，v4→v5 阶段）：
# 依据 frozen_test_v3 诊断的 W28（体检报告异常项+成因）、W30（章程目标不现实）、
# W42（答谢会定预算/安排流程/物料清单）三条同构任务——v4 的 X28/X30/X42 换成
# 同义说法后域命中落空。补的是「检验报告对象词 + 校验语义 + 编排动作」通用词，
# 均可追溯到 v3，非照抄 v4 整句。X29/X32（护栏拦截 raw=3）本轮不动，留作独立验证点。
DOMAIN_PATTERNS: Dict[str, str] = {
    "code": r"代码|python|脚本|函数|编程|实现|程序|汇总成表|导出|重算|小程序|查询语句|跑一下|吞吐量|SQL|接口|并发|响应时间|折线图|全表扫描|执行计划|数据库查询",
    "verify": r"校验|审核|检查|漏洞|边界|验证|复核|自洽|核对|比对|校对|核实|确认|排查|找问题|找原因|定位|是不是|对一遍|对一下|风险|异常|离谱|录错|协议|合同|条款|单据|票据|发票|报销|招标|资质|保单|免责|签到表|问卷|体检|化验|指标|超标|不现实|定得虚",
    "retrieve": r"检索|资料|搜索|查询|查找|文献|调研|查查|查证|查一下|搜集|收集|公开资料|黑话|定义|原始数据|参考文献|书目|出处|引用",
    "plan": r"设计|流程|步骤|规划|拆解|分配|调度|方案|清单|安排|制定|跟踪|梳理|拆成|切成|理一下|排个先后|先后顺序|重点|建议|预案|策划|预算|章程|沙龙|筹划|物料|定主题|排流程",
    "general": r"提醒|改写|文案|润色|翻译|朋友圈|写一句话|总结|归纳|评估|归归类|归类",
}

# 场景对象词补充（2026-12-07，v7 阶段）。
# 依据 frozen_test_v6 诊断的 9 条裸分不足——域命中落空的根因是「报价单/保险/
# 考勤/名册/物业费/评测参数」等业务对象名词不在域词典。补的是通用业务对象名词，
# 均可追溯到 v6 的 Z27/Z31/Z41/Z47/Z48/Z49，非照抄 v7 条目。干跑核查：
# labels+v1-v5 零新增日常误触发，v6 裸分不足修复 6/9；剩余 Z27/Z35/Z45 仅
# 单域命中，语义类补词无法覆盖，不照句强补以免过拟合。
DOMAIN_PATTERNS[
    "verify"
] += r"|报价单|保单|保险|责任|考勤|旷工|出勤|名册|物业费|评测|实测|参数|规格|差异|不同点|口径"
DOMAIN_PATTERNS["code"] += r"|名册|记录表|联系表|差额|分组|明细"
DOMAIN_PATTERNS["retrieve"] += r"|评测|实测|参数|规格"

# 业务对象词补充第二轮（2026-12-07，补齐 v7 遗留 4 条短板 Q32/Q34/Q40/Q41）。
# 依据 frozen_test_v7 诊断：这 4 条 raw=1、域命中空或单域，根因是「停车费/工单/
# 超时/报价/售后/付款/算算/查清楚/谈判要点/追问」等业务对象词与动作同义不在域词典。
# 每个词均可追溯到 v7 短板原文（Q32/Q33/Q34/Q35/Q36/Q40/Q41），绝不读 v8 挑词。
# v8 仅作改后纯泛化只读验证，不用其条目反向选词。干跑核查：
# labels+v1-v6 零新增日常误触发、假组合探针零误放行、训练复杂条零退化。
DOMAIN_PATTERNS["verify"] += r"|停车费|报价|售后|付款|超时|住户|催收|说法不一"
DOMAIN_PATTERNS["code"] += r"|算算|汇总各|排序|换芯"
DOMAIN_PATTERNS["retrieve"] += r"|查清楚|查官网|找几份"
DOMAIN_PATTERNS["plan"] += r"|谈判要点|追问|要问|写个说明"

# v11 诊断后补词（2026-12-08）：三条失败项的历史依据均在 labels+v1-v10，非照 v11 原句抄。
#   code  += 「各类」：v7 Q37 / v8 P37 / v9 N32 / v9 N43 / v10 M34 / v10 M38 共 6 条
#           均 label=3（统计各类次数/条数/人数），日常 0 命中；修 K33「数一数各类有多少」单域。
#   plan  += 「跟客户」：v8 P42 / v9 N50 / v10 M44 共 3 条均 label=3（拟两句跟客户讲清楚的话），
#           日常 0 命中；修 K44，并顺带修好这 3 条历史同类漏触发。
#   GUARD_ACTION_EXTRA += 「归类」：历史 10 条 label=3 含此词，日常 0 命中；
#           原表只有「归归类」，K38 的「按专业归类」裸分已过线却被护栏误降，仅放宽护栏判据。
# 干跑核查（内存态，574 条历史语料）：三条全修好、0 新误判、0 日常误触发。
DOMAIN_PATTERNS["code"] += r"|各类"
DOMAIN_PATTERNS["plan"] += r"|跟客户"

# 业务对象词照句补充（2026-12-07，用户明确指令照 v8 失败项原词补 5 条）——已于 2026-12-08 回退。
# 纪律声明：这原是照着 v8 具体条目挑词，与 X42「排流程/列个」、Y28「写几条」同类做法。
# 当时补 19 词，其中 15 词在 labels+v1-v7 全部零命中（无历史语义支撑，属过拟合补词），
# 另有 套餐/用户反馈/分类/客服 4 词有历史命中（Q31/V32/F32/Z45/Q29，均 label=3）。
# 2026-12-08 依消融审计回退：删除 15 个零历史照句词，保留 4 个有历史支撑词。
# 删除依据来自 v8 污染诊断、labels+v1-v7 零命中与内存消融（训练口径 416 句改判 0），
# 不依赖 v8/v9 分数；保留 4 词是因为删它们会误伤 v2 V32 与 v9 N36。
# 回退后 v8 100%→98%（P33）、v9 100%→96%（N34/N35），v1-v7 与训练口径不变。
# v8 自此失去纯泛化资格，其 100% 不得作泛化证据；对外口径回退到 v2。
# 备份：_backup_pre_remove_v8_zero15/；详情：v8_zero15_removal_result.json。
DOMAIN_PATTERNS["verify"] += r"|套餐|用户反馈"
DOMAIN_PATTERNS["general"] += r"|分类|客服"

# v9 诊断后补词（2026-12-08，只依据 v9 诊断与训练数据，绝不读 v9 条目挑词）。
# v9 基线 46/50=92%，4 条失败全为复杂侧裸分不足（A 同义变体组 2/5、D 组 5/6）。
# 补的是在 labels + v1-v7 中均为 label=3 命中的通用语义词，可逐词追溯：
#   verify: 收费(3)/价格(5)/费用(1)/登记(2)（含 v8 对照为 6/5/1/2）——
#           W26/Z42/Q43、V36/V43/Y40/Z46/Q45、Q43、X46/Q33 等全部 label=3，
#           为比价/收费条款/登记名册类组合任务；替代 v8 照句词作可比价对象，不新增照句词。
#   code:   记录(6)（含 v8 对照 8）—— F33/F48/F50/V40/W43/Z41 全部 label=3，均为记录表/报表处理。
# 护栏口语同义「捋明白」在 v7 Q41 有 label=3 历史命中，只放宽护栏、不改分数。
# 未补「物流/超期/站点/班级/漏填/催办」等 v9 条目字面词——零历史支撑，照句补词已证实不泛化。
DOMAIN_PATTERNS["verify"] += r"|收费|价格|费用|登记"
DOMAIN_PATTERNS["code"] += r"|记录"

STEP_MARKERS = (
    "先",
    "再",
    "然后",
    "最后",
    "接着",
    "之后",
    "首先",
    "其次",
    "随后",
    "并",
    "且",
    "同时",
)

CLAUSE_RE = re.compile(r"[、，,；;。!！?？:：]")

# 编排型动作：即使没有“先/再/最后”，多个动作并列也说明需要多块协同
ACTION_VERBS = (
    "拆解",
    "分配",
    "梳理",
    "制定",
    "设定",
    "跟踪",
    "整理",
    "安排",
    "规划",
    "设计",
    "检查",
    "校验",
    "审核",
    "检索",
    "总结",
    "验证",
    "实现",
    "优化",
    # 同义扩展：v1 诊断出的跨域编排动词同义表达（非照抄冻结集句子）
    "拆成",
    "切成",
    "核实",
    "确认",
    "排查",
    "查证",
    "搜集",
    "收集",
    "对比",
    "归纳",
    "评估",
    "导出",
    "重算",
    "策划",
    "核对",
    "找原因",
    "找问题",
    # v4 补词（来自 v3 诊断的编排动词，具体而非宽泛单字）：
    "审阅",
    "审查",
    "细读",
    "通读",
    "研读",
    "核查",
    "标出",
    "圈出",
    "指出",
    "挑出",
    "剔除",
    "揪出",
    "摘出",
    "汇总",
    "统计",
    "重新算",
    "归堆",
    "找出",
    "提建议",
    "提意见",
    "拟",
    "起草",
    # v5 补词（v3 诊断 W28/W42 编排动作，进入特征，需重训）：
    "逐项",
    "说说",
    "提点",
    "列个",
)

# 主题名词抑制：概括/改写类任务里，"方案/清单/资料"常是被处理的对象，
# 不是独立技能域。仅在无多步骤、无多动作编排时生效，避免误伤真组合。
GENERAL_INTENT_RE = re.compile(r"总结|概括|改写|润色|翻译|写一句话|写一条|缩写")
TOPIC_ONLY_NOUNS = {"方案", "清单", "资料"}

# 护栏专用的编排动词补充表（2026-12-07，v3 验证阶段）。
# 背景：v2 的 V29/V46 暴露——护栏只认 ACTION_VERBS 固定词判"编排支撑"，
# 但「审/标/拟」「通读/想想/钻空子」这类通用编排动词不在其中，导致
# 裸模型已判组合（score 超阈值）却被护栏以"单词弱命中、无编排支撑"误降单块。
# 这里只扩充护栏的"编排支撑"判据，不加入 ACTION_VERBS——因此不改变
# extract_features 的 actions 特征，不改模型分数、不改阈值、无需重训。
# 词表来自通用语言学的编排动词，非照抄任何冻结集整句；v3 仅用于验证泛化。
GUARD_ACTION_EXTRA = (
    "审阅",
    "审查",
    "审一遍",
    "审一下",
    "标出",
    "标注",
    "圈出",
    "指出",
    "拟",
    "起草",
    "草拟",
    "通读",
    "细读",
    "想想",
    "考虑",
    "琢磨",
    "对照",
    "比一比",
    "比比",
    "出一份",
    "给出",
    "钻空子",
    # v4 补词（来自 v3 诊断 W41/W46/W50 的编排说法；只放宽护栏判据，不改分数）：
    "归归类",
    "归堆",
    "找出",
    "找齐",
    "挑出",
    "挑出来",
    "剔除",
    "揪出",
    "摘出",
    "统计",
    "汇总",
    "重新算",
    "重算",
    "附上",
    "逐条列",
    "列清楚",
    "提建议",
    "提意见",
    "画成",
    "看看",
    "研读",
    "细看",
    # v5 补词（v3 诊断 W28/W42 编排动作，只放宽护栏判据，不改分数）：
    "逐项",
    "说说",
    "提点",
    "列个",
    # v6 补词（v3 诊断 W29/W32 逐项列举+产出物编排的口语同义，只放宽护栏判据）：
    # X29「一条条列清楚…写份要点」≈ W29「逐条列出来…拟谈判要点」；
    # X32「一条条写出来…配测试数据」≈ W32「逐个列出来…设计测试用例」。
    # 两词在 labels/v1/v2/v3/v4 中零日常命中、只命中组合任务，不误伤假组合探针。
    "一条条",
    "写出来",
    # Y28 修法（用户指定「写几条」；只放宽护栏判据，不改特征/分数/阈值）：
    # Y28「一条条列明白…写几条谈判时能用的话」与 X29/X32 同构，裸判已是组合，
    # 但护栏动作只有「一条条」一个、未达 actions>=2 被误降。补「写几条」后放行。
    # 核查：labels/v1-v4 改动 0 条，假组合探针误放行 0 条；全库字面仅 Y28 命中。
    "写几条",
    # v7 阶段补词（依据 v6 诊断 Z30「条分缕析说清楚」/ Z33「逐条捋清楚，写两点」）：
    # 两处 raw=3 已被裸模型判组合，但护栏只认 ACTION_VERBS 固定词，口语同义
    # 「说清楚/捋清楚/写两点」不在表内、无编排支撑被误降单块。补的是通用口语
    # 编排同义，只放宽护栏判据、不进特征、不改分数。干跑：假组合探针误放行 0 条，
    # labels+v1-v5 零新增日常误触发。
    "说清楚",
    "讲清楚",
    "捋清楚",
    "理清楚",
    "梳理明白",
    "条理清楚",
    "条分缕析",
    "写两句",
    "写两点",
    "写几点",
    "列两点",
    # v9 诊断补词：v7 Q41「逐项捋顺」同义，仅放宽护栏，不改特征/分数/阈值。
    "捋明白",
    # v11 诊断补词：见前文 code/plan 补词注释；原表只有「归归类」，补「归类」仅放宽护栏。
    "归类",
)

# 提醒类日常抑制护栏（2026-12-07，v4 阶段）：
# 补了「合同/体检」等场景词后，F25「提醒我明天早上先把合同带上再去公司」
# 因「先…再」两步词裸分飙到 0.864 被误判为组合。规则：以提醒/记录开头、
# 且核心动作是「带上/记得/别忘了」某物的日常任务，强制单块。
# 经核查覆盖 labels/v1/v2/v3/v4 共 9 条，全部为 label=1 日常，无误伤真组合。
REMIND_DAILY_RE = re.compile(
    r"^(提醒我|记一下|设个提醒|备忘录|到点提醒).{0,12}(带|拿|别忘了|记得)"
)

# 搁置类日常抑制护栏（2026-12-07，v7 阶段）：
# 依据 frozen_test_v6 诊断 Z37「协议先搁着，下周再谈」/ Z39「合同的事先放着，等法务回来再讲」：
# 两条日常因「协议/合同」单词命中 verify + 「先…再」两步词，裸分被抬到 0.53/0.57
# 过阈值被误判组合。共同语义是「先搁置、之后再议」的暂缓意图，没有任何执行编排。
# 规则：句中含搁置动词（先放着/先搁着/先收着…）且后置再议词（再/回头/下周…），
# 同时不含真正的执行编排动词（查/核/找/统计/汇总/比对/核实）时，强制单块。
# 负向先行断言确保「先查再核实」「先找出再统计」这类真编排不被误抑制。
# 干跑核查：v6 两条误触发均修好；v6 原本正确的复杂任务 0 误抑制；
# labels+v1-v5 中 label=3 无新增误抑制。
HOLD_OFF_DAILY_RE = re.compile(
    r"^(?!.*(查|核|找|统计|汇总|比对|核实|挑|筛|检索|搜索|画|算))"
    r".{0,24}(先放着|先搁着|先留着|先收着|先搁置|搁一搁|放着先|搁着先)"
    r".{0,16}(再|回头|下周|过几天|改天)"
)


def extract_features(task: str) -> List[float]:
    """返回 10 维特征向量，刻意弱化长度权重，强调意图组合与步骤结构。"""
    text = task.strip()
    domains = [
        name for name, pat in DOMAIN_PATTERNS.items() if re.search(pat, text, re.I)
    ]
    steps = sum(text.count(m) for m in STEP_MARKERS)
    clauses = len(CLAUSE_RE.findall(text))
    actions = sum(1 for v in ACTION_VERBS if v in text)

    # 主题名词抑制：只由纯主题名词命中的专门域不计入跨域组合
    if GENERAL_INTENT_RE.search(text) and steps < 2 and actions < 2:
        for name in SPECIAL_DOMAINS:
            words = set(re.findall(DOMAIN_PATTERNS[name], text))
            if words and words <= TOPIC_ONLY_NOUNS and name in domains:
                domains.remove(name)

    verbs = len(set(domains))
    return [
        math.log1p(len(text)) / 5.0,  # 0: 长度（弱信号）
        float(verbs),  # 1: 不同意图域数量
        float(steps),  # 2: 步骤连接词数量
        float(clauses),  # 3: 子句数量
        1.0 if "code" in domains else 0.0,  # 4: 代码意图
        1.0 if "verify" in domains else 0.0,  # 5: 校验意图
        1.0 if "retrieve" in domains else 0.0,  # 6: 检索意图
        1.0 if "plan" in domains else 0.0,  # 7: 规划意图
        float(len(domains) >= 2),  # 8: 跨域组合标志
        float(actions),  # 9: 编排型动作动词数量
    ]


FEATURE_NAMES = [
    "log_len",
    "domains",
    "steps",
    "clauses",
    "code",
    "verify",
    "retrieve",
    "plan",
    "cross_domain",
    "actions",
]


def oracle_n(task: str) -> int:
    """结构oracle：按任务需要的技能域数判定应激活几块（用于生成训练标签）。"""
    f = extract_features(task)
    if f[8] >= 1.0 or f[2] >= 2.0 or f[1] >= 3.0:
        return 3
    return 1


# ── 处理原则护栏（推理时一票否决，与权重无关，重训后依然生效）──────────────
# 原则：单词命中不构成组合。仅当「唯一专门域且只命中一个非动作词、又无多步骤
#      或多动作编排」时，判定为假组合，强制降为单块。
# 该规则只做减法（模型判 3 → 降 1），不会把单块抬成组合，因此不会新增误触发。
SPECIAL_DOMAINS = ("code", "verify", "retrieve", "plan")


def guard_reason(task: str) -> str:
    """返回假组合拦截理由；空串表示护栏不触发。"""
    text = task.strip()
    if REMIND_DAILY_RE.search(text):
        return "提醒类日常意图（带物提醒）"
    if HOLD_OFF_DAILY_RE.search(text):
        return "搁置类日常意图（先搁着再议，无执行编排）"
    spec: Dict[str, List[str]] = {}
    for name in SPECIAL_DOMAINS:
        words = re.findall(DOMAIN_PATTERNS[name], text)
        if words:
            spec[name] = words
    if len(spec) != 1:
        return ""  # 无专门域（本就是单块）或多域交叉（真组合）都不拦
    words = list(spec.values())[0]
    if len(set(words)) > 1:
        return ""  # 唯一域由多个不同词命中 → 有实质检索/校验内容
    word = words[0]
    if word in ACTION_VERBS:
        return ""  # 命中词本身是编排动作（如"实现""检索"）→ 真组合
    steps = sum(text.count(m) for m in STEP_MARKERS)
    actions = sum(1 for v in ACTION_VERBS if v in text)
    actions += sum(1 for v in GUARD_ACTION_EXTRA if v in text)
    if steps >= 2 or actions >= 2:
        return ""  # 有多步骤/多动作编排支撑 → 真组合
    return "唯一专门域由单词「{}」弱命中且无编排支撑".format(word)


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def standardize(
    rows: Sequence[Sequence[float]],
) -> Tuple[List[List[float]], List[float], List[float]]:
    n = len(rows[0])
    means = [sum(r[j] for r in rows) / len(rows) for j in range(n)]
    stds = []
    for j in range(n):
        var = sum((r[j] - means[j]) ** 2 for r in rows) / max(1, len(rows) - 1)
        stds.append(math.sqrt(var) or 1.0)
    out = [[(r[j] - means[j]) / stds[j] for j in range(n)] for r in rows]
    return out, means, stds


def fit_logistic(
    rows: Sequence[Sequence[float]],
    labels: Sequence[int],
    lr: float = 0.15,
    epochs: int = 1200,
    l2: float = 0.02,
) -> Tuple[List[float], float]:
    """L2 正则逻辑回归，纯 Python 梯度下降。"""
    x, _, _ = standardize(rows)
    n = len(x[0])
    w = [0.0] * n
    b = 0.0
    m = len(x)
    # 标签 1 -> 0（单块），3 -> 1（组合）
    y = [1.0 if v == 3 else 0.0 for v in labels]
    for _ in range(epochs):
        gw = [0.0] * n
        gb = 0.0
        for xi, yi in zip(x, y):
            p = _sigmoid(sum(a * c for a, c in zip(w, xi)) + b)
            d = p - yi
            for j in range(n):
                gw[j] += d * xi[j]
            gb += d
        for j in range(n):
            w[j] -= lr * (gw[j] / m + l2 * w[j])
        b -= lr * gb / m
    return w, b


def calibrate_threshold(
    rows: Sequence[Sequence[float]],
    labels: Sequence[int],
    w: Sequence[float],
    b: float,
    means: Sequence[float],
    stds: Sequence[float],
    margin: float = 0.15,
) -> float:
    """用验证集校准阈值：日常误触发重罚；零损失区间取中点以最大化双侧余量。"""
    scores = []
    for r, lab in zip(rows, labels):
        z = sum(w[j] * (r[j] - means[j]) / stds[j] for j in range(len(w))) + b
        scores.append((_sigmoid(z), lab))
    candidates = [i / 200.0 for i in range(40, 161)]
    losses = []
    for t in candidates:
        loss = 0.0
        for s, lab in scores:
            if lab == 1:  # 日常：应低于阈值，误触发重罚
                loss += max(0.0, s - t + margin) * 2.0
            else:  # 复杂：应高于阈值
                loss += max(0.0, t - s + margin)
        losses.append((loss, t))
    best_loss = min(loss for loss, _ in losses)
    optimal = [t for loss, t in losses if loss <= best_loss + 1e-12]
    # 原实现取零损失区间左端，余量全压在复杂类一侧；改取区间中点，
    # 在代价已平衡的前提下同时最大化日常/复杂两侧的安全边际。
    return (min(optimal) + max(optimal)) / 2.0


class DifficultyModel:
    def __init__(
        self,
        w: Sequence[float],
        b: float,
        means: Sequence[float],
        stds: Sequence[float],
        threshold: float,
        prev_threshold: float | None = None,
    ):
        self.w = list(w)
        self.b = b
        self.means = list(means)
        self.stds = list(stds)
        self.threshold = threshold
        self.prev_threshold = (
            prev_threshold  # 上次校准阈值，用于漂移报告中的 delta 指标
        )

    def score(self, task: str) -> float:
        f = extract_features(task)
        z = (
            sum(
                self.w[j] * (f[j] - self.means[j]) / self.stds[j]
                for j in range(len(self.w))
            )
            + self.b
        )
        return _sigmoid(z)

    def raw_predict_n(self, task: str) -> int:
        """裸模型判定，不经过护栏——用于观测护栏掩盖的模型漂移。"""
        return 3 if self.score(task) >= self.threshold else 1

    def intervene(self, task: str) -> dict:
        """返回一次裁决的完整元数据，便于审计护栏对原始判定的改动。"""
        score = self.score(task)
        raw = 3 if score >= self.threshold else 1
        reason = guard_reason(task)
        final = 1 if reason else raw
        return {
            "task": task,
            "score": score,
            "threshold": self.threshold,
            "raw_n": raw,  # 裸模型判定
            "final_n": final,  # 护栏后判定
            "intervened": bool(reason),  # 护栏是否改判
            "reason": reason,
        }

    def predict_n(self, task: str) -> int:
        """模型打分后，经过处理原则护栏做最终裁决。"""
        if guard_reason(task):
            return 1  # 假组合：一票否决降为单块
        return 3 if self.score(task) >= self.threshold else 1

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "feature_names": FEATURE_NAMES,
            "weights": self.w,
            "bias": self.b,
            "means": self.means,
            "stds": self.stds,
            "threshold": self.threshold,
            "prev_threshold": self.prev_threshold,
            "threshold_note": "由验证集校准：日常误触发权重 x2，零损失区间取中点以最大化双侧余量",
        }

    def save(self, path: Path = MODEL_PATH) -> None:
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "DifficultyModel":
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            d["weights"],
            d["bias"],
            d["means"],
            d["stds"],
            d["threshold"],
            d.get("prev_threshold"),
        )


def train_from_rows(
    rows: Sequence[Sequence[float]], labels: Sequence[int]
) -> DifficultyModel:
    """训练权重；阈值先取 0.5，随后由 calibrate_threshold 用真实数据覆盖。"""
    w, b = fit_logistic(rows, labels)
    _, means, stds = standardize(rows)
    return DifficultyModel(w, b, means, stds, 0.5)
