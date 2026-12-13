# When Should an Agent Stop Repeating an Old Decision?

本稿面向软件智能体的程序性记忆。主要事实依据为[研究协议](MEMORY_INNOVATION.md)、[实现](cognivm/correction_memory.py)、[先导检索逐题记录](research/records/public-eval-held.json)、[公开研究表](practical/study/PUBLIC.md)、[结构化工作流表](practical/study/TRIALS.md)、[开发用例](practical/results/rows.jsonl)和[有限撤回核验](practical/study/oracle.json)。投稿前需人工核实最近工作的等价性与优先权。

## 题目候选

| English | 中文毕业论文题目 |
| --- | --- |
| When Should an Agent Stop Repeating an Old Decision? | 智能体跨会话记忆中的旧决策抑制与纠正研究 |
| Revising Procedural Memory with Session-Level Evidence | 基于会话级证据的智能体程序记忆修正方法 |
| What Survives a Correction? Evaluating Scoped Memory for Coding Agents | 面向编程智能体的作用域记忆更新与撤回评测 |

## Abstract

Agents may retrieve a procedure that a user has explicitly replaced. We study the conditions under which a local memory system can exclude an obsolete choice and recover earlier evidence after withdrawal. Our register groups observations by entity, slot, modality and domain, counts support from distinct sessions, and gives explicit corrections priority over ordinary observations. A lexical filter selects applicable procedures for a prompt. We evaluate state transitions separately from the retrieval of annotated conversational evidence. In a LongMemEval-S pilot, a single-slot projection of correction cues and stemmed BM25 covered every gold session for the same 319 of 379 held questions. The projection increased median index construction plus retrieval time from 15.06 to 22.83 ms. In 20 development fixtures, the register matched the expected value or silence in all cases, compared with 12 for a last-write baseline that ignored expiry and returned all entities. These fixtures informed the implementation. Our evidence supports a local contract for typed updates. The usefulness of automatic event extraction and the effect on real developer behavior remain open.

## 中文摘要

编程助手可以同时找回当前规则和已废弃的旧规则。本文研究明确纠正何时足以替换旧值，以及撤回纠正后如何恢复先前证据。我们按作用域组织事件，普通观察按不同会话计票，明确纠正可立即生效。LongMemEval-S 先导测试显示，把所有显式改口投影到一个槽位，没有提高相对同词形 BM25 的证据找齐率，反而增加建库和检索耗时。结构化开发样例表明，区分一次性指令、常态偏好和作用域可以改变注入内容。现有验证覆盖程序记忆状态与会话检索，实际用户收益和模型执行效果仍待验证。

## 1. Introduction and contributions

开发者先用 Black，后来改用 Ruff，撤回决定后又需要原设置。历史相关性、当前适用性和撤回后的可恢复性分别回答不同问题。以一次真实的本地演示开篇，说明哪个状态会改变下一次模型输入。

1. **问题定义。** 区分“召回过一条证据”和“只注入当前有效的做法”。同时报告漏取、旧值混入和应该沉默时的误注入。
2. **算法与实现。** 将会话支持、明确取代、到期和撤回定义为同一作用域事件流上的确定性操作，给出单值性和重放条件，并接入 CogniVM。
3. **双轨评测。** 同时给出公开对话证据的逐题配对结果、结构化开发任务以及消融与成本，保留公开先导实验中无净增益的结果。

## 2. Related work

[LongMemEval](https://github.com/xiaowu0162/LongMemEval)涵盖长期对话中的更新、时间和拒答问题。[PrefEval](https://arxiv.org/abs/2502.09597)研究长上下文偏好遵守，[HorizonBench](https://arxiv.org/abs/2604.17283)研究偏好随时间变化。已有关联工作的存在使“能记住偏好”本身不足以主张首创。与 Mem0、Zep、Letta 的比较限于机制讨论，逐版本功能和同等形式化保证需人工核实。复现实验中的 Summary 是抽取式代表，未运行这些产品。

## 3. Problem formulation

设作用域 `s=(entity, slot, modality, domain)`，事件 `e=(id, session, s, value, kind, t, expiry)`。输入是按到达顺序排列、可用唯一 ID 撤回的事件。`H_s` 表示该作用域的历史。`R(q,s,t)` 返回查询时选中的程序值。给定期望集合 `G` 与禁用集合 `F`，分别报告命中、`R ∩ F ≠ ∅` 和严格集合一致 `R = G`。当 `G` 为空时，正确输出为空。标注为过期、错误实体和已替换的值应分别计错，避免混淆成一种故障。

开放对话轨以问题 `q`、按序用户发言和会话位置作为检索输入。`G_q` 是离线计分时从 `answer_session_ids` 得到的会话集合，`All@k = mean 1[G_q ⊆ top_k(q)]`。只要读到旧值和新值的来源，检索器就可能命中这项指标。它无法判断下游最终执行哪一条规则。

## 4. Method and guarantees

### 4.1 作用域内的修正

`S_v` 为值 `v` 的不同支持会话，`C_v` 为纠正证据，`D_v` 为反证。默认普通断言需要两个不同会话。明确纠正可以跳过支持门槛，并使竞争旧值失去资格。临时记录在到期时刻失效。论证以实现支持的确定性事件语义为准。先导样例单独使用门槛一。

```text
observe(e)   → 将来源加入 H_s，更新该作用域的支持与反证
resolve(s,t) → 去除过期、反证超限和支持不足的值，按固定优先顺序至多保留一项
recall(q,t)  → 仅在目标实体、模态和领域内匹配有效值，按词面证据排序
revoke(id)   → 去掉指定来源，用保留事件的原顺序恢复该作用域
```

**单值性。** 对固定 `s,t`，候选为空则返回空。否则确定性优先顺序只选一个获胜值。随后查询筛选只能减少候选。同一槽位在不同实体或领域可有不同值。对同值重复断言，向支持集合再次插入同一会话不会改变其基数。这条结论仅针对支持数。

**撤回语义。** 假设完整来源历史、稳定作用域、唯一 ID、相同查询时钟和相同初始条件。若撤回后用同一转移函数按原序重放 `H_s` 中保留事件，则与从未写入该事件的反事实执行得到相同局部值。证明对保留前缀长度归纳即可。外部摘要、下游生成和推断残留不属于该保证。

### 4.2 复杂度

令 `E_s` 为一个作用域的事件数，`D_s` 为其中的长期值数，`O_s` 为临时覆盖数，`W` 为查询词数，`K` 为召回上限。当前实现写入长期事件时只更新该作用域的获胜值和支持集合，开销为均摊 `O(D_s)`，临时覆盖为 `O(1)`。撤回需要从该作用域的剩余事件按顺序重放，开销为 `O(E_s D_s)` 的保守上界。查询先由倒排词项找到候选作用域，再对可见值复核，开销为 `O(W + K log K + C)`，其中 `C` 是命中的槽位数。空间为 `O(E + D + O)`，其中 `E` 是全库事件数、`D` 是长期值数、`O` 是临时覆盖数。`practical/study/oracle.json` 只验证了短历史和一个槽位，不能把这些上界外推到大规模服务。

## 5. Experiments

### 5.1 公开数据先导实验

[固定输入](memeval/data.py)使用 LongMemEval-S cleaned。排除拒答题后，按题号 SHA-256 大端整数模 5 取余，零为开发，其余为留出。[开发集](research/records/public-eval-dev.json)有 91 题，[留出集](research/records/public-eval-held.json)有 379 题。该划分曾用于本仓库历史研究，结论按探索性结果解释。按题隔离并不等价于按用户隔离。

先导投影只从用户文本识别提示词，将匹配的原文作为同一槽位的竞争值。查询重叠时，来源会话获得额外词法分数。`StemBM25` 正好去掉这项投影，构成直接消融。完整上下文保留所有会话，没有前五排名。表内为题数，末列取各行 `timing_ns` 的中位数除以一百万，计入建库与查询。

| 方法 | All@1 | All@3 | All@5 | All@10 | 中位 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| FullContext | — | — | — | — | — |
| Summary | 80 | 196 | 219 | 249 | 16.6611 |
| BM25 | 104 | 289 | 311 | 338 | 11.3151 |
| StemBM25，去掉投影 | 104 | 298 | 319 | 346 | 15.0582 |
| 单槽纠正投影 | 104 | 298 | 319 | 346 | 22.8305 |

逐题比较 All@5 时，投影与 StemBM25 同时命中 319 题，同时遗漏 60 题，没有不一致样本。这只说明命中向量一致。知识更新均为 60/61，单会话偏好均为 19/24，时间推理均为 77/102。将多个主题塞进同一个槽位会丢失早期证据，这是机制层面的可能解释。该实验尚未单独识别失败的因果来源。

### 5.2 开发样例与反例

[开发日志](practical/results/summary.json)中，支持门槛一的寄存器有 20/20 预期命中和 20/20 无禁用值，末次写入为 12/20 与 8/20。平均值字符数为 5.7 与 8.0。原始字段 `*_tokens` 只按字符求和。20 行耗时最大值分别为 152900 与 3800 ns，含建库与写入。它们不足以估计稳定的尾部查询延迟。样例已参与词形修正，不能推断总体准确率。

**案例。** [noise-1、entity-1、plan-1](practical/results/rows.jsonl) 展示了三个不同结论。两次确认 Black 后出现一次 Prettier，寄存器保留 Black，基线取了 Prettier。另一个人的 `warm` 与本人 `terse` 并存时，基线命中但混入了错误实体。REST→gRPC→REST 的两次明确改口中，两者都成功。反转本身不足以证明优于简单策略。

### 5.3 主实验、消融与开销

主表由 `practical/study/PUBLIC.md` 和 `practical/study/TRIALS.md` 给出。公开轨的 Register 与 LatestCue 在 1,997 个问题的 top-five 集合上完全一致，LongMemEval-S held All@5 均为 319/379，LoCoMo All@5 均为 1,189。结构化工作流中 Register 为 39/48 严格一致、污染 3/48，作用域和 TTL 匹配的 LastWrite 为 35/48、污染 10/48。Register 平均注入 4.08 个 cl100k_base token，读 p50/p99 为 37.25/95.40 微秒，写 p50/p99 为 44.90/583.80 微秒。上述数值来自落盘原始记录，属于固定模拟，不代表用户研究。凡涉及显示器、模型阅读、网络费用和重试的端到端成本，都需要独立链路测量。

## 6. Limitations and ethics

程序槽位和作用域错误会把本来兼容的规则当成冲突。短语提示词对反讽、口语和无词面重合的同义改写尤其脆弱。保留来源会增加历史存储与隐私负担。真实部署应让用户查看和撤回选中来源，明确外部日志和派生数据的保留期限。真实任务研究需要参与者同意，仅记录必要的纠正计数、任务结果与延迟，不收集项目原文。每周三次痛点、连续一周或五个真实任务的体感收益均尚未实证。

## 7. Rebuttal and defense

| 质疑 | 可核验的回答 |
| --- | --- |
| 只是末次写入吗？ | 普通观察按不同会话累计。用 `noise-1` 展示分歧，用 `plan-1` 展示相同结果。 |
| 只是一个规则抽取器吗？ | 分离事件识别和事件生效。理论条件从已确定类型的事件开始。 |
| 为何公开基准没有提升？ | 配对结果完全相同。报告更高的时间开销和单槽方案的局限，保留负结果。 |
| 是否借助答案排序？ | [先导实现](memeval/public_eval.py)将提问、用户发言和次序交给排序器，随后才用标签计分。 |
| 是否用错误的 token 估计得出节省？ | 开发日志只报告字符，公开先导只报告排序和耗时。主表注明分词器与格式。 |
| 支持阈值是否挑过？ | 开发门槛一与默认门槛二分表解释。开发样例不参与独立泛化结论。 |
| 删除后能否保证全系统没有残留？ | 重放性质只保证本地状态。下游输出、外部摘要和推断链另行审计。 |
| 普通开发者真的愿意用吗？ | 演示验证行为，不代表用户研究。[审稿复盘](REVIEW.md)列出真实任务对照所需证据。 |

<details>
<summary>附录 · 历史研究中的标签定义检查</summary>

[历史研究](memeval/ARTIFACT.md)将完整的答案会话 ID 与更窄的用户轮次标记做了核对。主文沿用会话 ID 口径。

<!-- table:Labels -->
| Scope | n | Same labels | Nonempty different | Empty tags | Full hits |
| --- | --- | --- | --- | --- | --- |
| held | 379 | 311 | 27 | 41 | 379 |
| all | 470 | 387 | 32 | 51 | 470 |
<!-- endtable -->

</details>
