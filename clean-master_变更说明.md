# clean-master 变更说明

- **生成时间**：2026-12-09 17:50 GMT+8
- **仓库**：`I:/WorkBuddy存储/spaces/2026_12_05_14-17-48`
- **涉及分支**：`clean-master`（3 笔提交）→ 已合并入 `master`（合并提交 `8cfbc74`）
- **文档性质**：变更说明 / 交付说明，供审阅与推送前核对

---

## 1. 变更背景

仓库此前为纯本地仓库，`master` 上有 28 个提交、214 个文件，其中包含 101 个 `_backup_*` 改动前快照。为得到一份"只含必要文件"的干净版本，建立了 orphan 分支 `clean-master`，从 master 树中取出 113 个非备份文件做初始提交，master 本身保持不动。

随后按用户要求，`clean-master` 的 3 笔提交已通过 `--allow-unrelated-histories` 合并回 `master`，使干净版本的历史进入主线。

---

## 2. 变更内容

### 2.1 提交清单

| # | 提交 | 日期 | 主题 | 改动规模 |
|---|---|---|---|---|
| 1 | `b59b8d4` | 2026-12-08 20:30 | chore: 建立仅含必要文件的干净初始提交（排除备份目录） | 113 文件，+36966 |
| 2 | `cb0dfa6` | 2026-12-08 20:31 | chore: clean-master 忽略备份快照目录 | 1 文件，+4 |
| 3 | `b804a0a` | 2026-12-08 20:31 | docs: 工作日志补记干净分支准备 | 1 文件，+2/−1 |

### 2.2 各笔改动明细

**`b59b8d4`（root commit，无父提交）**
- 全部为新增文件，无删除、无修改。
- 纳入 master 当时 113 个非备份文件：代码、文档、冻结集、基线/结果 JSON、工作日志、CI 配置。
- 排除 101 个 `_backup_*` 快照（根目录 21 + `lego_slm/` 80）。
- 所有文件 blob 与 master 逐字节一致（完整 40 位 hash 校验）。
- 对外口径 v12 96%。

**`cb0dfa6`** — `.gitignore` 增加 4 行：
```diff
+# 改动前备份快照（保留在本地，不进干净分支）
+_backup_*/
+lego_slm/_backup_*/
```

**`b804a0a`** — 工作日志末行由"此改动待提交"改为"已提交 `02b4a6d`"，并追加一条推送准备记录（orphan 分支、113 文件、两分支 CI 全绿、待远程地址）。

### 2.3 相对 master 的净差异（建分支时基准 `02b4a6d`）

```
103 files changed, 6 insertions(+), 15981 deletions(-)
D: 101（全部为 _backup_* 快照）
M: 2（.gitignore、工作日志）
```

注意：备份快照并非在 `clean-master` 里删除，而是从未纳入该 orphan 分支。按当前 master 重算后的口径变化，另见《净差异口径说明.md》。

---

## 3. 验证结果

在 `clean-master` 分支上手动执行（2026-12-09 08:47）：

- `pre-commit run --all-files` → **Passed**，退出码 0
- `python lego_slm/ci_check.py` → **全部通过**，退出码 0

| 检查项 | 结果 |
|---|---|
| 回归测试 + 阈值余量 | 边界案例 15/15、数据集一致性 74/74；漂移探针 2/2 PASS |
| 阈值 | 0.443，历史 delta 0.000；日常余量 0.275、复杂余量 0.283 |
| 融合输出审计 | 6/6 条干净，0 异常 |
| 漂移诊断（信息项） | 护栏介入 16 条，**掩盖误判 0 条**；数据集裸模型准确率 100% |
| 标注文档阈值同步 | 0.443 六处一致 |
| 冻结集完整性 | v1–v12 SHA256 一致，PASS |

漂移报告解读文字已修正为"数据集内 0 条裸判组合被护栏兜底，裸模型已能自行判对"。

---

## 4. 合并与当前状态

- 合并提交：`8cfbc74` — `merge: 将 clean-master 干净分支合并入 master`
- 父提交：`e4d6eaa`（master 原 HEAD）+ `b804a0a`（clean-master HEAD）
- 合并冲突仅 2 处 add/add，已解决：
  - `.gitignore`：保留 master 原有规则，并纳入 clean-master 的备份目录忽略规则
  - 工作日志：合并双方记录，去掉过时的"待提交"表述
- 核对时 `master` HEAD `21b9f47`：**35 个提交、218 个文件**（2026-12-10 00:59 复核）；合并提交 `8cfbc74` 当时为 34 提交/216 文件，此后新增 `21b9f47` 一笔、2 个文档文件
- `clean-master` 分支仍保留原 3 笔提交，未改动
- 工作区干净；远程仍为空，**尚未推送**
- 上述数字为核对时快照；实时值请用 `git rev-list --count HEAD` 与 `git ls-tree -r --name-only HEAD | wc -l` 查询

---

## 5. 影响与风险

- **无模型/词表/阈值/labels/冻结集改动**：本次变更只涉及版本历史组织、`.gitignore` 规则与工作日志文字。
- **备份快照不进干净历史**：101 个 `_backup_*` 快照保留在本地与 master 的完整历史中；合并后 master 的 `.gitignore` 也带上了忽略规则，但对已跟踪文件不生效。
- **文档数字为快照**：《clean-master 提交结果与核对表.md》《净差异口径说明.md》中的 28/29/30 提交与 214/215/216 文件分别对应 `02b4a6d`/`da01499`/`e4d6eaa` 三个生成时点（已逐项复核无误）；本文当前状态见第 4 节（`21b9f47`，35 提交/218 文件，核对时快照），不再写死于本节。
- **推送阻塞**：仓库无任何 remote；拿到 GitHub 地址前无法推送。

---

## 6. 复现命令

```bash
# 查看 3 笔提交
git log --oneline clean-master

# 查看各笔改动
git show --stat b59b8d4
git show cb0dfa6
git show b804a0a

# 建分支时的净差异
git diff --shortstat 02b4a6d clean-master

# CI 复验
git checkout clean-master
pre-commit run --all-files
python lego_slm/ci_check.py
```

---

## 7. 相关文档

- `clean-master_提交结果与核对表.md` — 提交清单、文件构成、14 项核对表
- `净差异口径说明.md` — 生成时口径与当前口径的对比及复现命令
