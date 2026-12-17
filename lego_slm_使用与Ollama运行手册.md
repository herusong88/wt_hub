# lego_slm 使用与 Ollama 运行手册

> 整理日期：2026-12-17  
> 适用版本：`release` 分支，HEAD `3578fe9`  
> 定位：本文把“模型怎么用、Ollama 怎么接、模型怎么抓取/下载、怎么验证、怎么打包”串成一套可照做的流程。

---

## 0. 先分清两层

| 层 | 是什么 | 要不要 Ollama |
| --- | --- | --- |
| `lego_slm` 难度路由器 | 轻量 Python 模型，判断任务该派 **1 个块**还是 **3 个块** | **不需要** |
| Ollama 小模型 | 真正生成答案的本地大模型，作为积木块后端和答案融合器 | **需要** |

一句话：**路由器决定“派几个帮手”，Ollama 提供“帮手的大脑”。**

- 路由器核心：10 维手工特征 + 逻辑回归 + 阈值 `0.443` + 规则护栏一票否决。
- 当前权威泛化指标：v12 冻结集 `48/50 = 96%`，日常误触发 `0/28`。
- 它不是生成式大模型，不能单独写文章/写代码；生成靠 Ollama 的 `qwen2.5:3b` 等模型。

---

## 1. 环境准备

### 1.1 Python

项目只用 Python 标准库，无需 `pip install`。

```bash
python --version
```

本机实测：`Python 3.13.14`。

### 1.2 Ollama

本机已查到：

```bash
ollama --version
# ollama version is 0.40.22

ollama list
```

当前已装模型：

- `qwen2.5:3b`（1.9 GB）——默认主力小模型
- `qwen3:0.6b`（522 MB）——默认校验块
- `qwen3:4b`（2.5 GB）——备选主力
- `qwen3.5:27b` / `qwen3.8:27b`（各 17 GB）——大模型对照/裁判，日常不用
- `qwen4:latest`（36 GB）——项目默认不调用

若 Ollama 服务未运行，需先启动（管理员终端执行）：

```bash
ollama serve
```

服务默认地址：`http://127.0.0.1:11434`

---

## 2. 只用路由器（不启动 Ollama）

适合接入你自己的系统，只想知道“该走简单通道还是复杂通道”。

```python
from lego_slm.difficulty import DifficultyModel

m = DifficultyModel.load()

task = "查询资料、核对数据并输出总结"
n = m.predict_n(task)          # 1 = 单块/日常；3 = 三块组合/复杂
score = m.score(task)          # 复杂度分数，阈值 0.443
info = m.intervene(task)       # 审计信息：裸判、终判、护栏原因

print(n, score)
print(info)
```

输出含义：

- `predict_n() == 1`：日常/简单任务，派 1 个块。
- `predict_n() == 3`：复杂/多步骤任务，派 3 个块。
- `score >= 0.443` 倾向复杂；护栏会把“假组合”一票否决回 1 块。
- `intervene()` 可看到裸判、终判和护栏理由，方便审计。

---

## 3. 用 Ollama 跑完整流水线

### 3.1 项目怎么调 Ollama

`lego_slm/ollama_block.py` 把 Ollama 包装成积木块：

- `available_models()`：访问 `/api/tags` 抓取已安装模型列表。
- `build_real_blocks(endpoint)`：自动选模型：
  - 通用块/代码块：优先 `qwen2.5:3b`，其次 `qwen3:4b`，兜底 `qwen3:0.6b`
  - 校验块：优先 `qwen3:0.6b`
- `make_ollama_infer()`：POST 到 `/api/generate`，取 JSON 里的 `response` 字段当答案。

请求参数固定为：

```json
{
  "model": "qwen2.5:3b",
  "prompt": "...",
  "stream": false,
  "think": false,
  "options": { "temperature": 0.2, "num_predict": 512 }
}
```

`fusion.py` 的 `ModelFuser` 默认用 `qwen2.5:3b` 把多路答案融合为最终答案，并剥掉“最终答案：”“好的，”等残留。

### 3.2 完整调用示例

```python
from lego_slm.ollama_block import build_real_blocks
from lego_slm.orchestrator import Orchestrator

ENDPOINT = "http://127.0.0.1:11434/api/generate"

blocks = build_real_blocks(ENDPOINT)
orch = Orchestrator(
    blocks,
    learned=True,      # 用训练好的难度路由器决定 1/3 块
    use_fusion=True,   # 复杂任务用 qwen2.5:3b 融合答案
)

task = "请检索资料、总结要点并校验结论，然后写一段代码做自动汇总"
plan, results, final = orch.run(task)

print("模式:", plan.mode)
print("激活块:", plan.selected)
print("算力单位:", plan.cost_units)
print(final)
```

### 3.3 快速演示

```bash
python -m lego_slm.demo
```

该 demo 默认 `learned=True`，会加载难度模型，展示简单任务走单块、复杂任务走多块，并打印最终答案。

---

## 4. Ollama 怎么用：命令与“抓取”

### 4.1 如果你说的“抓取”是下载模型

```bash
ollama pull qwen2.5:3b      # 下载主力小模型
ollama pull qwen3:0.6b      # 下载校验块
ollama pull qwen3:4b        # 备选
ollama list                 # 查看已下载
ollama run qwen2.5:3b       # 命令行直接对话测试
```

### 4.2 如果你说的“抓取”是取模型回答

项目里已经封装好，直接调 `make_ollama_infer()` 即可。手动测试也可以：

```bash
curl http://127.0.0.1:11434/api/generate \
  -d '{"model":"qwen2.5:3b","prompt":"你好","stream":false,"think":false}'
```

返回 JSON 中的 `response` 字段就是模型回答。

### 4.3 如果你说的“抓取”是爬网页

本项目没有爬虫模块。`benchmark_results.json` 是随仓库提交的历史真实答案快照，用来做输出审计，不是运行时抓取的。

---

## 5. 验证模型没退化

```bash
python lego_slm/ci_check.py                  # 完整 CI：回归 + 审计 + 漂移 + 冻结集
python -m lego_slm.test_regression           # 只跑回归
python -m lego_slm.evaluate_frozen --v12     # 权威泛化口径
```

实测结果（2026-12-17）：

| 检查 | 结果 |
| --- | --- |
| 边界案例 | 15/15 |
| 标注集一致性 | 74/74 |
| 融合输出审计 | 6/6 干净 |
| 双侧余量 | 日常 0.275 / 复杂 0.283 |
| 冻结集 v12 | 48/50 = 96%，日常误触发 0/28 |
| 模型 md5 | `caa6a43195186e4a685438af8053a6c5` |

v12 有两条 `[MISS]`：L37（0.441）、L38（0.424），都只差一点到阈值 0.443。它们是真实边界案例，按纪律未据其结果改模型，不是程序报错。

---

## 6. 新增数据后重训

只有在新增人工标注样本时才需要重训：

```bash
python -m lego_slm.train_router
```

重训脚本带护栏：阈值变动超过 0.10 会回滚；重训后必须重跑：

```bash
python lego_slm/ci_check.py
```

不要直接手改 `difficulty_model.json` / `labels.json` / 词表；冻结集绝不能被训练或调参脚本读取。

---

## 7. 打包交付

最新压缩包：

```
C:\Users\Administrator\Desktop\128\lego_slm_模型_20261217.zip
```

- 共 123 个文件，约 556 KB
- 排除：`.git`、`_backup_*`、`__pycache__`、`*.zip`
- 已验证：解压后跑 `ci_check.py`、`test_regression`、`evaluate_frozen --v12` 全部退出码 0
- 包内 `difficulty_model.json` md5 与基线一致

旧包 `lego_slm_模型_20261210.zip` 保留未动。

---

## 8. 仓库与分支

远端：`https://github.com/herusong88/wt_hub.git`

| 分支 | HEAD | 用途 |
| --- | --- | --- |
| `main` | `a8889aa` | 主分支 |
| `release` | `3578fe9` | 发布分支，含 CI 报告、全量回归、diff 归档 |
| `clean-master` | `b804a0a` | 干净历史分支 |

本地与远端均已同步，无未推送提交。

---

## 9. 常见问题

**Q：这个模型还要训练多久？**  
A：不用再等。核心模型已完成并通过全部回归；后续只是工程接入（API/界面/业务系统）。

**Q：只用路由器需要装大模型吗？**  
A：不需要。它是纯 Python 规则+模型，只有要生成答案时才需要 Ollama。

**Q：v12 为什么不是 100%？**  
A：50 题错了 2 题，都是非常接近阈值的复杂任务；保留它们是纪律要求，避免照着考题改答案导致过拟合。

**Q：日常误触发为 0 是什么意思？**  
A：没有把简单任务错误地派成 3 个块，这是比“总分更高”更重要的安全指标。

**Q：切换领域能用吗？**  
A：当前词典和特征面向中文通用任务。换全新领域需要补标注样本并重训，不能直接拿去判定专业领域任务。
