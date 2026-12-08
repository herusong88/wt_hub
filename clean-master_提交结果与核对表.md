# clean-master 提交结果与核对表

- **生成时间**：2026-12-08 21:46 GMT+8
- **仓库**：`I:/WorkBuddy存储/spaces/2026_12_05_14-17-48`
- **当前状态**：checkout 在 `master`，工作区干净；**远程未配置，尚未推送**
- **文档用途**：记录 `clean-master` 三笔提交的产物、与 master 的差异、以及可复核的验证项

> **修订记录（2026-12-08 21:50）**：本文生成后，`master` 新增一笔文档提交 `da01499`（即本文与工作日志），提交数由 28 → **29**、文件数由 214 → **215**、HEAD 由 `02b4a6d` → **`da01499`**。`clean-master` 本身未变，仍是 3 笔提交、113 文件。第 4 节净差异按生成时 master 口径保留原值；当前口径重算另见独立文件《净差异口径说明.md》。

---

## 1. 结论摘要

1. `clean-master` 是一个 **orphan 分支（无父提交）**，共 **3 个提交、113 个文件**。
2. 其中 root commit `b59b8d4` 纳入的 113 个文件与 `master` 对应文件 **逐字节一致**（完整 40 位 blob hash 校验）。
3. 后续两笔提交只改了 2 个文件：`.gitignore`（+4 行）和工作日志（+2/−1）。因此最终 `clean-master` 树中是 **111 个文件与 master 一致 + 2 个预期修改**。
4. 相对生成时的 `master`（`02b4a6d`），净差异为 **103 个文件变更：删除 101 个备份快照（−15981 行）、修改 2 个文件（+6 行）**；按当前 master 重算为 104 个文件变更（另见独立文件《净差异口径说明.md》）。
5. `master` 的 28 笔历史提交与 214 个文件全部保留、`.gitignore` 未被污染；本文生成后又新增一笔文档提交 `da01499`，HEAD 现为 `da01499`，共 **29 个提交、215 个文件**。
6. 两分支的 `pre-commit run --all-files` **均 Passed**（退出码 0）。
7. **唯一待办**：配置远程仓库地址并确认远端分支映射，然后推送。

---

## 2. 提交清单

| 提交 | 时间（GMT+8） | 主题 | 文件数 | 行数变化 |
|---|---|---|---|---|
| `b804a0a` | 2026-12-08 20:31:35 | docs: 工作日志补记干净分支准备 | 1（M） | +2 / −1 |
| `cb0dfa6` | 2026-12-08 20:31:01 | chore: clean-master 忽略备份快照目录 | 1（M） | +4 / −0 |
| `b59b8d4` | 2026-12-08 20:30:34 | chore: 建立仅含必要文件的干净初始提交（排除备份目录） | 113（A） | +36966 / −0 |

- `b59b8d4` 为 root commit：`git rev-list --parents -n 1 b59b8d4` 只输出自身 hash，**无父提交**。
- `git rev-list --count clean-master` = **3**；`git ls-tree -r --name-only clean-master | wc -l` = **113**。

---

## 3. 各提交改动明细

### 3.1 `b59b8d4` — 初始提交（113 个文件，全部新增）

文件构成：

| 类别 | 数量 | 内容 |
|---|---|---|
| 根目录配置 | 4 | `.github/workflows/ci.yml`、`.gitignore`、`.gitlab-ci.yml`、`.pre-commit-config.yaml` |
| 工作日志 | 5 | `.workbuddy/memory/2026-12-05.md` ~ `2026-12-08.md`、`automations/b931a54f-…/memory.md` |
| 根目录结果与核对表 | 8 | `benchmark_results.json`、`compare_results.json`、`compare_results_v2.json`、`compare_answers_v2.json`、`fusion_results.json`、`v10基线原始数据核对表.html`、两份三方盲评 HTML |
| lego_slm 文档 | 18 | `ANNOTATION_RECORD.md`、`CI_RULES.md`、`FROZEN_TEST_REPORT.md`、`HOLD_OFF_TRAIN_PLAN.md`、`M13_M14_HIT_TRACE.md`、`V9_ZERO_HISTORY_AUDIT_REPORT.md` 等 |
| lego_slm 核心代码 | 34 | `__init__.py`、`difficulty.py`、`ci_check.py`、`compare_eval.py`、`drift_report.py`、`train_router.py`、`build_frozen_test.py` 及 `build_frozen_test_v2.py`~`v12.py` 等 |
| 配置/词表模型 | 3 | `difficulty_model.json`、`labels.json`、`model_registry.json` |
| 冻结集与盲评 | 14 | `frozen_blind.json`、`frozen_blind_v2.json`、`frozen_test.json` 及 `frozen_test_v2.json`~`v12.json` |
| 基线/结果/诊断 JSON | 25 | `frozen_v2_baseline.json`~`frozen_v12_baseline.json`、各 improved/result JSON、`v8_patch_*`、`v9_diag_result.json`、`y28_baseline.json` 等 |
| 其他 | 2 | `lego_slm/.题目难度预评估记录.ref/build.py`、`lego_slm/题目难度预评估记录.xlsx` |

完整文件清单见 **附录 A**。

### 3.2 `cb0dfa6` — 修改 `.gitignore`

```diff
 # 本地交付压缩包（不随仓库同步）
 workbuddy_assets_backup_*.zip
+
+# 改动前备份快照（保留在本地，不进干净分支）
+_backup_*/
+lego_slm/_backup_*/
```

作用：备份快照保留在本地磁盘，但在 `clean-master` 分支下不再显示为未跟踪文件；`master` 上这些目录仍是已跟踪文件，不受影响。

### 3.3 `b804a0a` — 修改 `.workbuddy/memory/2026-12-08.md`

将末行“此改动待提交”改为“已提交 `02b4a6d`”，并追加一条推送准备记录：orphan 分支、113 文件、两分支 CI 全绿、待远程地址后推 `clean-master:master`。

---

## 4. 与 master 的净差异

```
$ git diff --shortstat master clean-master
103 files changed, 6 insertions(+), 15981 deletions(-)
```

| 状态 | 数量 | 说明 |
|---|---|---|
| `D` | 101 | 全部为 `_backup_*` 改动前快照（根目录 21 + `lego_slm/` 80），未纳入 orphan 分支 |
| `M` | 2 | `.gitignore`、`.workbuddy/memory/2026-12-08.md` |

**重要区分**：
- 建库时（root commit 阶段）113 个文件与 master **全部一致**。
- 加上后两笔预期修改后，最终树中 `blob` 不一致的文件只有上述 2 个；其余 **111 个仍与 master 逐字节相同**。
- 备份快照并不是在 `clean-master` 的 3 笔里“删除”的——它们从未被 add 进这个 orphan 分支。

---

## 5. 核对表

| # | 核对项 | 期望 | 实测 | 结论 |
|---|---|---|---|---|
| 1 | root commit 无父提交 | `rev-list --parents` 仅自身 hash | `b59b8d4e15e0bd…` | PASS |
| 2 | `clean-master` 提交数 | 3 | 3 | PASS |
| 3 | `clean-master` 文件数 | 113 | 113 | PASS |
| 4 | root commit 与 master 内容一致 | 113/113 逐字节 | 113/113（完整 40 位 hash 校验） | PASS |
| 5 | 最终树与 master 的差异文件 | 仅 2 个预期文件 | `.gitignore`、工作日志 | PASS |
| 6 | 备份文件误入 clean-master | 0 | 0 | PASS |
| 7 | master HEAD | `da01499` | `da01499` | PASS |
| 8 | master 提交数 | 29 | 29 | PASS |
| 9 | master 文件数 | 215 | 215 | PASS |
| 10 | master `.gitignore` 未被污染 | 无备份目录忽略规则 | 确认无 | PASS |
| 11 | `clean-master` CI | `pre-commit run --all-files` Passed | 退出码 0，钩子 Passed | PASS |
| 12 | `master` CI | `pre-commit run --all-files` Passed | 退出码 0，钩子 Passed；`da01499` 提交钩子亦 Passed | PASS |
| 13 | 两分支工作区 | 干净 | `git status --short` 为空 | PASS |
| 14 | 远程仓库 | 已配置 | `git remote -v` 为空，**无 remote、无上游**；`git push -u origin clean-master` 报 `fatal: 'origin' does not appear to be a git repository` | 待办 |

第 7–9 项为修订后的当前值；第 4 节净差异仍按生成时 master（`02b4a6d`/28/214）口径记录，当前口径重算另见《净差异口径说明.md》。

CI 说明：唯一钩子 `lego-slm-ci` 执行 `python lego_slm/ci_check.py`，覆盖回归检查、融合输出审计、阈值余量及 v1–v12 冻结集 SHA 一致性。

---

## 6. 推送准备

远程地址缺失，推送尚未执行。建议的远端分支映射（避免同分支非快进冲突）：

| 本地分支 | 远端分支 | 内容 |
|---|---|---|
| `clean-master` | `master` | 3 个干净提交、113 文件，对外版本 |
| `master` | `full-history` | 29 个提交（28 个迭代历史提交 + 1 个文档提交）、215 文件，保留完整迭代历史 |

拿到地址后按顺序执行：

```
git remote add origin <远程地址>
git push -u origin clean-master:master       # 先推干净版
git push -u origin master:full-history       # 再推完整历史
```

推送后需复核：`git remote -v`、两远端分支的提交数与文件数、以及远端 `master` 的 CI 状态。

---

## 7. 风险与待办

- **待办 1**：提供远程仓库地址（SSH 或 HTTPS）。
- **待办 2**：确认第 6 节的远端分支映射；若要改成 `clean-master→clean-master`、`master→master` 需重新评估推送顺序。
- **风险**：一旦推送，远端历史不可简单剥离；当前干净版已排除 101 个备份快照，但完整历史分支仍包含它们。
- **本轮未做**：未新增/修改任何项目代码、词表、阈值、labels 或冻结集；仅生成本核对文档。

---

## 附录 A：root commit 的 113 个文件完整清单

**根目录配置（4）**
`.github/workflows/ci.yml`、`.gitignore`、`.gitlab-ci.yml`、`.pre-commit-config.yaml`

**工作日志（5）**
`.workbuddy/memory/2026-12-05.md`、`.workbuddy/memory/2026-12-06.md`、`.workbuddy/memory/2026-12-07.md`、`.workbuddy/memory/2026-12-08.md`、`.workbuddy/memory/automations/b931a54f-e0dc-48e7-9b62-badee5ade4d4/memory.md`

**根目录结果与核对表（8）**
`benchmark_results.json`、`compare_answers_v2.json`、`compare_results.json`、`compare_results_v2.json`、`fusion_results.json`、`v10基线原始数据核对表.html`、`三方盲评结果核对表_compare_results_v1.html`、`三方盲评结果核对表_compare_results_v2.html`

**lego_slm 文档（18）**
`ANNOTATION_RECORD.md`、`APPEND_TRIM_REVIEW.md`、`CHANGELOG_DEFAULT_FUSION.md`、`CHANGELOG_FUSION_OUTPUT_CLEANUP.md`、`CHANGELOG_THRESHOLD_ALERT.md`、`CI_RULES.md`、`FROZEN_TEST_REPORT.md`、`GUARD_ACTIONS_FIELD.md`、`HOLD_OFF_GUARD_RULES.md`、`HOLD_OFF_TRAIN_PLAN.md`、`ID18_DRIFT_FIX_PLAN.md`、`M13_M14_HIT_TRACE.md`、`REGRESSION_DRIFT_REPORT.md`、`ROLLBACK_CHECKLIST.md`、`THRESHOLD_GUARD_RULES.md`、`TRIM_BEFORE_AFTER.md`、`V9_ZERO_HISTORY_AUDIT_REPORT.md`、`VERIFICATION_CHECKLIST.md`

**lego_slm 核心代码（34）**
`__init__.py`、`audit_fusion_output.py`、`benchmark.py`、`benchmark_fusion.py`、`blind_label.py`、`block.py`、`build_frozen_test.py`、`build_frozen_test_v2.py`、`build_frozen_test_v3.py`、`build_frozen_test_v4.py`、`build_frozen_test_v5.py`、`build_frozen_test_v6.py`、`build_frozen_test_v7.py`、`build_frozen_test_v8.py`、`build_frozen_test_v9.py`、`build_frozen_test_v10.py`、`build_frozen_test_v11.py`、`build_frozen_test_v12.py`、`capability.py`、`ci_check.py`、`compare_eval.py`、`demo.py`、`difficulty.py`、`drift_report.py`、`evaluate_ablation_y42.py`、`evaluate_frozen.py`、`fusion.py`、`gen_annotation_doc.py`、`ollama_block.py`、`orchestrator.py`、`probe_hold_off_guard.py`、`router.py`、`test_regression.py`、`train_router.py`

**配置/词表模型（3）**
`difficulty_model.json`、`labels.json`、`model_registry.json`

**冻结集与盲评（14）**
`frozen_blind.json`、`frozen_blind_v2.json`、`frozen_test.json`、`frozen_test_v2.json`、`frozen_test_v3.json`、`frozen_test_v4.json`、`frozen_test_v5.json`、`frozen_test_v6.json`、`frozen_test_v7.json`、`frozen_test_v8.json`、`frozen_test_v9.json`、`frozen_test_v10.json`、`frozen_test_v11.json`、`frozen_test_v12.json`

**基线/结果/诊断 JSON（25）**
`ablation_y42_result.json`、`frozen_v2_baseline.json`、`frozen_v2_improved.json`、`frozen_v3_baseline.json`、`frozen_v3_improved.json`、`frozen_v4_baseline.json`、`frozen_v4_guard_improved.json`、`frozen_v4_improved.json`、`frozen_v4_patch_improved.json`、`frozen_v5_result.json`、`frozen_v6_baseline.json`、`frozen_v7_baseline.json`、`frozen_v7_result.json`、`frozen_v8_result.json`、`frozen_v9_baseline.json`、`frozen_v10_baseline.json`、`frozen_v11_baseline.json`、`frozen_v12_baseline.json`、`v8_patch_ablation_check.json`、`v8_patch_result.json`、`v8_zero15_removal_result.json`、`v9_diag_result.json`、`v9_object_words_result.json`、`v9_zero_history_audit.json`、`y28_baseline.json`

**其他（2）**
`lego_slm/.题目难度预评估记录.ref/build.py`、`lego_slm/题目难度预评估记录.xlsx`
