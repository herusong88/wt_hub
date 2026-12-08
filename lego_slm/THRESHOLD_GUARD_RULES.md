# 难度路由阈值与余量规则

适用对象：`lego_slm` 难度路由器（`difficulty.py` / `train_router.py` / `difficulty_model.json`）。

本文件定义阈值的计算方式、安全余量的判定标准，以及重训时的硬拦截规则。规则以代码为准，本文档用于复核和交接。

---

## 1. 当前状态

| 项目 | 当前值 |
| --- | ---: |
| 模型阈值 | **0.4675**（显示为 0.467） |
| 阈值来源 | 验证集零损失区间 **0.210–0.725** 的中点 |
| 最高日常分数 | 0.187（含 2 条 id18 漂移探针） |
| 最低复杂分数 | 0.784（id33「检索并总结最近的行业报告。」） |
| 日常侧余量 | **0.281** |
| 复杂侧余量 | **0.317** |
| 相邻重训阈值变动 | 0.000 |
| 护栏掩盖漂移 | 0 条 |

定时触发已配置：每天 09:00 运行 `train_router` 与 `test_regression`，由代码层执行阈值变动自动回滚；保护主要仍由硬拦截和回归测试承担。

---

## 2. 阈值计算规则

### 2.1 数据与划分

- 标注集 `labels.json`：66 条，label1=28、label3=38。
- 分层划分（随机种子 7）：train 38 / val 12 / test 16。
- 外部真实基准：6 条，仅作外部验证，不参与训练和阈值校准。
- 阈值只用 **val 12 条**校准，test 与外部基准不参与。

### 2.2 校准目标

`difficulty.py` 的 `calibrate_threshold()`：

- 候选阈值：0.20 到 0.80，步长 0.005。
- 损失定义：
  - 日常任务（label=1）：`2 * max(0, score - threshold + 0.15)` ——误触发按 2 倍重罚；
  - 复杂任务（label=3）：`max(0, threshold - score + 0.15)`。
- 取所有**最小损失**候选，阈值取该区间中点：`(min(optimal) + max(optimal)) / 2`。

中点取值的理由：原实现取零损失区间最左端，余量几乎全压在复杂类一侧；取中点可在代价已平衡的前提下同时最大化日常/复杂两侧的安全边际。

### 2.3 当前推导

验证集零损失区间为 0.210–0.725，因此：

```
threshold = (0.210 + 0.725) / 2 = 0.4675
```

---

## 3. 安全余量定义

```
daily_max     = max(score(t) for label=1 in labels) 与 2 条漂移探针分数的最大值
complex_min   = min(score(t) for label=3 in labels)
daily_margin  = threshold - daily_max
complex_margin = complex_min - threshold
threshold_shift = |new_threshold - previous_threshold|
```

两条漂移探针：

- `帮我总结一句话：这个方案下周再讨论。`
- `总结一下这个方案。`

当前代入：

```
daily_max  = 0.187
complex_min = 0.784
threshold  = 0.4675
daily_margin  = 0.4675 - 0.187 = 0.2805
complex_margin = 0.784 - 0.4675 = 0.3165
```

---

## 4. 硬规则

### 4.1 重训时硬拦截（`train_router.py`）

| 规则 | 条件 | 不满足时 |
| --- | --- | --- |
| 日常侧余量 | `daily_margin >= 0.10` | 拒绝保存模型 |
| 复杂侧余量 | `complex_margin >= 0.10` | 拒绝保存模型 |
| 阈值变动 | `threshold_shift <= 0.10` | 拒绝保存，并自动回滚 `difficulty_model.json` 至上一版 |
| 阈值变动提醒上限 | `threshold_shift <= 0.200` | 超过时在护栏输出中打印 `[提醒]`，要求立即人工复核（仍执行回滚） |

相关常量：

```python
MARGIN_FLOOR = 0.10
MAX_THRESHOLD_SHIFT = 0.10
ALERT_THRESHOLD_SHIFT = 0.200
```

拦截时 `train_router.py` 打印每条不满足的规则并 `SystemExit(1)`：

- 双侧余量不足：不写入新模型，`difficulty_model.json` 保持上一版。
- 阈值变动 > 0.10：**自动回滚**——用重训前读取的 `difficulty_model.json` 原始字节写回，并打印“已自动回滚至上一版（阈值 X.XXX）”，随后 `SystemExit(1)`。
- 阈值变动 > 0.200：在回滚基础上额外打印 `[提醒] 阈值变动 X.XXX 已超过上限 0.200，请立即人工复核！`；0.10–0.200 之间只回滚、不触发该提醒。
- 首次训练没有上一版模型时：只阻止写入，并提示无上一版可回滚。

### 4.2 回归测试常驻断言（`test_regression.py`）

- `check_threshold_margin()` 每次回归都检查 `daily_margin >= 0.10` 且 `complex_margin >= 0.10`。
- 两条漂移探针必须 `raw_n == 1` 且 `final_n == 1`，不允许靠护栏兜底。
- 数据集 66 条预测必须与人工标签一致。

### 4.3 漂移报告可视化（`drift_report.py`）

报告第 3 节固定输出：

- 最高日常 / 最低复杂
- 日常侧余量
- 复杂侧余量
- 护栏掩盖漂移条数（必须为 0）

### 4.4 自动回滚验证（2026-12-06）

模拟把校准阈值抬高 0.200，实测输出：

```text
当前阈值 0.667 | 日常余量 0.481 | 复杂余量 0.117
上次阈值 0.467 | 变动 0.200

[阈值护栏] 未通过，模型未保存：
  - 阈值相对上次变动 0.200 > 0.10，需人工复核
  - 已自动回滚 difficulty_model.json 至上一版（阈值 0.467）
SystemExit code: 1
model byte-identical: True
md5 before/after: 56b6f50c7ff94a0b1ab04836e3b02392 56b6f50c7ff94a0b1ab04836e3b02392
```

回滚后模型文件与重训前逐字节一致；正常重训仍 PASS。

---

## 5. 生效位置清单

| 文件 | 作用 |
| --- | --- |
| `difficulty.py` | `calibrate_threshold()` 取零损失区间中点；`threshold_note` 记录算法 |
| `difficulty_model.json` | 保存阈值 0.4675 与算法说明 |
| `train_router.py` | `check_threshold_safety()` 硬拦截；阈值变动 >0.10 时自动回滚模型，>0.200 时额外打印提醒；常量 `MARGIN_FLOOR` / `MAX_THRESHOLD_SHIFT` / `ALERT_THRESHOLD_SHIFT` / `EXTRA_DAILY_PROBES` |
| `test_regression.py` | `check_threshold_margin()`、`DRIFT_PROBES`、数据集一致性 |
| `drift_report.py` | 输出分数极值、双侧余量与漂移条数 |
| `ANNOTATION_RECORD.md` | 标注记录中的阈值与回归说明 |
| `ID18_DRIFT_FIX_PLAN.md` | 漂移修复、阈值调整与护栏实施记录 |

---

## 6. 变更流程

1. 任何标注、词典或特征改动前，先备份相关文件。
2. 运行 `python -m lego_slm.train_router`。
3. 查看“阈值护栏”输出：
   - **PASS**：模型自动保存，继续运行回归和漂移报告；
   - **FAIL**：模型不保存；若为阈值变动过大，模型已自动回滚至上一版。
4. 失败处理：
   - 日常侧余量不足：检查日常任务分数是否上移，通常是新特征/词典把主题名词误当技能域；
   - 复杂侧余量不足：检查复杂任务分数是否下移，通常是词典或特征漏掉真实跨域信号；
   - 阈值变动过大：模型已自动回滚，检查验证集划分或标注分布是否改变，必要时人工复核后再决定是否调整规则常量。
5. 不要手改 `difficulty_model.json` 里的阈值；阈值必须由校准逻辑生成。
6. 复核通过后运行：

   ```bash
   python -m lego_slm.test_regression
   python -m lego_slm.drift_report
   ```

7. 将新阈值、余量和变更原因记录回本文档与 `ANNOTATION_RECORD.md`。

---

## 7. 当前验收快照（2026-12-06）

```text
阈值护栏: 最高日常 0.187 | 最低复杂 0.784
当前阈值 0.467 | 日常余量 0.281 | 复杂余量 0.317
上次阈值 0.467 | 变动 0.000
结果: PASS
```

- `train_router`：train 38/38、val 12/12、test 16/16、external 6/6，日常误触发 0。
- `test_regression`：15/15 边界案例、66/66 数据集一致性、2/2 漂移探针、阈值余量 PASS。
- `drift_report`：阈值 0.467，掩盖漂移 0 条。
- 回滚复验（12:14）：人为把校准阈值抬高 0.200，`train_router` 输出“已自动回滚”，退出码 1，模型文件 md5 前后均为 `56b6f50c7ff94a0b1ab04836e3b02392`、逐字节一致；随后正常重训与全套检查仍 PASS。
- 提醒上限复验（12:16）：变动 +0.150 → 回滚、`[提醒]` 不触发；变动 +0.250 → 回滚并打印 `[提醒] 阈值变动 0.250 已超过上限 0.200，请立即人工复核！`，两次模型均逐字节还原；正常重训变动 0.000、无提醒，全套检查 PASS。

备份位置：

- `_backup_pre_threshold_mid/` —— 阈值中点校准改动前。
- `_backup_pre_threshold_guard/` —— 阈值护栏改动前。

---

## 8. 已知边界

- 余量是基于当前 66 条标注集和 6 条外部基准的经验值，样本分布变化时需要重新评估。
- 阈值会随验证集重新计算；在数据变化下允许移动，但必须落在护栏允许的范围内。
- 本规则只保证“不静默漂移”，不替代人工复核新标注的合理性。
- 已配置每日 09:00 自动化 `阈值变动自动回滚检查`（ID `43272c54-e63a-426a-a537-ddbcb51107c8`），到点运行 `train_router` + `test_regression`；此前实测本环境调度器不保证真正触发，故仍以代码层硬拦截为准。
- 需要即时检查时手动运行 `test_regression` 与 `drift_report`。
