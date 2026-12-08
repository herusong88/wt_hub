# id18 同类漂移修复方案（两条探针）

## 1. 问题定义

`drift_report.py` 中保留了两条已删除样本 id18 的同类句作为历史探针：

| 探针 | 任务文本 | 修复前 score | 修复前阈值 | 裸模型 raw_n | 护栏后 final_n |
| --- | --- | ---: | ---: | ---: | ---: |
| P1 | 帮我总结一句话：这个方案下周再讨论。 | 0.688 | 0.210 | 3 | 1 |
| P2 | 总结一下这个方案。 | 0.236 | 0.210 | 3 | 1 |

现状：两条都靠 `guard_reason()` 一票否决才降为单块。最终判定正确，但**裸模型本身仍然误判为组合**，漂移被护栏掩盖。用户要求：“id18 这类漂移先单独拎出来，别被护栏挡住。”

修复目标：

1. 两条探针的 `raw_predict_n()` 都必须为 1，不再依赖护栏改判。
2. 护栏可以保留，但不再承担掩盖这两条漂移的角色。
3. 真实组合任务（尤其 id54「查询资料、核对数据并输出总结。」）不能误伤。
4. 不改标签集、不恢复 id18/20、不重训权重；阈值在漂移补丁阶段不动，后续按第 11 节单独上调。

---

## 2. 根因分析

两条探针命中了相同的特征组合：

- `总结` 命中 `general` 域，同时在 `ACTION_VERBS` 里记 1 个动作；
- `方案` 命中 `plan` 域，但它在这里是**被处理的对象/主题名词**，不是规划动作；
- 于是 `domains=2`（general + plan）、`cross_domain=1`、`actions=1`，再叠加子句数与长度，模型分数被抬到阈值之上。

也就是说，模型把“总结这个方案”误读成了“总结 + 规划”的跨域组合。这是一个**特征语义问题**，不是权重大小问题，也不是阈值校准问题。

---

## 3. 候选方案评估

| 方案 | 做法 | 验证结果 | 结论 |
| --- | --- | --- | --- |
| A. 加标注重训 | 把两条探针作为 label=1 新样本加入训练集后重训 | P1 仅从 0.688 降到 0.284，仍高于阈值 0.210，raw_n 仍为 3 | 不充分 |
| B. 抬高阈值 | 把阈值抬到 0.688 以上 | 当前最低组合分是 id33 的 0.784，余量仅 0.096；且需改校准逻辑，易误伤 | 风险高 |
| C. 主题名词抑制（特征层） | 在 `extract_features()` 中识别“概括/改写类意图 + 主题名词”，把该类名词从专门域中剔除 | 干跑：P1 0.688→0.187，P2 0.236→0.031，raw_n 均为 1；全部评测仍 100% | **推荐** |

方案 C 直接修正特征语义，权重和阈值都不用动，副作用最小。

---

## 4. 推荐方案：主题名词抑制

### 4.1 规则

在 `difficulty.py` 的 `extract_features()` 中，计算完 `domains / steps / actions` 后、计算 `verbs / cross_domain` 前插入一段抑制逻辑：

- 若任务中出现**概括/改写类意图**（总结、概括、改写、润色、翻译、写一句话、写一条、缩写）；
- 且没有多步骤（`steps < 2`）；
- 且没有多动作编排（`actions < 2`）；
- 且某个专门域只由**纯主题名词**（当前为 `方案 / 清单 / 资料`）命中；
- 则从 `domains` 中移除该专门域。

这样 `总结 + 方案` 就只保留 `general` 一个域，`cross_domain` 归 0，分数自然回落。

### 4.2 代码改动（待应用）

文件：`lego_slm/difficulty.py`

新增两个模块级常量（可放在 `ACTION_VERBS` 后面）：

```python
GENERAL_INTENT_RE = re.compile(r"总结|概括|改写|润色|翻译|写一句话|写一条|缩写")
TOPIC_ONLY_NOUNS = {"方案", "清单", "资料"}
```

在 `extract_features()` 中插入抑制块：

```python
def extract_features(task: str) -> List[float]:
    text = task.strip()
    domains = [name for name, pat in DOMAIN_PATTERNS.items() if re.search(pat, text, re.I)]
    steps = sum(text.count(m) for m in STEP_MARKERS)
    clauses = len(CLAUSE_RE.findall(text))
    actions = sum(1 for v in ACTION_VERBS if v in text)

    # 主题名词抑制：概括/改写类任务里，"方案/清单/资料"常是被处理的对象，
    # 不是独立技能域。仅在无多步骤、无多动作编排时生效，避免误伤真组合。
    if GENERAL_INTENT_RE.search(text) and steps < 2 and actions < 2:
        for name in SPECIAL_DOMAINS:
            words = set(re.findall(DOMAIN_PATTERNS[name], text))
            if words and words <= TOPIC_ONLY_NOUNS and name in domains:
                domains.remove(name)

    verbs = len(set(domains))
    return [
        math.log1p(len(text)) / 5.0,
        float(verbs),
        float(steps),
        float(clauses),
        1.0 if "code" in domains else 0.0,
        1.0 if "verify" in domains else 0.0,
        1.0 if "retrieve" in domains else 0.0,
        1.0 if "plan" in domains else 0.0,
        float(len(domains) >= 2),
        float(actions),
    ]
```

说明：`SPECIAL_DOMAINS` 在模块下方定义，函数调用时已加载，无需调整定义顺序。

### 4.3 不改的内容

- `labels.json` 不动，不恢复 id18/20；
- `DOMAIN_PATTERNS` 词典不动（上一步刚补过 `核对|比对|校对`）；
- `guard_reason()` 保留，仍作为冗余防线；
- 权重、`bias` 不动；`threshold=0.210` 在漂移补丁阶段不动，后续按第 11 节调整。

---

## 5. 干跑验证结果（已模拟确认）

在应用改动前，用打补丁方式跑过完整验证：

| 检查项 | 结果 |
| --- | --- |
| P1 分数 | 0.688 → **0.187**，raw_n 3 → **1** |
| P2 分数 | 0.236 → **0.031**，raw_n 3 → **1** |
| 数据集一致性 | 66/66 通过 |
| `test_regression.py` 边界案例 | 15/15 通过 |
| 独立测试集 | 16/16 通过，日常误触发 0 |
| 外部真实基准 | 6/6 通过，日常误触发 0 |
| id54「查询资料、核对数据并输出总结。」 | 0.955，n=3，未误伤 |
| id54 改写「查资料、核对数据并输出总结。」 | 0.953 → 0.843，n=3，未误伤 |
| id33「检索并总结最近的行业报告。」 | n=3，未误伤 |
| `drift_report.py` 预期 | 探针 5 条仍全部护栏介入，但“掩盖漂移”从 2 条降为 **0 条** |

注意：护栏仍会对这两条触发（理由仍是「方案」单词弱命中），但 `raw_n` 已经是 1，所以 `drift_report.py` 会把它们显示为“裸判正确”，而不是“漂移被挡”。

---

## 6. 建议补一条回归断言

文件：`lego_slm/test_regression.py`

在 `check_intervention_api()` 之后新增一个针对裸模型的检查，防止以后重训又把漂移藏回护栏后面：

```python
DRIFT_PROBES = (
    "帮我总结一句话：这个方案下周再讨论。",
    "总结一下这个方案。",
)

def check_drift_probes() -> int:
    """id18 同类漂移必须裸判单块，不许靠护栏兜底。"""
    bad = 0
    for task in DRIFT_PROBES:
        info = MODEL.intervene(task)
        ok = info["raw_n"] == 1 and info["final_n"] == 1
        bad += not ok
        print("  [{}] raw={} final={} score={:.3f} | {}".format(
            "PASS" if ok else "FAIL", info["raw_n"], info["final_n"],
            info["score"], task
        ))
    return bad
```

并在 `main()` 中把 `check_drift_probes()` 计入 `total_fail`。

---

## 7. 实施与验收步骤

1. 备份 `difficulty.py` 到 `_backup_pre_topic_suppress/`。
2. 按第 4.2 节应用特征层补丁。
3. 按第 6 节增强回归断言。
4. 运行验收：

   ```bash
   python -m lego_slm.test_regression
   python -m lego_slm.drift_report
   ```

5. 验收标准：
   - 回归测试全部通过；
   - `drift_report.py` 的“历史探针掩盖漂移”为 0 条；
   - 两条探针显示 `裸判正确`，分数低于当时的阈值 0.210（后上调至 0.467，见第 11 节）。

说明：由于训练集里没有这两条探针，补丁不会改变训练样本特征，权重和阈值理论上保持不变；可选跑一次 `python -m lego_slm.train_router` 验证可复现性。

---

## 8. 回滚与风险边界

- **回滚**：恢复 `_backup_pre_topic_suppress/difficulty.py` 即可；标签、模型文件、词典均未改动。
- **风险边界**：
  - 抑制仅在“概括/改写意图 + 无多步骤 + 无多动作 + 唯一主题名词命中”时生效；
  - `查询资料、核对数据并输出总结` 这类任务中，`核对` 仍保留 verify 域，`查询` 也保留 retrieve 域，不会退化；
  - 若以后要扩充 `TOPIC_ONLY_NOUNS`，必须重跑 `test_regression.py` 与 `drift_report.py`。

---

## 9. 结论

推荐采用**方案 C：特征层主题名词抑制**。它是目前唯一能在不改标签、不改阈值、不重训权重的前提下，让两条 id18 同类漂移的裸模型判定直接回到单块，且对现有 66 条标注集、16 条独立测试、6 条外部基准和 15 条边界回归全部零误伤的修复方式。

---

## 10. 实施记录（2026-12-06）

已按第 7 节完成应用与验收：

- **备份**：`lego_slm/_backup_pre_topic_suppress/`，含 `difficulty.py`、`test_regression.py`、`drift_report.py`、`ANNOTATION_RECORD.md`。
- **应用**：
  - `difficulty.py` 增加 `GENERAL_INTENT_RE` / `TOPIC_ONLY_NOUNS` 与主题名词抑制块；
  - `test_regression.py` 修正审计接口为自洽校验，并新增 2 条漂移探针裸判断言；
  - `drift_report.py` 与 `ANNOTATION_RECORD.md` 更新漂移结论表述。
- **验收**：
  - `python -m lego_slm.test_regression`：15/15 边界案例、66/66 数据集一致性、2/2 漂移探针全部通过；
  - `python -m lego_slm.drift_report`：历史探针掩盖漂移 **0 条**，两条探针裸判单块，分数 **0.187 / 0.031**（当时阈值 0.210）。
- **未改动**：标签集、词典、权重；阈值当时仍为 0.210，后按第 11 节上调。

补丁已应用并验收通过。

---

## 11. 阈值同步调整（2026-12-06）

用户随后要求把阈值 0.210 一起调整。做法不是手改数字，而是修正校准器的取点逻辑，确保重训后保持：

- **问题**：`calibrate_threshold()` 在零损失区间内取最左端。当前验证集零损失区间为 **0.210–0.725**，取左端使日常侧余量只有约 0.02（探针 0.187 距阈值 0.210），余量几乎全压在复杂类一侧。
- **修复**：收集所有最小损失候选，改取区间中点：`(0.210 + 0.725) / 2 = 0.4675`，日常误触发 x2 重罚保持不变。
- **持久化**：改动在 `difficulty.py` 的 `calibrate_threshold()` 与 `threshold_note` 中；重跑 `python -m lego_slm.train_router` 会自动得到新阈值，无需手改 `difficulty_model.json`。
- **备份**：`lego_slm/_backup_pre_threshold_mid/`。
- **验收**：
  - `train_router`：train 38/38、val 12/12、test 16/16、external 6/6 全部 100%，日常误触发 0。
  - `test_regression`：15/15 边界 + 66/66 数据集 + 2/2 漂移探针全部通过。
  - `drift_report`：阈值显示 **0.467**，掩盖漂移仍为 0 条；最高日常样本 0.187、最低复杂样本 0.784，双侧余量约 0.28 / 0.32。
- **未改动**：标签集、词典、权重；仅阈值与校准逻辑变化。

---

## 12. 重训阈值漂移护栏（2026-12-06）

用户追问“重训后阈值会不会自动漂移”。结论：**会重新计算，但不会无声漂移**。已加三层防护：

1. **重训时硬拦截**（`train_router.py`）
   - 校准后先检查双侧余量：日常侧 = 阈值 − 最高日常（含 2 条漂移探针），复杂侧 = 最低复杂 − 阈值。
   - 任一侧 < **0.10**，打印原因并 `SystemExit(1)`，**不保存模型**。
   - 相邻两次重训阈值变动 > **0.10** 时，除拒绝保存外**自动回滚** `difficulty_model.json` 至上一版，随后 `SystemExit(1)`。
   - 当前实测：最高日常 0.187、最低复杂 0.784、阈值 0.467，余量 0.281 / 0.317，变动 0.000，PASS；模拟抬升 0.200 时回滚成功，模型文件逐字节一致。

2. **回归测试常驻检查**（`test_regression.py`）
   - 新增 `check_threshold_margin()`，每次跑回归都断言双侧余量 ≥ 0.10，并计入总失败数。

3. **漂移报告可视化**（`drift_report.py`）
   - 第 3 节新增“最高日常 / 最低复杂”与两侧余量，人工一眼可见阈值是否逼近任一侧。

备份：`lego_slm/_backup_pre_threshold_guard/`。重跑 `train_router` + `test_regression` + `drift_report` 全部通过，模型文件未变。

完整规则已单独整理为 `lego_slm/THRESHOLD_GUARD_RULES.md`，包含阈值推导、余量定义、硬拦截条件、变更流程与验收快照。
