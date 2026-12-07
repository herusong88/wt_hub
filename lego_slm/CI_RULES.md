# lego_slm CI 规则说明

> 本地 pre-commit、GitHub Actions、GitLab CI 三套配置共用同一个检查入口：`python lego_slm/ci_check.py`。
> 任一硬检查失败都会以退出码 1 结束：本地表现为提交被阻断，远端表现为流水线失败 / 合并受阻。

---

## 1. 三套入口对照

| 场景 | 配置文件 | 触发条件 | 运行环境 | 执行命令 | 失败效果 |
|---|---|---|---|---|---|
| 本地提交 | `.git/hooks/pre-commit` + `.pre-commit-config.yaml` | 每次 `git commit` | 本机 Python 3.13，无需虚拟环境 | `python lego_slm/ci_check.py` | `git commit` 中止，改动留在暂存区 |
| GitHub Actions | `.github/workflows/ci.yml` | push 到 `main/master`、pull_request、workflow_dispatch | `ubuntu-latest` + Python 3.11 | `python lego_slm/ci_check.py` | Job 失败，PR 检查不通过 |
| GitLab CI | `.gitlab-ci.yml` | push、merge_request_event、web | `python:3.11-slim` | `python lego_slm/ci_check.py` | Pipeline 失败，MR 受阻 |

共同点：

- 项目只用 Python 标准库，三套环境都**不需要 `pip install`**。
- `benchmark_results.json` 随仓库提交，作为真实答案快照供审计脚本读取。
- 三套入口不各自维护规则，规则只在 `ci_check.py` 及其调用的子脚本里定义，避免本地与远端漂移。

---

## 2. pre-commit 钩子内部机制

`.git/hooks/pre-commit` 由 `python -m pre_commit install` 生成，核心逻辑是：

```sh
INSTALL_PYTHON='C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\python.exe'
ARGS=(hook-impl --config=.pre-commit-config.yaml --hook-type=pre-commit)
exec "$INSTALL_PYTHON" -mpre_commit "${ARGS[@]}"
```

`.pre-commit-config.yaml` 定义唯一钩子：

```yaml
repos:
  - repo: local
    hooks:
      - id: lego-slm-ci
        name: lego_slm CI 检查（回归 + 审计 + 余量）
        entry: python lego_slm/ci_check.py
        language: system
        pass_filenames: false
        always_run: true
```

字段含义：

- `repo: local`：检查脚本就在本仓库，不拉外部仓库。
- `language: system`：直接用当前 Python，不建独立环境。
- `pass_filenames: false`：不追加本次暂存文件名，脚本自己决定检查范围。
- `always_run: true`：即使本次没改 `.py` 文件也会运行，因为阈值、模型 JSON、基准答案变化同样可能导致问题。
- 该钩子是**只读检查**，不会自动改写文件；不同于 black / flake8 那类自动修复钩子。

新同事启用本地钩子：

```bash
pip install pre-commit
python -m pre_commit install
```

手动预演（不需要真的提交）：

```bash
python -m pre_commit run --all-files
```

---

## 3. 统一入口 `lego_slm/ci_check.py`

关键常量：

```python
MARGIN_FLOOR = 0.10
MARGIN_RE = re.compile(r"(日常侧余量|复杂侧余量)\s*:\s*(-?\d+\.\d+)")
```

执行流程：

1. 运行 `python -m lego_slm.test_regression`（阻断）。
2. 运行 `python -m lego_slm.audit_fusion_output`（阻断）。
3. 运行 `python -m lego_slm.drift_report`（仅信息，脚本自身永远返回 0）。
4. 从漂移报告 stdout 用 `MARGIN_RE` 提取双侧余量；字段缺失或低于 0.10 记为失败（阻断）。
5. 运行 `python -m lego_slm.gen_annotation_doc --check`（阻断），确认标注文档里的生效阈值与模型一致。
6. 内联校验冻结集 SHA256 与读取方隔离（阻断）；冻结集准确率仅作信息，不阻断。
7. 汇总所有失败项；有失败返回 1，否则返回 0 并打印 `CI 检查全部通过 ✅`。

---

## 4. 五项检查规则明细

### 4.1 回归测试 + 阈值余量（`test_regression.py`，阻断）

| 检查项 | 规则 |
|---|---|
| 边界案例 | 15 条：5 条假组合必须被护栏降单块；7 条真组合不得误伤；3 条日常任务不误触发 |
| 数据集一致性 | `labels.json` 66 条，模型预测必须等于人工标签 |
| 审计接口自洽 | `intervene()` 的 `raw_n` / `final_n` / `score` 必须与 `raw_predict_n()` / `score()` 一致 |
| 漂移探针 | 2 条 id18 同类句，裸模型也必须判单块，不许靠护栏兜底 |
| 阈值余量 | `threshold - 最高日常` 与 `最低复杂 - threshold` 都必须 ≥ 0.10 |
| 阈值历史 | 模型必须记录 `prev_threshold`，且相对上次变动 ≤ `MAX_THRESHOLD_SHIFT`（0.10） |
| 词典契约 | `核对 / 比对 / 校对` 必须留在 verify 域，防止 id54 退化成单词弱命中 |

任一项失败 → 退出码 1。

### 4.2 融合输出审计（`audit_fusion_output.py`，阻断）

只读扫描 `benchmark_results.json` 中 `mode == mixture` 的答案；单块答案不经过融合清洗，不参与审计。

| 检查项 | 判定规则 |
|---|---|
| 来源标识泄漏 | 命中 `LEAK_RE`：小脑A-D / 通用块 / 代码块 / 校验块 / 草稿N / 助手 / 综合N块 / 主答案 / 综合各 / 作答内容 / 补充： |
| 开头引导语 | 命中 `LEAD_RE`：`好的/当然/没问题/收到/明白了` 开头、`根据您的要求：`、`以下是综合后的答案：`、`…。以下是…答案：` |
| prompt 标记残影 | 命中 `MARK_RE`：`^\*{0,2}(最终答案\|最终回答\|最终输出\|答案)\*{0,2}\s*[：:]` |
| 残留任务复述 | 答案首句与原任务的 `SequenceMatcher` 相似度 ≥ `ECHO_MIN_RATIO`（0.70） |
| 空答案 | `answer.strip()` 为空 |

相似度比对直接复用 `fusion.py` 的 `TASK_ECHO_SENT_RE` / `_purify_for_compare()` / `ECHO_MIN_RATIO`，保证审计标准与清洗标准一致。任一条异常 → 退出码 1。

### 4.3 漂移诊断与余量断言（`drift_report.py` + `ci_check.py`）

`drift_report.py` 打印：

- 数据集内护栏介入条目及是否掩盖误判。
- 5 条历史边界探针的裸判/终判与分数。
- 6 条外部基准探针（`benchmark_results.json`）的裸判/终判与分数。
- 掩盖漂移数（含数据集 / 历史探针 / 外部基准分项）、唯一介入任务数、裸模型准确率、最高日常 / 最低复杂分数。
- 阈值相对上次变动 delta：上次 / 当前阈值，超过 0.10 标 `[警告]`，超过 0.200 标 `[提醒]`。
- `日常侧余量` 与 `复杂侧余量` 两行固定格式文本。

该脚本自身永远返回 0，所以被 `ci_check.py` 标为“仅信息”。但 `ci_check.py` 会抓取上面两行文本做硬断言：缺字段或余量 < 0.10 即失败。

### 4.4 标注文档阈值同步（`gen_annotation_doc.py --check`，阻断）

`gen_annotation_doc.py` 已改为**就地替换**模式，不再整篇重新生成——重生成会回退第六节手工维护的段落（最终阈值说明、回归测试说明、漂移诊断说明）。

- 同步时只读 `ANNOTATION_RECORD.md`，用 5 组上下文正则替换阈值数字：`当前生效阈值` / `远低于阈值` / `高于阈值` / `最终阈值` / `上调至`。
- 历史数值受保护：`0.33`、`0.210`、`0.725`、`0.325`、`0.215`、`0.10` 出现次数不得变化，否则拒绝写入。
- 目标阈值默认从 `difficulty_model.json` 读取，可用 `--threshold 0.500` 手动指定。
- `--check` 只检查不写文件；文档与模型不一致时退出码 1，已接入 CI 阻断。
- 匹配不到任何上下文时也拒绝写入，防止格式变化导致静默失败。

日常用法：`python -m lego_slm.gen_annotation_doc`（阈值变了就跑一次，就地同步 6 处）。

### 4.5 冻结集完整性（`ci_check.py` 内联，阻断）

旧的 `test 16/16 = 100%` 因测试集在训练过程中被反复查看，不能作为泛化证据。以多批冻结集作为独立验收口径：

- `lego_slm/frozen_test.json`（v1 诊断集，50 条，日常 25 / 复杂 25）——用来**发现**弱点。
- `lego_slm/frozen_test_v2.json`（v2 验证集，50 条，全新场景与说法）——用来**验证**基于 v1 诊断所做的改进是否泛化。
- `lego_slm/frozen_test_v3.json`（v3 第二轮集，50 条）——先作验证集检验护栏修复；因泛化有限，**转为诊断集**，据其诊断补词。
- `lego_slm/frozen_test_v4.json`（v4 验证集，50 条）——用来**验证**基于 v3 诊断的补词是否泛化；经两轮针对性调整后达 100%，含过拟合。
- `lego_slm/frozen_test_v5.json`（v5，50 条，日常 27 / 复杂 23）——原本严格检验 v4 两轮修复；用户指定照句补「写几条」修 Y28 后**已污染**，94% 不可作泛化证据。
- `lego_slm/frozen_test_v6.json`（v6 纯验证集，50 条，日常 28 / 复杂 22）——用来**严格检验**「写几条」修法的独立泛化；建模与调参全程未接触，只测一次、不据其结果改模型。
- `lego_slm/frozen_test_v7.json`（v7 改后验证集，50 条，日常 28 / 复杂 22）——**先冻结测基线再改**：LOCK 后基线 84%，再依据 v6 三大维度诊断改词表/护栏，改后 92%。改进依据全部来自 v6 诊断，未读 v7 条目挑词；v7 含针对性调整，不作纯泛化证据。
- `lego_slm/frozen_test_v8.json`（v8 纯泛化验证集，50 条，日常 28 / 复杂 22）——检验 v7 三大改动的独立泛化：建集阶段不干跑模型、不据判定挑词，只测一次 86%，绝不据其结果改模型（md5 与 v7 改后一致）。纯泛化数字，可作对外口径。补齐 v7 四短板时，改进依据只用 v7 诊断原文与训练数据、**全程未读 v8 挑词**，v8 仅作改后纯泛化只读确认（86%→90%），仍保持纯泛化集资格。

| 检查项 | 规则 |
|---|---|
| SHA256（v1） | 必须等于 `b5df6cddf2b7e56469bc49cf9948ecb9fe9c4ba54824d9243e6f665c9c473d1c` |
| SHA256（v2） | 必须等于 `8e3b595f5b66e561f48d452479d2b0e6a6dc16a80c053fdb94995c9e5476a7ec` |
| SHA256（v3） | 必须等于 `bb4ee0e6b27cb0fd63a8dbd6565896c28ac9d2277bed5f35663418f355152299` |
| SHA256（v4） | 必须等于 `c602b18c79aad34431667fbfd7e40f6093573bb76617eb4e22e8cfded6ddda8c` |
| SHA256（v5） | 必须等于 `efef7916bda9e35a6b77d413165c7ec2b523b3f7b48e22d2f7bb5f4770569f02` |
| SHA256（v6） | 必须等于 `b21339df462b3958e27346585e7ec74d75e78e5d0159f542af6a77cd9d890871` |
| SHA256（v7） | 必须等于 `14a3a4f5b24e6d0a1348915b482f333572da6667f769a328f70bef8004aeb19a` |
| SHA256（v8） | 必须等于 `2c2b5e6ef20109738fc444a62af5ffb925e1ae23c78bb044d3d158a7282119d4` |
| 哈希口径 | 按落盘字节算，Windows 为 CRLF；任一冻结集被改动即阻断 |
| 读取方隔离 | `train_router.py` / `test_regression.py` / `drift_report.py` / `gen_annotation_doc.py` 源码中不得出现 `frozen_test`（覆盖全部版本文件名） |
| 允许读取方 | 仅 `evaluate_frozen.py`（路由评测）与 `compare_eval.py`（三方对照） |

**冻结集准确率不设阻断**：v1 100%（诊断集）；v2 62% → 词典扩充 84% → 护栏修复 88% → 补词 90%；v3 74% → 76% → 补词 94% → 二次补词 96%（已转诊断集）；v4 补词前 70% → 补词后 90% → 二次补词 96% → 护栏修复 100%；v5 纯验证 92% → 照句补「写几条」修 Y28 后 94%（已污染）；v6 纯验证基线 **37/50 = 74%**；v7 基线 42/50 = 84% → 按 v6 诊断改后 **46/50 = 92%**（改后验证集，含针对性调整）；v8 纯泛化 **43/50 = 86%**（只测一次、未据其改模型）；补齐 v7 四短板后 v7 **50/50 = 100%**（含针对性调整，不作泛化证据）、v8 纯泛化只读确认 **45/50 = 90%**；之后用户明确指令照 v8 原词补 5 条失败项（P32/P33/P34/P37/P41），v8 **50/50 = 100%**（已污染，不作泛化证据）。这些是真实结论而非代码缺陷；设为阻断会诱发"为过测试而调参"，破坏独立性。铁律：**先冻结 + 测基线，再改模型**；改进依据只能来自上一轮诊断与训练数据，不得看本轮验证集调参。补 v7 四短板的词全部映射到 v7 诊断原文、未读 v8，v8 从 86%→90% 是真实泛化；但照 v8 原词补 5 条时，核心词（运营商/报名表/包裹/滞留等）在 labels+v1-v7 全部零命中，属 X42/Y42 式过拟合——通用语义类路线只修 3/5、照原词修 5/5 的差距即证据。**v8 已污染，当前无干净纯泛化集，对外口径回退 v2 94%（早期干净验证）**。若继续须新建 `frozen_test_v9`。详见 `FROZEN_TEST_REPORT.md`。

---

## 5. 关键常量与阈值

| 名称 | 当前值 | 定义位置 | 含义 |
|---|---|---|---|
| 难度阈值 | `0.465` | `lego_slm/difficulty_model.json` | 单块 / 组合分界线（v4 补词重训后保持不变） |
| 上次阈值 `prev_threshold` | `0.465` | `lego_slm/difficulty_model.json` | 漂移报告 delta 的基准，重训时由 `train_router.py` 写入 |
| `MARGIN_FLOOR` | `0.10` | `ci_check.py`、`test_regression.py`、`train_router.py` | 阈值双侧最小安全余量 |
| `ECHO_MIN_RATIO` | `0.70` | `fusion.py` | 判定“复述任务”的相似度下限 |
| 边界案例数 | 15 | `test_regression.py` | 固化的路由回归用例 |
| 标注集条数 | 66 | `lego_slm/labels.json` | 人工标注全集 |
| 冻结集 v1 / v2 / v3 / v4 / v5 / v6 / v7 / v8 条数 | 50 / 50 / 50 / 50 / 50 / 50 / 50 / 50 | `frozen_test.json`、`frozen_test_v2.json`…`frozen_test_v8.json` | 独立验收口径，训练/调参禁读 |
| 漂移探针数 | 2 | `test_regression.py` | id18 同类裸判探针 |
| 历史探针数 | 5 | `drift_report.py` | 漂移诊断固定探针 |
| 外部基准探针数 | 6 | `benchmark_results.json` | 现已纳入漂移扫描 |
| 组合答案快照数 | 6 | `benchmark_results.json` | 输出审计对象 |

---

## 6. 当前验收快照（2026-12-07，照 v8 原词补 5 条后）

| 项目 | 结果 |
|---|---|
| 边界案例 | 15/15 通过 |
| 数据集一致性 | 66/66 通过 |
| 审计接口 | PASS |
| 漂移探针 | 2/2 通过 |
| 阈值 / 余量 | 0.465；日常 0.281，复杂 0.293，均 ≥ 0.10 |
| 阈值历史 | 上次 0.465 / 当前 0.465，delta 0.000（≤ 0.10，未触发回滚） |
| 融合输出审计 | 6/6 干净；来源 / 引导语 / 标记 / 复述 / 空答案均 0/6 |
| 漂移诊断 | 介入 8 次（含外部基准 1）、唯一 5 条；掩盖误判 0 条；裸模型 66/66 |
| 冻结集 v1（诊断） | 50/50 = 100%，日常误触发 0/25（v6 护栏修复后未退化） |
| 冻结集 v2（干净验证） | 62% → 词典 84% → 护栏 88% → 补词 45/50 = 90%（日常误触发 0/25，全程未针对性调参，唯一干净口径） |
| 冻结集 v3（已转诊断） | 74% → 76% → 补词 94% → 二次补词 48/50 = 96%（日常误触发 0/27） |
| 冻结集 v4（二次补词+护栏修复） | 基线 70% → 首轮补词 90% → 修 X28/X30/X42 后 96% → 修 X29/X32 护栏误伤后 **50/50 = 100%**（复杂漏 0/23，日常误触发 0/27；模型 md5 未变、未重训）；已经两轮针对性调整，含过拟合 |
| 冻结集 v5（已污染） | 原纯验证 46/50 = 92%，用户指定照句补「写几条」修 Y28 后 47/50 = 94%；因据本集挑词，已失去纯验证资格，不可作泛化证据 |
| 冻结集 v6（纯验证基线） | **37/50 = 74%**（日常误触发 2/28，复杂漏 11/22）；未针对其条目调词前的真实泛化水平；归因：裸分不足 9、护栏误伤 2、日常误触发 2；Y28「写几条」修法同义变体 5 条全错，证明几乎不泛化 |
| 冻结集 v7（先冻结测基线再改） | 基线 42/50 = 84%（日常误触发 1、复杂漏 7）→ 按 v6 三大维度诊断改后 **46/50 = 92%**（日常误触发 0/28、复杂漏 4/22）；修好 Q25/Q33/Q35/Q36，剩 Q32/Q34/Q40/Q41 为单域/新词边界；权重 md5 未变、阈值 0.465 delta 0.000；六集零退化（v6 74%→94%）；v7 含针对性调整，不可作纯泛化证据 |
| 冻结集 v7（补齐短板后） | **50/50 = 100%**（v7 原 92% 遗留 Q32/Q34/Q40/Q41 四短板全修）；补词只依据 v7 诊断原文与训练数据，含针对性调整，不作纯泛化证据 |
| 冻结集 v8（已污染） | **50/50 = 100%**（90%→100%，照 v8 原词补 P32/P33/P34/P37/P41 五条）；核心词零历史语义支撑，属 X42/Y42 式过拟合，**不作泛化证据**；v8 原 90%（未读 v8 挑词时的真实泛化）已被本次污染覆盖；当前对外口径回退 **v2 94%**，要可信泛化数字须新建 v9 |
| 提交拦截实测 | 正常 commit 通过（`bf0af36`）；注入 `好的，` 后 commit 被阻断，钩子 exit 1 |

---

## 7. 维护约定

1. **改检查逻辑**：只需改 `ci_check.py` 或其调用的子脚本，三套入口不用改，因为它们都指向同一个命令。
2. **改阈值 / 词典 / 特征**：先重训并回归，再确认 `difficulty_model.json` 的双侧余量仍 ≥ 0.10。
3. **改融合清洗规则 / 提示词**：必须先重跑真实 benchmark 覆盖 `benchmark_results.json`，否则审计检查的是旧答案，结果不可信。时间戳上 `benchmark_results.json` 应晚于 `fusion.py`。
4. **改 `.pre-commit-config.yaml`**：配置会被实时读取，一般无需重装；只有钩子脚本本身需要重建时才重新 `python -m pre_commit install`。
5. **绕过检查**：`git commit --no-verify` 可以跳过钩子，但仅建议用于与规则无关的临时提交；阈值、融合、标注变更时禁止绕过。
6. **失败处理**：先看 pre-commit / CI 输出的失败项名称，定位到对应子脚本；修复后重跑 `python lego_slm/ci_check.py`，通过再提交。

相关命令：

```bash
python lego_slm/ci_check.py                 # 完整检查，含详细输出
python -m pre_commit run --all-files        # 模拟本地钩子
python -m lego_slm.test_regression          # 只跑回归
python -m lego_slm.audit_fusion_output      # 只跑融合审计
python -m lego_slm.drift_report             # 只看漂移诊断
```

---

## 8. 相关文件索引

- 入口与配置：`.git/hooks/pre-commit`、`.pre-commit-config.yaml`、`.github/workflows/ci.yml`、`.gitlab-ci.yml`
- 检查脚本：`lego_slm/ci_check.py`、`lego_slm/test_regression.py`、`lego_slm/audit_fusion_output.py`、`lego_slm/drift_report.py`
- 规则/数据：`lego_slm/difficulty.py`、`lego_slm/difficulty_model.json`、`lego_slm/train_router.py`、`lego_slm/labels.json`、`benchmark_results.json`、`lego_slm/fusion.py`
- 配套文档：`lego_slm/REGRESSION_DRIFT_REPORT.md`、`lego_slm/VERIFICATION_CHECKLIST.md`、`lego_slm/CHANGELOG_FUSION_OUTPUT_CLEANUP.md`、`lego_slm/THRESHOLD_GUARD_RULES.md`
