# `guard_actions` 为空说明（诊断字段口径）

适用对象：`lego_slm` 难度路由器（`difficulty.py`）与 v10 基线产物 `frozen_v10_baseline.json` 中的三个诊断字段 `guard_actions` / `feature_actions` / `guard_reason`。

本文件记录一个容易被误读的现象：**M13、M14 被搁置护栏成功拦下，`guard_reason` 有值，但 `guard_actions` 是空数组 `[]`**。结论先行——这是符合预期的，不是 bug，也不代表护栏没介入。原因是要区分两个字段的来源，以及 `guard_reason` 的两条独立路径。

---

## 1. 一句话结论

`guard_actions` 只记录"句子命中了护栏专用编排动词表 `GUARD_ACTION_EXTRA` 里的哪些词"；M13/M14 走的是**搁置护栏的正则模式匹配**，这条路径压根不查 `GUARD_ACTION_EXTRA`，所以 `guard_actions` 必然为空——而"编排动词命中为空"恰恰是搁置护栏成立的证据之一。

---

## 2. 三个字段的来源与区别（核心）

| 字段 | 来源 | 词表 / 判据 | 是否进入模型分数 | 含义 |
| --- | --- | --- | --- | --- |
| `feature_actions` | `extract_features()`（`difficulty.py` 第 185 行） | `ACTION_VERBS` | **是**（第 9 维 `actions`） | 命中了主编排动词表的词 |
| `guard_actions` | 诊断记录 | `GUARD_ACTION_EXTRA`（第 125–154 行，护栏专用） | **否** | 命中了护栏补充编排动词表的词 |
| `guard_reason` | `guard_reason()`（第 230–255 行） | 三条护栏路径（见第 3 节） | **否**（决定 `final` 是否覆盖 `raw`） | 护栏是否介入及理由；空串表示不介入 |

关键点：**`guard_actions` 是诊断字段，只反映某张词表的命中情况；`guard_reason` 才是"护栏有没有介入"的判定**。两者不是一回事，也不要求同步有值。

> 说明：当前代码库里没有任何 `.py` 脚本生成 `guard_actions` 字段（grep 全库无结果），它是早期诊断脚本产出、随基线 JSON 一起冻结的历史字段。因此本文件记录的是它**既定的口径**（= `GUARD_ACTION_EXTRA` 命中词），而不是某个现存脚本的输出逻辑。

---

## 3. `guard_reason` 的两条护栏路径

`guard_reason()` 按顺序检查，命中即返回（第 233–255 行）：

1. **提醒类护栏** `REMIND_DAILY_RE`（第 233–234 行）—— 正则，不查词表；
2. **搁置类护栏** `HOLD_OFF_DAILY_RE`（第 235–236 行）—— 正则三段匹配，不查 `GUARD_ACTION_EXTRA`；
3. **通用弱命中护栏**（第 237–255 行）—— 唯一专门域由单个非动作词弱命中且无编排支撑；**只有这条路径会查 `GUARD_ACTION_EXTRA`**（第 252 行 `actions += sum(1 for v in GUARD_ACTION_EXTRA if v in text)`）。

因此：

- 走第 1、2 条正则路径被拦下的句子，`guard_actions` **必然为空**（它们不看这张表）；
- 走第 3 条通用路径的句子，`guard_actions` 才可能有值。

---

## 4. 为什么 M13 / M14 的 `guard_actions` 为空

两条都被**第 2 条搁置护栏**拦下，理由是"搁置类日常意图（先搁着再议，无执行编排）"。该护栏靠正则三段——搁置动词 + 再议词 + 负向断言排除真执行动词——完全不查 `GUARD_ACTION_EXTRA`，所以 `guard_actions=[]`。

实测（当前线模型，md5 `21df935e4e96`、阈值 0.465，与 v10 基线一致）：

| 条目 | 任务 | `guard_reason` | `ACTION_VERBS` 命中 → `feature_actions` | `GUARD_ACTION_EXTRA` 命中 → `guard_actions` | raw → final |
| --- | --- | --- | --- | --- | --- |
| M13 | 那本合同先搁着，回头再谈。 | 搁置类日常意图 | 无 → `[]` | 无 → `[]` | 3 → **1** |
| M14 | 会议记录我先收着，改天再整理。 | 搁置类日常意图 | 整理 → `['整理']` | 无 → `[]` | 3 → **1** |

- **M14 的"整理"只进 `feature_actions`**：它在 `ACTION_VERBS`（进分数）里，不在 `GUARD_ACTION_EXTRA`（护栏专用表）里，所以出现在 `feature_actions` 却没进 `guard_actions`。
- **空恰恰是自洽的**：搁置护栏的触发条件之一就是"无执行编排"（负向先行断言排除查/核/找/统计等）；编排动词命中为空正是该条件成立的证据，不是缺陷。

---

## 5. 对照组：M33 有 `guard_actions` 但 `guard_reason` 为空

| 条目 | 任务 | `guard_reason` | `feature_actions` | `guard_actions` | raw → final |
| --- | --- | --- | --- | --- | --- |
| M33 | 这周收到的投诉信先按主题归类，统计每类的数量，再出一份处理办法。 | 空（不介入） | `['统计']` | `['出一份', '统计']` | 3 → 3 |

M33 命中了 `GUARD_ACTION_EXTRA` 的"出一份""统计"，所以 `guard_actions` 有值；但它是复杂句、裸判本来就对，通用弱命中护栏检查到 `steps>=2` 或 `actions>=2` 就放行（第 253–254 行），`guard_reason` 为空。

这一组对照把两个字段的独立性讲清楚了：

- **`guard_actions` 有值 ≠ 护栏介入**（M33：有值、`guard_reason` 空）；
- **`guard_actions` 为空 ≠ 护栏没介入**（M13/M14：空、`guard_reason` 有值且已翻判）。

---

## 6. 常见误读澄清

| 误读 | 正解 |
| --- | --- |
| "`guard_actions` 为空说明搁置护栏没生效" | 错。生效与否看 `guard_reason`；M13/M14 的 `final` 由 3 翻成 1 就是护栏生效的证据。 |
| "`guard_actions` 为空是数据缺失/bug" | 错。它是既定口径（= `GUARD_ACTION_EXTRA` 命中词），搁置路径不查该表，空是正确结果。 |
| "M14 有动作词却没进 `guard_actions`，是漏记" | 错。"整理"属 `ACTION_VERBS`，记在 `feature_actions`；两表用途不同，互不重复记录。 |
| "要给 M13/M14 补上 `guard_actions`" | 不应补。改动该字段会破坏冻结产物与诊断口径；如需体现搁置语义，看 `guard_reason` 即可。 |

---

## 7. 核对命令（只读）

```bash
cd I:/WorkBuddy存储/spaces/2026_12_05_14-17-48
python - <<'PY'
import json, sys
sys.path.insert(0, ".")
from lego_slm import difficulty as D
d = json.load(open("lego_slm/frozen_v10_baseline.json", encoding="utf-8"))
its = {i["id"]: i for i in d["items"]}
for tid in ("M13", "M14", "M33"):
    it = its[tid]; t = it["task"]
    print(tid, "reason=", repr(D.guard_reason(t)),
          "| ACTION_VERBS=", [v for v in D.ACTION_VERBS if v in t],
          "| GUARD_ACTION_EXTRA=", [v for v in D.GUARD_ACTION_EXTRA if v in t],
          "| json guard_actions=", it["guard_actions"])
PY
```

预期：M13/M14 的 `reason` 为搁置类、`GUARD_ACTION_EXTRA` 命中为空；M33 的 `reason` 为空、`GUARD_ACTION_EXTRA` 命中 `['出一份', '统计']`。

---

## 8. 相关文件

| 文件 | 用途 |
| --- | --- |
| `lego_slm/difficulty.py` | `ACTION_VERBS`（约 100–111 行）、`GUARD_ACTION_EXTRA`（125–154 行）、`guard_reason()`（230–255 行）、`extract_features()`（179–206 行） |
| `lego_slm/HOLD_OFF_GUARD_RULES.md` | 搁置护栏规则原文与改动流程（本文件第 4 节所涉路径） |
| `lego_slm/frozen_v10_baseline.json` | v10 基线，M13/M14（空 `guard_actions`）与 M33（非空）为对照样本 |
| `lego_slm/FROZEN_TEST_REPORT.md` | 冻结集口径与 v10 章节 |

---

*创建于 2026-12-08。字段口径以 `difficulty.py` 词表与 `guard_reason()` 为准；本文件用于核对，不作为改动依据。*
