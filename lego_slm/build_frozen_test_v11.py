"""一次性构建 frozen_test_v11（50 条：日常 28 / 复杂 22）。

纪律（本轮为「补搁置样本重训后重建纯泛化集」）：
  - 建集依据只来自训练数据（labels.json 74 条）与上一轮诊断
    （重训后 v10 由 100% 掉到 94%：M33/M37/M44 三条复杂句裸分不足），
    绝不干跑模型、不据模型判定挑词。基线只测一次。
  - 本集是重训后的**全新纯泛化集**：训练集已含 8 条搁置样本（id69-76），
    因此 v11 必须排除这 8 条及任何高相似句——搁置探针全部改用全新对象
    （发票/报价单/保单/电影票/邀请函/明信片/会议纪要等），与训练集零交集。
  - 复杂句只用 labels + v1-v10 已有历史支撑的通用词（价格/报价/差额/名册/
    分组/明细/归类/分类/查清楚/查官网/参数/口径/要问/核对等），覆盖 v10
    掉分的三类（反馈归类 / 搁置负向断言 / 跨域核对规划），但场景全新。
  - 冻结后 SHA 固化在 evaluate_frozen.py / ci_check.py；
    训练/回归/漂移脚本禁读。

与 labels(74) + v1-v10(500) 共 574 句零重复，字符最高相似度 < 0.82
（difflib.SequenceMatcher）。运行 --check 只做相似度核查、不落盘。

运行：python -m lego_slm.build_frozen_test_v11 --check   （核查相似度）
      python -m lego_slm.build_frozen_test_v11           （仅在核查通过后建集一次）
"""

import argparse
import difflib
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

TASKS = [
    # ---------- 日常 28 条 ----------
    # 通用日常 20 条（全新场景，避开 v1-v10 高频模板）
    ("K01", "把这句评语改得客气些。", 1, "改写", "单一语气改写", "general"),
    ("K02", "「守口如瓶」这个成语出自哪里？", 1, "问答", "单一词义问答", "general"),
    ("K03", "记一下：周四傍晚去驿站取包裹。", 1, "记录", "单一记录", "general"),
    ("K04", "提醒我出门前把燃气阀关掉。", 1, "提醒", "单一提醒", "general"),
    ("K05", "把窗台的绿萝挪到阴影处。", 1, "日常", "单一日常动作", "general"),
    ("K06", "这句问候语帮我译成西班牙语。", 1, "翻译", "单一翻译", "general"),
    ("K07", "这条短信帮我缩成一句话。", 1, "缩写", "单一压缩改写", "general"),
    ("K08", "给刚退休的邻居写一句祝福。", 1, "文案", "单一文案", "general"),
    ("K09", "这本杂志我随手翻了几页。", 1, "问答", "扫字弱命中，无编排", "general"),
    ("K10", "提醒我路过药店买瓶碘伏。", 1, "提醒", "单一提醒", "general"),
    ("K11", "这段演讲稿帮我润色得更有气势。", 1, "润色", "单一润色改写", "general"),
    ("K12", "这个电话号码我记在便签上了。", 1, "记录", "单一记录", "general"),
    ("K13", "快递柜的取件码我拍下来了。", 1, "记录", "单一记录", "general"),
    ("K14", "把这段开场白改得更自然些。", 1, "改写", "单一改写", "general"),
    ("K15", "在日历上标个记号就行。", 1, "写作", "单一写作", "general"),
    ("K16", "这几段话帮我调整下顺序。", 1, "改写", "单一改写", "general"),
    ("K17", "那摞旧报纸我大致看过。", 1, "问答", "弱动作，无编排", "general"),
    ("K18", "给新开的网店想个招牌名。", 1, "创意", "单一命名", "general"),
    ("K19", "把「掩耳盗铃」译成韩语。", 1, "翻译", "单一翻译", "general"),
    ("K20", "一句话介绍：款式新，尺码全。", 1, "文案", "单一文案", "general"),
    # 搁置日常 8 条（全新对象，排除 id69-76 及历史搁置句）；重训泛化验证核心
    (
        "K21",
        "这张发票先搁着，月底再报。",
        1,
        "纯日常",
        "verify 域+搁置，应裸判单块",
        "verify",
    ),
    (
        "K22",
        "那份报价单我先收着，回头再看。",
        1,
        "纯日常",
        "verify 域+搁置，应裸判单块",
        "verify",
    ),
    (
        "K23",
        "这张保单先放着，过几天再看。",
        1,
        "纯日常",
        "verify 域+搁置，应裸判单块",
        "verify",
    ),
    (
        "K24",
        "那张电影票先留着，周末再用。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "K25",
        "这份邀请函先搁置，改天再拆。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "K26",
        "那张明信片先收着，回头再寄。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "K27",
        "这份会议纪要先搁着，下周再看。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    ("K28", "这事搁着先，过几天再提。", 1, "纯日常", "倒装搁置，应维持单块", "general"),
    # ---------- 复杂 22 条（全新场景，只用历史支撑通用词） ----------
    # A 比价+组合
    (
        "K29",
        "两家宠物医院的绝育报价差很多，查清楚包含哪些项目，再挑一家性价比高的。",
        3,
        "检索+校验+规划",
        "报价/查清楚/挑，通用词新场景",
        "verify+retrieve+plan",
    ),
    (
        "K30",
        "两家月嫂公司的服务费口径不同，逐项核对，再列几个签约前要问的问题。",
        3,
        "校验+规划",
        "口径/核对/要问，通用词新场景",
        "verify+plan",
    ),
    # A2 登记表+分组
    (
        "K31",
        "这份业主名册按楼栋分组，联系方式缺失的挑出来，再列一份明细。",
        3,
        "校验+代码",
        "名册/分组/挑出/明细，通用词新场景",
        "verify+code",
    ),
    (
        "K32",
        "这些图书借阅记录按班级汇总，逾期未还的挑出来，再拟一份催还通知。",
        3,
        "校验+代码",
        "记录/汇总/挑出，通用词新场景",
        "verify+code",
    ),
    # B 反馈归类（覆盖 v10 M33 掉分类型）
    (
        "K33",
        "这周客服转来的咨询按问题类型归堆，数一数各类有多少，再拟两条处理意见。",
        3,
        "总结+代码+规划",
        "归堆/统计/拟，通用词新场景",
        "general+code+plan",
    ),
    (
        "K34",
        "这批售后评价按好评差评归类，算出各类占比，再提两条改进建议。",
        3,
        "总结+代码+规划",
        "归类/算/建议，通用词新场景",
        "general+code+plan",
    ),
    # C 真组合正向 + 搁置负向断言（覆盖 v10 M37 掉分类型）
    (
        "K35",
        "帮我查一下这批建材的出入库数，核对台账后把差额列成表。",
        3,
        "检索+校验+代码",
        "查/核对/差额，真编排",
        "retrieve+verify+code",
    ),
    (
        "K36",
        "这批体检数据先核一遍，指标超标的挑出来，再按科室汇总人数。",
        3,
        "校验+代码",
        "体检/指标/超标/挑出，真编排",
        "verify+code",
    ),
    (
        "K37",
        "那批合同扫描件先放着，但今天得把每份的签署日期逐项核对完再归档。",
        3,
        "校验+代码",
        "先放着+逐项核对，负向断言应放行",
        "verify+code",
    ),
    (
        "K38",
        "把这几份报名表按专业归类，数清每类人数，再给出三条筛选建议。",
        3,
        "总结+代码+规划",
        "归类/数/建议，真编排",
        "general+code+plan",
    ),
    # D 其他跨域（覆盖 v10 M44 掉分类型）
    (
        "K39",
        "两版物业合同的停车费条款说法不一，逐项核对，再列几个要问业主的问题。",
        3,
        "校验+规划",
        "停车费/说法不一/逐项/要问，跨域",
        "verify+plan",
    ),
    (
        "K40",
        "这几款净水器的滤芯参数各家写得不一，我去官网查清楚，再按性价比排序。",
        3,
        "检索+校验+规划",
        "参数/查官网/排序，跨域",
        "retrieve+verify+code",
    ),
    (
        "K41",
        "帮我核对这一季度的水电费单据，金额对不上的挑出来，再按楼层数笔数。",
        3,
        "校验+代码",
        "核对/费用/单据/挑出，跨域",
        "verify+code",
    ),
    (
        "K42",
        "两家搬家公司报价差在哪，帮我逐项核对，再写两点给客户的说明。",
        3,
        "校验+规划",
        "报价/逐项核对/说明，跨域",
        "verify+plan",
    ),
    (
        "K43",
        "把近半年面粉的行情查一下，核对几家供应商的报价后，整理成一张比价表。",
        3,
        "检索+校验+代码",
        "查/核对/报价/比价表，跨域",
        "retrieve+verify+code",
    ),
    (
        "K44",
        "两份车险保单的免责范围不一样，帮我逐条列清楚，再拟两句跟客户讲明白的话。",
        3,
        "校验+规划",
        "保单/免责/逐条/拟，跨域",
        "verify+plan",
    ),
    (
        "K45",
        "两款净化器标的噪音分贝差了不少，我想上官网查证，再按售价排个先后。",
        3,
        "检索+校验+规划",
        "查证/售价/排序，跨域",
        "retrieve+verify+code",
    ),
    (
        "K46",
        "两家印刷厂给的报价单上，运费算法对不上，逐项核对后再列几个要问客服的点。",
        3,
        "校验+规划",
        "报价/运费/逐项核对/要问，跨域",
        "verify+plan",
    ),
    (
        "K47",
        "两份化验单上的几项指标对不齐，逐项核一遍，再列几个要问医生的点。",
        3,
        "校验+规划",
        "化验/指标/逐项核/要问，跨域",
        "verify+plan",
    ),
    (
        "K48",
        "两所学校的助学金评定条件出入不小，逐项比一比，再列几个要问招生办的点。",
        3,
        "校验+规划",
        "逐项比/要问，跨域",
        "verify+plan",
    ),
    (
        "K49",
        "刚到的这批配件，规格参数和订单写的不符，先上官网查证，再按性价比挑一挑。",
        3,
        "检索+校验+规划",
        "规格参数/查证/性价比，跨域",
        "retrieve+verify+code",
    ),
    (
        "K50",
        "房东发来的两版合同，押金条款对不上，我逐条比对后，再列两处要问他的事。",
        3,
        "校验+规划",
        "合同/押金/逐条比对/要问，跨域",
        "verify+plan",
    ),
]


def load_history_texts() -> tuple:
    """训练 labels + v1-v10 全部冻结集的任务文本。"""
    rows = []
    d = json.loads((ROOT / "labels.json").read_text(encoding="utf-8"))
    for x in d["tasks"]:
        rows.append(("labels#{}".format(x["id"]), x["task"]))
    for v in ["frozen_test.json"] + [
        "frozen_test_v{}.json".format(i) for i in range(2, 11)
    ]:
        p = ROOT / v
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for t in data["tasks"]:
            rows.append(("{}#{}".format(v, t["id"]), t["task"]))
    return rows


def check_similarity() -> None:
    hist = load_history_texts()
    print("历史句库: {} 条（labels 74 + v1-v10 500）".format(len(hist)))
    print("=" * 78)
    worst = []
    for tid, task, *_ in TASKS:
        best = (0.0, "")
        for src, text in hist:
            r = difflib.SequenceMatcher(None, task, text).ratio()
            if r > best[0]:
                best = (r, "{} | {}".format(src, text))
        worst.append((best[0], tid, task, best[1]))

    over = [w for w in worst if w[0] >= 0.82]
    worst.sort(reverse=True)
    print("相似度最高 TOP 12:")
    for r, tid, task, src in worst[:12]:
        flag = "  <== 超标" if r >= 0.82 else ""
        print("  {} {:.3f} | {}{}".format(tid, r, task, flag))
        if r >= 0.82:
            print("          撞: {}".format(src))

    # 训练集 8 条搁置样本专项核对
    print("=" * 78)
    hold = [
        (src, text)
        for src, text in hist
        if src.startswith("labels#") and 69 <= int(src.split("#")[1]) <= 76
    ]
    print("与训练集 8 条搁置样本(id69-76)最高相似度:")
    for tid, task, *_ in [
        t
        for t in TASKS
        if t[0] in ("K21", "K22", "K23", "K24", "K25", "K26", "K27", "K28")
    ]:
        best = max(
            (
                (difflib.SequenceMatcher(None, task, tx).ratio(), src, tx)
                for src, tx in hold
            )
        )
        print("  {} {:.3f} | {}".format(tid, best[0], task))

    print("=" * 78)
    print("超标条数: {} / {}（阈值 0.82）".format(len(over), len(TASKS)))
    if over:
        print("仍需改写上述超标条目后再建集。")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只核查相似度，不落盘")
    args = ap.parse_args()

    if args.check:
        check_similarity()
        return

    # 建集前强制再跑一次相似度硬校验
    hist = load_history_texts()
    for tid, task, *_ in TASKS:
        best = max(difflib.SequenceMatcher(None, task, tx).ratio() for _, tx in hist)
        if best >= 0.82:
            raise SystemExit(
                "{} 相似度 {:.3f} >= 0.82，拒绝建集；请先改写".format(tid, best)
            )

    tasks = [
        {
            "id": tid,
            "task": task,
            "label": label,
            "category": cat,
            "reason": reason,
            "domains": dom,
        }
        for tid, task, label, cat, reason, dom in TASKS
    ]
    body = {
        "meta": {
            "name": "frozen_test_v11",
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(tasks),
            "daily": sum(1 for t in tasks if t["label"] == 1),
            "complex": sum(1 for t in tasks if t["label"] == 3),
            "role": "补搁置样本重训后的全新纯泛化集：训练集已含 id69-76 八条搁置样本，本集全部改用全新对象与说法（与训练集零交集），检验模型是否真从数据学到搁置语义、以及重训后通用词复杂场景的真实泛化。冻结后只测一次基线，不据其结果改模型。",
            "rule": "Once written, this file is LOCKED. Training, threshold calibration, guard tuning and dictionary editing MUST NOT read it. Only evaluate_frozen.py and compare_eval.py read it.",
            "blind_labels": "本机 16GB 显存无法稳定运行 27B 双标；有 ≥24GB 显存机器可用 BLIND_MODEL 环境变量补做。",
            "covers": [
                "通用日常（K01-K20）：全新场景，避开 v1-v10 高频模板",
                "搁置日常（K21-K28）：全新对象（发票/报价单/保单/电影票/邀请函/明信片/会议纪要/倒装），排除训练集 id69-76 及高相似句",
                "A 比价+组合（K29-K30）：宠物医院/月嫂公司报价+查清楚+要问",
                "A2 登记表+分组（K31-K32）：业主名册/借阅记录+分组+明细",
                "B 反馈归类（K33-K34）：客服咨询/售后评价+归堆归类+建议，覆盖 v10 M33 掉分类型",
                "C 真组合正向+搁置负向断言（K35-K38）：报销单/体检数据真编排、合同扫描件先放着但逐项核对，覆盖 v10 M37 掉分类型",
                "D 其他跨域（K39-K50）：全新场景通用校验+检索+规划，含车险保单类（覆盖 v10 M44 掉分类型）",
            ],
            "similarity_check": "与 labels(74) + v1-v10(500) 共 574 句零重复，字符最高相似度 < 0.82（difflib.SequenceMatcher）；训练集 8 条搁置样本专项核对无高相似句",
            "baseline_diagnosis_source": "重训后 v10 由 100% 掉到 94% 的诊断（M33/M37/M44 三条复杂句裸分不足）、HOLD_OFF_TRAIN_PLAN.md、labels.json 74 条训练数据",
        },
        "tasks": tasks,
    }
    path = ROOT / "frozen_test_v11.json"
    text = json.dumps(body, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    print("已生成:", path)
    print(
        "条数:",
        len(tasks),
        "| 日常",
        body["meta"]["daily"],
        "| 复杂",
        body["meta"]["complex"],
    )
    print("SHA256:", sha)
    print("请手工记录此哈希，同步固化到 evaluate_frozen.py / ci_check.py。")


if __name__ == "__main__":
    main()
