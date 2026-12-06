# 难度路由验证清单

用于团队在拉取变更、回滚后、或修改标注/词典/阈值护栏后，确认难度路由器处于健康状态。

- 适用目录：`lego_slm/`
- 命令示例使用 Git Bash；Windows CMD/PowerShell 用户把路径换成反斜杠即可。
- 只读验证，不改代码；三条命令均可重复执行。
- 预期耗时：秒级，无外部依赖（纯 Python 标准库）。

---

## 1. 三步验证命令

在项目根目录执行：

```bash
cd "I:/WorkBuddy存储/spaces/2026_12_05_14-17-48"

python -m lego_slm.train_router
python -m lego_slm.test_regression
python -m lego_slm.drift_report
```

> 说明：`train_router` 会重训并校准阈值。若阈值变动 > 0.10，代码会自动回滚模型并以退出码 1 结束；此时先按第 4 节处理，不要继续。

---

## 2. 预期结果与勾选项

### 步骤 1：`python -m lego_slm.train_router`

- [ ] 阈值护栏输出 `结果: PASS`
- [ ] 当前阈值 `0.467`，上次阈值 `0.467`，变动 `0.000`
- [ ] 日常余量 `0.281`，复杂余量 `0.317`（均 ≥ 0.10）
- [ ] **无** `[提醒]` 输出
- [ ] 四组评测全 100%：train 38/38、val 12/12、test 16/16、external 6/6
- [ ] 日常误触发 0，复杂漏触发 0

关键输出示例：

```text
=== 阈值护栏 ===
  最高日常 0.187（含 2 条漂移探针）| 最低复杂 0.784
  当前阈值 0.467 | 日常余量 0.281 | 复杂余量 0.317
  上次阈值 0.467 | 变动 0.000
  结果: PASS（双侧余量充足，阈值变动可控）
```

### 步骤 2：`python -m lego_slm.test_regression`

- [ ] 边界案例 **15/15** 通过
- [ ] 数据集一致性 **66/66** 通过
- [ ] 审计接口 PASS：`裸n=1 终n=1`
- [ ] 漂移探针 **2/2**：两条 id18 同类句裸模型必须判单块
- [ ] 阈值余量 PASS
- [ ] 最后一行显示 `全部通过 ✅`

### 步骤 3：`python -m lego_slm.drift_report`

- [ ] 数据集护栏介入 2 条，均为「裸模型已判单块」
- [ ] 历史探针掩盖漂移 **0 条**
- [ ] 数据集裸模型准确率 66/66 = 100%
- [ ] 最高日常 / 最低复杂 `0.187 / 0.784`
- [ ] 日常侧余量 `0.281`，复杂侧余量 `0.317`

---

## 3. 附加核对项

```bash
cd "I:/WorkBuddy存储/spaces/2026_12_05_14-17-48/lego_slm"
python -c "import json;print(json.load(open('difficulty_model.json'))['threshold'])"
md5sum difficulty_model.json
python -m lego_slm.train_router 2>&1 | grep "\[提醒\]" || echo "OK: 无 [提醒] 输出"
```

- [ ] 阈值 = `0.46749999999999997`
- [ ] md5 = `56b6f50c7ff94a0b1ab04836e3b02392`
- [ ] 提醒输出为 `OK: 无 [提醒] 输出`

---

## 4. 判定标准

| 结果 | 判定 | 处理 |
| --- | --- | --- |
| 三项全过，附加项一致 | ✅ 健康 | 无需操作 |
| `train_router` 退出码 1，提示已自动回滚 | ⚠️ 异常拦截生效 | 按输出定位变动原因，不要手改阈值 |
| 变动 > 0.200 且出现 `[提醒]` | 🚨 严重异常 | 立即人工复核标注/词典/验证集划分 |
| 余量任一侧 < 0.10 | ⚠️ 安全余量不足 | 检查最近改动是否把主题名词误当技能域 |
| 回归用例 FAIL | ❌ 判定退化 | 停止发布，按失败用例回溯改动 |

---

## 5. 失败处理原则

- **禁止手改** `difficulty_model.json` 里的阈值数字；阈值只能由 `train_router` 校准产生。
- 阈值变动过大：检查验证集划分或标注分布是否改变，必要时人工复核后再决定是否调整规则常量。
- 日常侧余量不足：检查新特征/词典是否把主题名词误当技能域。
- 复杂侧余量不足：检查词典或特征是否漏掉真实跨域信号。
- 回归用例失败：定位具体用例，优先撤销最近一次改动，而不是放宽护栏。
- 详细规则见 `THRESHOLD_GUARD_RULES.md`；需要回滚时按 `ROLLBACK_CHECKLIST.md` 执行。

---

## 6. 验收快照（2026-12-06 12:26）

| 检查项 | 实测值 | 结果 |
| --- | --- | --- |
| 阈值 / 变动 | 0.467 / 0.000 | PASS |
| 日常 / 复杂余量 | 0.281 / 0.317 | PASS |
| train / val / test / external | 38/38 · 12/12 · 16/16 · 6/6 | 全 100% |
| 边界案例 / 数据集 / 漂移探针 | 15/15 · 66/66 · 2/2 | 全过 |
| 掩盖漂移 | 0 条 | PASS |
| 阈值精确值 | 0.46749999999999997 | 一致 |
| 模型 md5 | 56b6f50c7ff94a0b1ab04836e3b02392 | 一致 |
| `[提醒]` 输出 | 无 | PASS |

结论：三项命令与附加核对项全部符合预期，可作为团队标准验证流程。

---

## 7. CI 自动检查（异常阻断提交）

平台无关的统一入口 `lego_slm/ci_check.py` 串起所有检查，任一硬检查失败即退出码 1：

```bash
python lego_slm/ci_check.py
```

| 检查项 | 类型 | 失败后果 |
| --- | --- | --- |
| `test_regression` 回归 + 阈值余量断言 | 硬检查 | 阻断 |
| `audit_fusion_output` 融合输出五项扫描 | 硬检查 | 阻断 |
| `drift_report` 中的双侧余量 >= 0.10 | 硬检查 | 阻断 |
| `drift_report` 全文 | 信息 | 仅输出，不阻断 |

> 注意：`drift_report` 本身永远返回 0，所以 CI 入口额外从报告文本提取余量做硬断言，避免它"只报告不拦截"。

已提供三套平台模板，全部调用同一个入口：

| 平台 | 配置文件 | 阻断时机 |
| --- | --- | --- |
| GitHub Actions | `.github/workflows/ci.yml` | push / PR / 手动触发 |
| GitLab CI | `.gitlab-ci.yml` | push / MR / web |
| 本地 pre-commit | `.pre-commit-config.yaml` | `git commit` 时 |

启用本地钩子（项目需先 `git init`）：

```bash
pip install pre-commit   # 若尚未安装
pre-commit install
pre-commit run --all-files   # 手动预演
```

CI 环境只用 Python 标准库，无需装依赖；`benchmark_results.json` 随仓库提交，作为真实答案快照供审计。

验证记录（2026-12-06）：正常状态退出码 0；注入一条残留复述的脏答案后，审计项退出码 1、CI 整体阻断，基准文件逐字节还原；余量断言四种情形（正常 / 日常不足 / 复杂不足 / 字段缺失）均正确判定。

---

## 8. 相关文档

- `THRESHOLD_GUARD_RULES.md`：阈值与余量完整规则
- `ROLLBACK_CHECKLIST.md`：回滚操作步骤
- `CHANGELOG_THRESHOLD_ALERT.md`：本次变更说明
- `ID18_DRIFT_FIX_PLAN.md`：漂移修复背景
- `ANNOTATION_RECORD.md`：标注与阈值历史
