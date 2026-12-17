"""一次性构建 frozen_test_v12（50 条：日常 28 / 复杂 22）。

纪律（本轮为「v11 三条失败项改词表并重训后重建纯泛化集」）：
  - 建集依据只来自训练数据（labels.json 74 条）与上一轮诊断
    （v11 基线 47/50=94%：K33/K44 裸分不足、K38 护栏误伤；以及补词
     「各类」/「跟客户」/「归类」在 v1-v10 的历史 label=3 命中支撑），
    绝不干跑模型、不据模型判定挑词。基线只测一次。
  - v11 已被用于诊断并触发改词表，失去纯泛化地位；v12 是改词表+重训后的
    **全新纯泛化集**：必须排除 v11 已用条目与任何高相似句，场景全新。
  - 复杂句覆盖三类修复的语义类型（统计各类/跟客户话术/归类护栏放行），
    但只用 labels + v1-v11 已有历史支撑的通用词，不照抄任何失败项原句。
  - 冻结后 SHA 固化在 evaluate_frozen.py / ci_check.py；训练/回归/漂移脚本禁读。

与 labels(74) + v1-v11(550) 共 624 句零重复，字符最高相似度 < 0.82
（difflib.SequenceMatcher）。运行 --check 只做相似度核查、不落盘。

运行：python -m lego_slm.build_frozen_test_v12 --check   （核查相似度）
      python -m lego_slm.build_frozen_test_v12           （仅在核查通过后建集一次）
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
    # 通用日常 20 条（全新场景，避开 v1-v11 高频模板）
    ("L01", "麻烦把这段导游词说得亲切点。", 1, "改写", "单一语气改写", "general"),
    ("L02", "「胸有成竹」的典故出自哪本书？", 1, "问答", "单一词义问答", "general"),
    ("L03", "周六上午去洗衣店取大衣，记下来。", 1, "记录", "单一记录", "general"),
    ("L04", "阳台那盆花该浇水了，提醒我一下。", 1, "提醒", "单一提醒", "general"),
    ("L05", "桌面上的文件堆得乱，理整齐就行。", 1, "日常", "单一日常动作", "general"),
    ("L06", "这句欢迎辞帮我翻成日语。", 1, "翻译", "单一翻译", "general"),
    ("L07", "这条朋友圈压到十五个字以内。", 1, "缩写", "单一压缩改写", "general"),
    ("L08", "表弟考上大学了，替我想句祝贺的话。", 1, "文案", "单一文案", "general"),
    ("L09", "那本画册我只翻过封面。", 1, "问答", "弱动作，无编排", "general"),
    ("L10", "下班顺路取打印店的资料，记个备忘。", 1, "记录", "单一记录", "general"),
    ("L11", "这段产品说明读起来太绕，顺一下。", 1, "润色", "单一润色改写", "general"),
    ("L12", "新搬的住址我存进手机备忘录了。", 1, "记录", "单一记录", "general"),
    ("L13", "快递柜取件码发到我手机上了。", 1, "记录", "单一记录", "general"),
    ("L14", "这段解说词播的时候慢一点。", 1, "写作", "单一写作", "general"),
    ("L15", "那几段对话调一下先后顺序。", 1, "改写", "单一改写", "general"),
    ("L16", "旧报纸我大致浏览过一遍。", 1, "问答", "弱动作，无编排", "general"),
    ("L17", "给小区里的流浪猫起了个名字。", 1, "创意", "单一命名", "general"),
    ("L18", "这句俗语用英语该怎么讲？", 1, "翻译", "单一翻译", "general"),
    ("L19", "一句话介绍：颜色全，码数标准。", 1, "文案", "单一文案", "general"),
    ("L20", "这段通知的语气放软一点。", 1, "改写", "单一改写", "general"),
    # 搁置日常 8 条（全新对象，排除 v11 K21-K28 及训练集 id69-76）
    (
        "L21",
        "这张保修卡先收着，回头再登记。",
        1,
        "纯日常",
        "verify域+搁置，应裸判单块",
        "verify",
    ),
    (
        "L22",
        "那份快递单我先留着，过两天再查。",
        1,
        "纯日常",
        "verify域+搁置，应裸判单块",
        "verify",
    ),
    (
        "L23",
        "这张停车券先搁着，周末再用。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "L24",
        "那张生日贺卡先放着，改天再寄。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "L25",
        "这份读书笔记先搁置，下周再整理。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "L26",
        "那本相册先收着，过节再翻。",
        1,
        "纯日常",
        "无专门域+搁置，应维持单块",
        "general",
    ),
    (
        "L27",
        "这份体检表先留着，月底再交。",
        1,
        "纯日常",
        "verify域+搁置，应裸判单块",
        "verify",
    ),
    ("L28", "这事放着先，明天再说。", 1, "纯日常", "倒装搁置，应维持单块", "general"),
    # ---------- 复杂 22 条（全新场景，只用历史支撑通用词） ----------
    # A 统计各类（覆盖 K33 修复类型：code 域「各类」）
    (
        "L29",
        "运动会的报名表按班级归类，数清各类人数，再拟两条检录安排。",
        3,
        "总结+代码+规划",
        "归类/各类/拟，通用词新场景",
        "general+code+plan",
    ),
    (
        "L30",
        "这批志愿者登记按社区分组，统计各类人数，再写两条回访建议。",
        3,
        "总结+代码+规划",
        "分组/各类/建议，通用词新场景",
        "general+code+plan",
    ),
    # B 跟客户话术（覆盖 K44 修复类型：plan 域「跟客户」）
    (
        "L31",
        "客户拿来两份健身卡合同，退费条款对不上，逐项核对后写两句跟客户讲明白的话。",
        3,
        "校验+规划",
        "合同/逐项核对/跟客户，通用词新场景",
        "verify+plan",
    ),
    (
        "L32",
        "两家装修公司的保修条款写得不一样，帮我逐条列清楚，再拟两句跟客户说明白的说辞。",
        3,
        "校验+规划",
        "条款/逐条列/跟客户，通用词新场景",
        "verify+plan",
    ),
    # C 归类护栏放行（覆盖 K38 修复类型：GUARD_ACTION_EXTRA「归类」）
    (
        "L33",
        "把这几份入学申请按户籍归类，数清各类份数，再给出三条审核建议。",
        3,
        "总结+代码+规划",
        "归类/各类/给出/建议，真编排",
        "general+code+plan",
    ),
    # D 其他跨域 17 条（全新场景通用校验+检索+规划）
    (
        "L34",
        "两版手机套餐的流量计费口径不同，逐项核对，再列几个要问运营商的点。",
        3,
        "校验+规划",
        "口径/逐项/要问，跨域",
        "verify+plan",
    ),
    (
        "L35",
        "这批帮扶物资的发放清单按村组分组，缺领的挑出来，再列一份补发明细。",
        3,
        "校验+代码",
        "分组/挑出/明细，跨域",
        "verify+code",
    ),
    (
        "L36",
        "这几台设备的巡检记录按月份汇总，异常项标出来，再拟一份维保方案。",
        3,
        "校验+代码",
        "记录/汇总/异常/方案，跨域",
        "verify+code+plan",
    ),
    (
        "L37",
        "先查近三个月的汇率波动，核对银行牌价后整理成一张对照表。",
        3,
        "检索+校验+代码",
        "查/核对/牌价/对照表，跨域",
        "retrieve+verify+code",
    ),
    (
        "L38",
        "那批报销单据先收着，但月底前得把每张的金额逐项核完再入账。",
        3,
        "校验+代码",
        "先收着+逐项核，负向断言应放行",
        "verify+code",
    ),
    (
        "L39",
        "两家物流公司的运费算法对不上，逐项核对，再写两点给客户的说明。",
        3,
        "校验+规划",
        "运费/逐项核/说明，跨域",
        "verify+plan",
    ),
    (
        "L40",
        "去官网查一下这几款手机的屏幕参数，核对电商报价后列一张对比表。",
        3,
        "检索+校验+代码",
        "查官网/参数/报价/对比表，跨域",
        "retrieve+verify+code",
    ),
    (
        "L41",
        "两份劳动合同的试用期条款写得不一样，逐条列清楚，再拟两句跟人事确认的话。",
        3,
        "校验+规划",
        "条款/逐条列/拟，跨域",
        "verify+plan",
    ),
    (
        "L42",
        "这批投影仪的亮度参数各家标得不一，上官网查证后按价格排个先后。",
        3,
        "检索+校验+规划",
        "参数/查证/排序，跨域",
        "retrieve+verify+code",
    ),
    (
        "L43",
        "两家保洁公司的收费口径不同，逐项核对，再列几个要问客服的点。",
        3,
        "校验+规划",
        "收费/口径/逐项/要问，跨域",
        "verify+plan",
    ),
    (
        "L44",
        "两份水质检测报告的指标对不齐，逐项核一遍，再列几个要问检测站的点。",
        3,
        "校验+规划",
        "指标/逐项核/要问，跨域",
        "verify+plan",
    ),
    (
        "L45",
        "两家养老机构的入住条件出入不小，逐项比一比，再列几个要问院方的点。",
        3,
        "校验+规划",
        "逐项比/要问，跨域",
        "verify+plan",
    ),
    (
        "L46",
        "刚送来的这批试剂，批号和采购单对不上，先查官网验证，再按有效期挑一挑。",
        3,
        "检索+校验+规划",
        "查官网/验证/挑，跨域",
        "retrieve+verify+code",
    ),
    (
        "L47",
        "中介发来的两版租房协议，中介费条款对不上，我逐条比对后列两处要问他的事。",
        3,
        "校验+规划",
        "条款/逐条比对/要问，跨域",
        "verify+plan",
    ),
    (
        "L48",
        "两版健身房的私教课时计费写得不一样，逐项核对，再列几个要问前台的点。",
        3,
        "校验+规划",
        "计费/逐项/要问，跨域",
        "verify+plan",
    ),
    (
        "L49",
        "这批公益讲座的报名名单按年龄分组，重复报名的挑出来，再列一份确认明细。",
        3,
        "校验+代码",
        "分组/挑出/明细，跨域",
        "verify+code",
    ),
    (
        "L50",
        "两款电动牙刷的防水等级标得不一样，上官网查证后按售价排个先后。",
        3,
        "检索+校验+规划",
        "查证/售价/排序，跨域",
        "retrieve+verify+code",
    ),
]


def load_history_texts() -> tuple:
    """训练 labels + v1-v11 全部冻结集的任务文本。"""
    rows = []
    d = json.loads((ROOT / "labels.json").read_text(encoding="utf-8"))
    for x in d["tasks"]:
        rows.append(("labels#{}".format(x["id"]), x["task"]))
    for v in ["frozen_test.json"] + [
        "frozen_test_v{}.json".format(i) for i in range(2, 12)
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
    print("历史句库: {} 条（labels 74 + v1-v11 550）".format(len(hist)))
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
    print("相似度最高 TOP 14:")
    for r, tid, task, src in worst[:14]:
        flag = "  <== 超标" if r >= 0.82 else ""
        print("  {} {:.3f} | {}{}".format(tid, r, task, flag))
        if r >= 0.82:
            print("          撞: {}".format(src))

    # 训练集 8 条搁置样本 + v11 搁置探针专项核对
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
        if t[0] in ("L21", "L22", "L23", "L24", "L25", "L26", "L27", "L28")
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
            "name": "frozen_test_v12",
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(tasks),
            "daily": sum(1 for t in tasks if t["label"] == 1),
            "complex": sum(1 for t in tasks if t["label"] == 3),
            "role": "v11 三条失败项改词表(code+=各类/plan+=跟客户/GUARD+=归类)并重训后的全新纯泛化集：v11 已用于诊断触发改词表、失去纯泛化地位，本集排除 v11 已用条目与高相似句、场景全新；只测一次基线，不据其结果改模型。",
            "rule": "Once written, this file is LOCKED. Training, threshold calibration, guard tuning and dictionary editing MUST NOT read it. Only evaluate_frozen.py and compare_eval.py read it.",
            "blind_labels": "本机 16GB 显存无法稳定运行 27B 双标；有 ≥24GB 显存机器可用 BLIND_MODEL 环境变量补做。",
            "covers": [
                "通用日常（L01-L20）：全新场景，避开 v1-v11 高频模板",
                "搁置日常（L21-L28）：全新对象（保修卡/快递单/停车券/生日贺卡/读书笔记/相册/体检表/倒装），排除训练集 id69-76 与 v11 K21-K28",
                "A 统计各类（L29-L30）：覆盖 K33 修复类型（code 域「各类」）",
                "B 跟客户话术（L31-L32）：覆盖 K44 修复类型（plan 域「跟客户」）",
                "C 归类护栏放行（L33）：覆盖 K38 修复类型（GUARD_ACTION_EXTRA「归类」）",
                "D 其他跨域（L34-L50）：全新场景通用校验+检索+规划，含先收着但逐项核的负向断言",
            ],
            "similarity_check": "与 labels(74) + v1-v11(550) 共 624 句零重复，字符最高相似度 < 0.82（difflib.SequenceMatcher）；训练集 8 条搁置样本专项核对无高相似句",
            "baseline_diagnosis_source": "v11 基线 47/50=94% 诊断（K33/K44 裸分不足、K38 护栏误伤）+ 补词在 v1-v10 的历史 label=3 支撑 + labels.json 74 条训练数据",
        },
        "tasks": tasks,
    }
    path = ROOT / "frozen_test_v12.json"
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
