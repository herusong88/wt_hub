# 变更说明：组合模式默认启用真模型融合

- 日期：2026-12-06
- 适用目录：`lego_slm/`
- 状态：已实施并验收通过

---

## 1. 变更摘要

难度路由判定为组合（`n >= 2`）时，现在**默认调用 Ollama 小模型做真融合**，不再默认使用「选置信度最高主答案 + 拼片段」的启发式聚合。单块模式不受影响。同时保留显式关闭开关和失败降级，避免没有 Ollama 的环境直接崩掉。

模型、阈值、标注集、词典、权重均未改动。

---

## 2. 背景

此前 `ModelFuser` 已实现并验证效果（格式更干净、结构化任务更实用），但接入方式是可选开关：只有显式写 `Orchestrator(blocks, fuser=ModelFuser(...))` 才生效，`demo.py`、`benchmark.py` 等默认入口仍走启发式。用户要求「默认启用融合，组合模式走真模型」，因此把融合设为默认行为。

---

## 3. 变更明细

### 3.1 `lego_slm/orchestrator.py`（3 处）

1. **类文档字符串**：说明组合模式默认走真模型融合、单块不受影响。
2. **`__init__` 新增 `use_fusion: bool = True`**：
   - 显式传入 `fuser` → 优先使用自定义融合器；
   - 未传 `fuser` 且 `use_fusion=True`（默认）→ 自动创建 `ModelFuser()`（`qwen2.5:3b`）；
   - `use_fusion=False` → 关闭融合，回到启发式聚合。
3. **`run()` 融合调用加异常兜底**：融合失败（例如 Ollama 未启动）时打印 `[融合降级] ...` 并回退启发式聚合，`Plan.fused=False`，任务不中断。

### 3.2 `lego_slm/benchmark_fusion.py`（3 处）

1. 模块文档字符串补充「默认融合后对照组需显式关闭」。
2. 启发式对照组：`Orchestrator(blocks, fuser=None)` → `Orchestrator(blocks, use_fusion=False)`，避免两组都走真模型。
3. 修复既有打印参数错位：现在正确显示「额外耗时 X.Xs | 融合块 N」。

### 3.3 备份

新建 `lego_slm/_backup_pre_default_fusion/`，存放改动前的 `orchestrator.py`、`demo.py`、`benchmark.py`、`benchmark_fusion.py`。

---

## 4. 行为规则

| 场景 | 构造方式 | 组合模式行为 |
| --- | --- | --- |
| 默认（推荐） | `Orchestrator(blocks)` | 真模型融合，`Plan.fused=True` |
| 自定义融合器 | `Orchestrator(blocks, fuser=MyFuser())` | 使用自定义融合器 |
| 显式关闭 | `Orchestrator(blocks, use_fusion=False)` | 启发式聚合，`Plan.fused=False` |
| Ollama 不可用 | 任意默认构造 | 自动降级启发式，打印 `[融合降级]`，任务不中断 |
| 单块任务 | 任意构造 | 不触发融合，直接返回单块答案 |

---

## 5. 验证结果

| 验证项 | 结果 |
| --- | --- |
| `python -m lego_slm.demo` | 日常任务仍 `single`；复杂任务 `mixture` + 融合答案（无机械拼接痕迹），成长演示正常 |
| 开关行为 | 默认 `ModelFuser(qwen2.5:3b)`；`use_fusion=False` → `None`；自定义 `fuser` 优先 |
| 失败降级 | 模拟融合抛异常 → 输出 `[融合降级]`，`fused=False`，回退启发式答案，无中断 |
| `benchmark_fusion` | 两组对比仍有效，3 个任务全部完成，打印格式修复后正常 |
| `test_regression` | 15/15 边界 + 66/66 数据集 + 2/2 漂移探针 + 阈值余量断言，全过 |
| `train_router` | 阈值 0.467、变动 0.000、余量 0.281 / 0.317，PASS |
| `drift_report` | 掩盖漂移 0 条，数据集裸模型 66/66 |

> 融合额外耗时会随 Ollama 负载波动；本轮对比中部分任务融合反而更快（块调用本身延迟波动所致），不能据此推断融合恒定更慢或更快。

---

## 6. 影响与兼容性

- **行为变化**：所有默认构造 `Orchestrator` 的入口（`demo.py`、`benchmark.py`、外部调用）在组合模式都会多一次 Ollama 生成调用；单块模式完全不变。
- **依赖**：无新增第三方依赖，`fusion.py` 仅用 Python 标准库 `urllib`。
- **可用性**：Ollama 未启动时不再抛异常中断，而是降级为启发式聚合，功能可用但格式回到旧版。
- **数据与模型**：`difficulty_model.json`、`labels.json`、词典、权重均未改动，阈值仍为 **0.467**。

---

## 7. 回滚方式

从备份恢复四个文件即可：

```bash
cd "I:/WorkBuddy存储/spaces/2026_12_05_14-17-48/lego_slm"
cp _backup_pre_default_fusion/orchestrator.py ./orchestrator.py
cp _backup_pre_default_fusion/demo.py ./demo.py
cp _backup_pre_default_fusion/benchmark.py ./benchmark.py
cp _backup_pre_default_fusion/benchmark_fusion.py ./benchmark_fusion.py
python -m lego_slm.test_regression
```

完整回滚点对照见 `ROLLBACK_CHECKLIST.md`。

---

## 8. 团队同步事项

拉取代码后建议依次运行：

```bash
python -m lego_slm.demo             # 组合任务应输出连贯的融合答案
python -m lego_slm.test_regression  # 应全部通过
python -m lego_slm.benchmark_fusion # 需 Ollama 在线，验证两种聚合对比仍可用
```

注意：跑真实基准前需先启动 `ollama serve` 并确认 `qwen2.5:3b` 已拉取；未启动时组合模式会自动降级，不影响任务执行。

---

## 9. 后续修正：融合答案匿名约束强化（16:05）

默认融合上线后，demo 输出里出现「小脑C和小脑B提供了代码示例……小脑D则侧重于校验结论」，把内部块名暴露给最终用户。根因有两层：

1. **输入层**：融合 prompt 里直接用 `【小脑C】…【校验块】…` 标注各块答案，模型自然会复述这些名字；
2. **提示词层**：原来只有一句"不要提及助手名称或来源"的软约束，没有明确禁用指向来源的措辞。

**修正**（`fusion.py`，备份 `_backup_pre_fusion_anon/`）：
- 输入匿名化：去掉真实块名和可引用编号，多份作答只用 `---` 分隔；
- 提示词硬化：明确禁止"根据 / 综合 / 参考 / 上述"等指向来源的措辞，并要求把结论当作自己的答案直接写出；
- 去掉了会起反作用的错误示例（模型会照着示例造句）。

**验证**：
- 定点任务连跑 4 次，块名/草稿/助手等来源标识泄漏 **0/4**；
- 对比基准 3 条融合答案泄漏 **0 条**；
- demo 融合答案首句变为「根据任务要求，需要检索资料……」，无来源字样；
- 回归 15/15 + 66/66 + 2/2 + 阈值余量断言全过。

> 中间版本曾用【草稿1】【草稿2】中性编号，结果模型输出「根据草稿2提供的代码」，说明只要给可引用标签就会被复述；最终改为无标签分隔线才彻底解决。

---

## 10. 后续修正：剥掉 prompt 收尾标记（16:20）

真实基准抽查发现 1/6 条融合答案开头带「最终答案：」——模型复述了 prompt 的收尾标记。这不是来源标识泄漏，但观感不干净。

**修正**（`fusion.py`，备份 `_backup_pre_marker_strip/`）：
- 新增 `PROMPT_MARKER_RE` + `strip_prompt_marker()`，只在**开头精确匹配** `最终答案/最终回答/最终输出/答案` + 冒号，剥掉标记及其后空白；兼容 `**最终答案：**` 这种 markdown 加粗形式。
- 在 `fuse()` 拿到模型响应后、构造 `FusionResult` 前调用。
- 刻意不做正文里的全局替换，避免误伤「这个问题最终答案：是42」这类正常句子。

**验证**：
- 8 个边界用例全过（含中文/英文冒号、加粗形式、无冒号不剥、句中不剥、正常答案不动）；
- 重跑真实基准 6 条组合答案：来源泄漏 **0/6**、标记残影 **0/6**、空答案 **0/6**；
- 回归 15/15 + 66/66 + 2/2 + 阈值余量断言全过，demo 正常。

> 灰色地带：demo 偶尔出现「以下是综合后的答案：」，是模型自加的过渡语，不指向具体来源，当前未处理。

---

## 11. 后续修正：开头引导语剥离（16:24）

用户要求把过渡语一起去掉。此前只剥 prompt 收尾标记，模型自加的「以下是综合后的答案：」「好的，」「根据任务要求，」等仍会留在输出开头。

**修正**（`fusion.py`，备份 `_backup_pre_leadin_strip/`）：
- 新增 `LEAD_IN_RE` + `strip_lead_in()`，循环最多 3 轮剥掉开头的：礼貌确认（好的/当然…）、依据宣告（根据您的要求…）、答案宣告（以下是/下面是…答案：）、任务复述+宣告（「…。以下是综合后的答案：」整体剥掉）、过程铺垫（为了完成这个任务，我将…）。
- 新增 `clean_fusion_output()` = 剥标记 + 剥引导语；`fuse()` 改调它。
- 安全兜底：`MIN_AFTER_STRIP=5`，剥完过短则回退原文；只锚定开头，正文里的正常措辞不动。

**验证**：
- 反例保护确认：「这个问题最终答案：是42」「根据我国法律规定」「为了实现目标」「以下是我写的一条文案」中的正常措辞全部原样保留；
- 正例 11/11 通过，含任务复述+宣告、多层叠加（好的，+ 根据任务要求，+ 最终答案：）；
- 真实基准 6 条组合答案：来源泄漏 **0/6**、引导语残影 **0/6**、空答案 **0/6**；
- demo 里「以下是综合后的答案：」已消失；回归 15/15 + 66/66 + 2/2 + 阈值余量断言全过。

> 边界：模型复述任务后直接作答（如「需要检索资料…。首先，需要…」）没有宣告词，刻意不剥，避免误伤正文。

---

## 12. 后续修正：剥离开头的任务复述（16:32）

用户问"复述任务后直接作答能否也剥掉"。此前因纯正则无法区分复述与正文而刻意保留，本次改用**原始 task 相似度比对**解决。

**修正**（`fusion.py`，备份 `_backup_pre_task_echo_strip/`）：
- 新增 `strip_task_echo(text, task)`：把答案开头句与原始 task 做字符级相似度比对，>= `ECHO_MIN_RATIO` (0.70) 才剥，最多 2 句。
- 切句正则 `TASK_ECHO_SENT_RE` 覆盖句号/问号/换行与「比如：/例如：/如下：」引导性冒号；`ECHO_MIN_TASK_LEN=10` 过滤短任务；复用 `MIN_AFTER_STRIP=5` 兜底。
- `clean_fusion_output(text, task="")` 增加可选参数，`fuse()` 传入原始 task；缺省时旧行为不变。

**验证**：
- 17/17 用例通过（3 正例 + 5 反例 + 9 条旧规则回归）。
- 真复述相似度 0.80–0.87，正文反例最高 0.52，阈值 0.70 分离清晰。
- demo 复述句消失，直接从「首先，需要明确…」开始；真实基准 6 条：来源泄漏/引导语/标记/残留复述/空答案均 0/6。
- 误伤检查：改写任务答案「下周我们将继续讨论该方案。」相似度 0.500，正确保留。
- 回归 15/15 + 66/66 + 2/2 + 阈值余量断言全过。

完整说明见 `CHANGELOG_FUSION_OUTPUT_CLEANUP.md` 第 3.1 节 D 项。

---

## 13. 相关文档

- `THRESHOLD_GUARD_RULES.md`：阈值与余量规则
- `ROLLBACK_CHECKLIST.md`：回滚点对照与操作步骤
- `VERIFICATION_CHECKLIST.md`：验证清单
- `CHANGELOG_THRESHOLD_ALERT.md`：上一次变更（提醒上限）
- `ANNOTATION_RECORD.md`：标注记录与运行说明
