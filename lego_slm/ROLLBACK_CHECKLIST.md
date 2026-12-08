# 回滚操作清单

本清单用于**人工撤销代码改动**。阈值护栏自身的自动回滚（`train_router` 检测变动 >0.10 写回上一版模型）由代码完成，不需要人工操作；相关说明见第 5 节。

- 适用目录：`lego_slm/`
- 命令示例使用 Git Bash；Windows 用户把 `cp` 换成 `copy` 并改反斜杠即可。
- 所有操作前请先确认当前工作区已保存，避免覆盖未提交改动。

---

## 1. 选择回滚点

| 回滚目标 | 备份目录 | 覆盖文件 | 回滚后状态 |
| --- | --- | --- | --- |
| **撤销任务复述剥离**（最新） | `_backup_pre_task_echo_strip/` | `fusion.py` | 答案开头可能复述任务原文，如「需要检索资料、总结要点…自动汇总。」 |
| 撤销引导语剥离 | `_backup_pre_leadin_strip/` | `fusion.py` | 答案开头可能残留「以下是综合后的答案：」「好的，」等过渡语 |
| 撤销标记清洗 | `_backup_pre_marker_strip/` | `fusion.py` | 答案开头可能复述「最终答案：」 |
| 撤销融合匿名强化 | `_backup_pre_fusion_anon/` | `fusion.py` | 回到「输入带块名标签 + 软约束提示词」，可能漏出小脑C/草稿2 等来源 |
| 撤销默认融合 | `_backup_pre_default_fusion/` | `orchestrator.py`、`demo.py`、`benchmark.py`、`benchmark_fusion.py` | 组合模式回到「默认启发式聚合，需显式传 fuser 才融合」 |
| 撤销提醒上限 | `_backup_pre_shift_alert/` | `train_router.py`、`THRESHOLD_GUARD_RULES.md` | 回到「变动 >0.10 自动回滚但无 0.200 提醒」 |
| 撤销自动回滚功能 | `_backup_pre_auto_rollback/` | `train_router.py`、`difficulty_model.json`、`THRESHOLD_GUARD_RULES.md` | 回到「只拒绝保存、不回滚」 |
| 撤销阈值护栏与余量检查 | `_backup_pre_threshold_guard/` | `train_router.py`、`test_regression.py`、`drift_report.py`、`difficulty_model.json` | 回到无阈值护栏 |
| 撤销阈值中点校准 | `_backup_pre_threshold_mid/` | `difficulty.py`、`train_router.py`、`difficulty_model.json`、`ANNOTATION_RECORD.md`、`ID18_DRIFT_FIX_PLAN.md` | 阈值回到 0.210 附近 |
| 撤销主题名词抑制 | `_backup_pre_topic_suppress/` | `difficulty.py`、`test_regression.py`、`drift_report.py`、`ANNOTATION_RECORD.md` | id18 同类句重新靠护栏兜底 |

> 只恢复你真正想撤销的那一层；不要跨级混用备份，否则会丢掉中间已验收的改动。

---

## 2. 回滚前检查

- [ ] 记录当前阈值：`python -c "import json;print(json.load(open('difficulty_model.json'))['threshold'])"`，预期 `0.46499999999999997`
- [ ] 记录当前 md5：`md5sum difficulty_model.json`，预期 `21df935e4e9632ded11afb5829a77567`
- [ ] 确认备份目录存在且文件齐全（见第 1 节表格）
- [ ] 如工作区有未提交改动，先另存一份当前文件

---

## 3. 执行回滚（以撤销本次提醒上限为例）

在项目根目录执行：

```bash
cd "I:/WorkBuddy存储/spaces/2026_12_05_14-17-48/lego_slm"

# 1) 恢复改动前的文件
cp _backup_pre_shift_alert/train_router.py ./train_router.py
cp _backup_pre_shift_alert/THRESHOLD_GUARD_RULES.md ./THRESHOLD_GUARD_RULES.md

# 2) 确认没有 ALERT_THRESHOLD_SHIFT 残留
grep -n "ALERT_THRESHOLD_SHIFT" train_router.py THRESHOLD_GUARD_RULES.md || echo "OK: 已清除"
```

若要回滚到其他层级，把上面两条 `cp` 的源目录换成第 1 节表格中对应的备份目录，并恢复该行列出的全部文件。

---

## 4. 回滚后验证

```bash
python -m lego_slm.train_router
python -m lego_slm.test_regression
python -m lego_slm.drift_report
```

- [ ] `train_router`：阈值 0.467，变动 0.000，余量 0.281 / 0.317，结果 PASS
- [ ] 无 `[提醒]` 输出（若回滚的是提醒上限）
- [ ] `test_regression`：15/15 边界 + 66/66 数据集 + 2/2 漂移探针 + 余量断言全过
- [ ] `drift_report`：掩盖漂移 0 条
- [ ] `difficulty_model.json` 的 md5 仍为 `56b6f50c7ff94a0b1ab04836e3b02392`

任一项不通过，先停止，不要继续改文件。

---

## 5. 关于护栏自动回滚（无需人工操作）

当相邻两次重训的阈值变动超过 **0.10** 时，`train_router.py` 会：

1. 在重训前读取 `difficulty_model.json` 原始字节；
2. 检测变动超限后写回原始字节；
3. 打印「已自动回滚 difficulty_model.json 至上一版」；
4. 以退出码 1 结束，不保存新模型。

若变动超过 **0.200**，还会额外打印 `[提醒]`。这是代码行为，不需要执行第 3 节的人工回滚。

人工能看到的确认方式：

```text
[阈值护栏] 未通过，模型未保存：
  - 阈值相对上次变动 0.250 > 0.10，需人工复核
  - 已自动回滚 difficulty_model.json 至上一版（阈值 0.467）
```

---

## 6. 注意事项

- **禁止手改** `difficulty_model.json` 里的 `threshold` 数字；阈值只能由 `train_router` 校准产生。
- 备份目录是回滚依据，**不要删除** `_backup_pre_*/`。
- 修改标注集或词典后重训，护栏可能正常拦截；先按输出定位原因，不要直接调低 `MARGIN_FLOOR` / `MAX_THRESHOLD_SHIFT`。
- 跨层级回滚会丢失后续已验收的改动，执行前请确认回滚目标。
- 回滚完成后建议同步更新 `CHANGELOG_THRESHOLD_ALERT.md`，注明回滚时间与执行人。

---

## 7. 相关文档

- `CHANGELOG_THRESHOLD_ALERT.md`：本次变更说明
- `THRESHOLD_GUARD_RULES.md`：阈值与余量完整规则
- `ID18_DRIFT_FIX_PLAN.md`：漂移修复背景
