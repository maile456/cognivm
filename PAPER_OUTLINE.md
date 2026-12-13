# How Much Can Reweighting Repeated Evidence Repair in Conversational Memory?

面向 SIGIR 的英文论文与中文毕业设计大纲。研究范围为长对话记忆的会话检索。所有性能数字从本仓库原始记录计算。主检验未支持优于同词形 BM25 的假说。后续理论与误差诊断均在看到主结果后形成。与最接近工作的区别和首创性仍需人工核实。

## 题目候选

1. **How Much Can Reweighting Repeated Evidence Repair in Conversational Memory?**
2. **Certifying the Limits of Diminishing Returns in Long-Term Conversation Retrieval**
3. **When Repetition Changes Recall in Agent Memory**

中文毕业设计题目为《面向智能体长期对话记忆的重复证据计量与会话检索稳定性研究》。

## Abstract

Repeated mentions of a fact can reinforce useful evidence or simply repeat an earlier exchange. How much retrieval error can an agent correct by changing the value assigned to repetition? We represent each session by the weighted distribution of the number of distinct turns that jointly cover a subset of query cues. This representation permits exact tests of top-k membership under every shared nondecreasing concave reward for repeated support. We derive a switching threshold, provide checkable witnesses for retrieval failures, and evaluate the representation on LongMemEval-S and a text-only session projection of LoCoMo. In the prespecified comparison on 379 held questions from LongMemEval-S, our frozen scoring rule retrieves all annotated sessions in the top five for 315 questions, compared with 319 for a lexical baseline using the same normalization (two-sided exact McNemar p = 0.21875). A subsequent analysis shows that even a gold-informed choice of reward for each question can recover only five of the 64 misses. In LoCoMo it can recover 30 of 332. These bounds hold for the fixed cue representation and tie order. They identify when changing the treatment of repetition can affect evidence coverage and when a different representation or retrieval budget is necessary. We release per-query traces, independently checkable certificates, and a CPU reproduction pipeline.

## 中文摘要草稿

同一段对话中，多次出现的线索既可能来自不同经历，也可能只是一句话的重复。本文研究在证据表示固定时，调整重复出现的边际收益最多能修复多少检索错误。对每个问题，统计每组线索在同一会话内由多少条不同发言共同支持，将线索组合的权重按支持数汇总。该分布能给出前 k 集合在全体共享的非递减凹收益函数下保持不变的充要条件，以及使集合变化的最小混合比例下确界。LongMemEval-S 自划留出集共 379 题，冻结检索器在前五条会话中找齐 315 题的全部证据，同词形 BM25 找齐 319 题。主比较未表明检索精度提升。事后误差分析发现，即便按金标逐题选择最有利的收益函数，两套公开语料仍分别有 59 个留出错误和 302 个 LoCoMo 错误无法靠这一调整修复。论文给出逐题证明及独立校验程序，并区分集合稳定、证据覆盖和阅读答案三个层面的评测。

## 1. Introduction

**开篇例子。** 用户在一条发言里说五月去了奥斯陆。另一段记录把五月和奥斯陆放在两个不同故事中。整会话词袋可能合并两段经历。逐轮最大值可能忽略散布的补充证据。逐轮相加又可能过度奖励反复讲述。研究问题是，在同轮支持这一可检验的定义下，如何判断特定一次漏检还有没有可能通过重新计权修复？

**研究问题。** RQ1 检验冻结得分的证据找齐率。RQ2 测量重复支持收益变化时，集合何时发生切换。RQ3 检验每个错误是否能被任意容许的收益曲线修复。只有 RQ1 的指定主比较属于事前检验。RQ2 和 RQ3 为事后诊断。

### Core contributions

1. **可复查的证据表示。** 给出按共同支持发言数汇总线索子集质量的表示。以位图交集计算，逐题对照直接组合枚举。支持数分布足以重建全部容许收益函数下的会话分数。
2. **同一表示上的可修复性判据。** 导出前五集合稳定的充要条件、严格处理平局的切换下界、容量与支配反证，以及由截断曲线构成的可行解。对一般输入允许返回未决，公开样本的结论附独立证明检查。
3. **公开数据上的负结果与可复现诊断。** 报告冻结主检验、跨语料复测、消融和相同预算的结果。对全部 406 个漏检实例逐题判定。这一数字合计 LongMemEval 的 470 题全量和 LoCoMo 的 1,527 题，不重复加入留出集。

## 2. Related Work

- [LongMemEval](https://openreview.net/forum?id=wIonk5yTDq) 和 [LoCoMo](https://aclanthology.org/2024.acl-long.747/) 提供长期对话基准。本文明确公布证据会话投影、排除项和自己的留出划分，避免混用原论文回答指标。
- [MemGPT](https://arxiv.org/abs/2310.08560)、[Mem0](https://arxiv.org/abs/2504.19413)、[Zep](https://arxiv.org/abs/2501.13956)、[A-MEM](https://arxiv.org/abs/2502.12110) 和 [HippoRAG](https://arxiv.org/abs/2405.14831) 对应管理、抽取、时间组织和关联检索。论文将这些机制归为背景。实验中的抽取摘要只代表一种低成本方案。
- 最接近的对照包括[词项邻近检索](https://www.microsoft.com/en-us/research/publication/how-good-is-a-span-of-terms-exploiting-proximity-to-improve-web-retrieval/)、[逐轮词法与向量检索](https://arxiv.org/abs/2606.04194)、[检索证据充分性](https://arxiv.org/abs/2610.09348)以及 [ContextFact](https://arxiv.org/abs/2611.29155)。写作时逐一比较检索单位、是否要求同次发言、是否能对固定支持分布给出带见证的全族边界。后几篇以预印本页为依据，最终发表状态及是否已有等价结论需人工核实。
- [增凹序](https://arxiv.org/abs/2402.13355)与[鲁棒序数回归](https://link.springer.com/article/10.1007/s10994-013-5365-4)提供理论背景。凹函数分解、线性支配和 Bernstein 基均为既有工具。本文的创新候选集中在如何将它们用于同轮线索支持分布的逐题检索诊断。

## 3. Problem formulation

设历史为 N 个有序会话，每个会话含不同发言序列 U_s。LongMemEval 的排序只用用户发言，LoCoMo 的投影保留双方发言。会话内按原始字符串相等去重。令问题为 q，金标会话集合为 G，取 k=5。排名器读取 q 与会话文本，所有金标字段、日期、题型和带标记的会话 ID 均在接口之外。交付给阅读器的会话保留原文中的双方发言。

对固定证据表示 H、同分顺序和收益函数 f，T_k(H,f) 表示前 k 会话集合。主指标为平均 1[G⊆T_k]。事后可修复性指存在容许的 f 使 G⊆T_k(H,f)。逐题 oracle 允许以金标挑选 f，给出这个函数族内任何部署策略的覆盖上界。

**假设与边界。** 所有会话共用一个函数，不允许逐会话自由改分。会话位置从零开始，同分时位置较大者优先。答案是否真实、是否仍有效、会话内能否读到对应文字、跨会话能否完成推理，均需额外证据。

## 4. Method

### 4.1 同一次发言支持的线索

对问题做与 StemBM25 共用的英文后缀归一化。在语料出现的不同词项中选会话频率最低的至多 m=16 个，平频按词典序。设 df_t 是包含 t 的会话数。令 Q 为入选线索集，C 是其非空子集。

    odds(t) = (N − df_t + 0.5) / (df_t + 0.5)
    w(C) = product of odds(t) for t in C
    r_s(C) = number of distinct turns u in U_s with C ⊆ terms(u)
    H_s(r) = sum of w(C) over subsets with r_s(C) = r, r ≥ 1
    S_f(s) = sum over r of H_s(r) f(r)

非空子集的归一化常数是 ∏(1+odds(t))−1，对同题排序没有影响。没有可用线索时所有分数为零。冻结得分使用 p=1/2，每条不同发言独立保留，至少一条见证保留的概率为 1−(1−p)^r。按 f(1)=1 归一化得到 f₀(r)=2(1−2⁻ʳ)。独立保留是建模约定，数据没有测量人类遗忘率。

### 4.2 精确计算

    for each session s:
        keep the empty-subset mass separately
        for each cue t:
            skip the cue, keeping surviving turn sets
            take the cue, intersecting surviving sets with posting(t)
            include the singleton from the previous empty-subset mass
            discard empty intersections, add weights for equal surviving sets
        sum state mass by number of surviving turns
    rank by the frozen score, breaking ties by position
    compare the selected set with every capped linear score
    for a miss, attempt a capacity proof, a forced comparison or a repair
    if unresolved, test a joint contradiction and retain unresolved cases

取词与跳过的整数因子分别为 2(N−df_t)+1 和 2df_t+1。乘上全题共同分母后可用整数计算，未出现的词仍要乘跳过因子。由于两个相同支持集合与任意后续词项求交的结果相同，可以逐步合并。直接枚举的核查覆盖 [64,767 个问题会话对](research/records/65-enumeration.json)。

### 4.3 理论性质与证明路线

**命题一。** 固定 H。容许函数满足 f(0)=0、f(1)=1，且离散边际 Δ_j 非负、不增。最大支持数为 R，令 Δ_{R+1}=0。则 f=Σ_j(Δ_j−Δ_{j+1}) min(r,j)，权重非负且和为一。每个截断函数都是容许函数。若各截断都选同一集合，任一选中会话与未选会话在每个截断得分上都满足所需的弱或严格不等式，凸组合保留这些关系。反向直接取使集合不同的截断。内部顺序仍可变。所有得分为零时按固定次序处理。

**命题二。** 考虑 (1−a)f₀+a g。对任何跨界会话对，令原领先差为 D，某截断曲线下领先差为 E。若 E<0 或 E=0 且平局时未入选者占优，边界下确界是 D/(D−E)。枚举跨界对和截断点取最小值。若平局有利于原入选者，严格越过边界才发生变化。权重变化和对话文本编辑没有一一对应关系。

**命题三。** 金标集 G 留下 k−|G| 个非金标位置。若 |G|>k，容量不足。某非金标在所有截断中都排在一个固定金标前时，它必占一位。必占者超过空位数即可排除可行性。若恰好填满空位，另两项非金标减金标的跨界差向量 A、B 满足 tA+(1−t)B 逐分量严格为正，0<t<1，至少有一项将抢占额外位置。若其中一项在平局时胜出，逐分量非负也足够。用有理数记录 t。找到能找齐的具体截断时直接记录其编号。其余实例允许返回未决。[详细证明与复杂度](MEMORY_INNOVATION.md)和[独立校验器](memeval/check_proofs.py)一并公开。

### 4.4 复杂度

每会话最多 L 条不同发言，某步非空状态数 U≤min(2^m−1,2^L−1)。词项索引建好后，按单位位图和整数运算计，质量计算需要 O(NmU) 次状态操作和 O(U) 个临时状态。稠密直方图需 O(NR) 存储。精确认证需要 O(RN log N) 的排序，边界扫描另需 O(Rk(N−k)) 次会话对比较。诊断阶段若比较对数为 P≤(N−|G|)|G|，两项联合排除最坏 O(RP²)。位图长度依赖 L，质量整数需 O(m log(N+1)) 位，冻结精确分数另需 O(R) 位。指数最坏情形和 16 词上限均应在答辩说明。

## 5. Experimental setup

- 从 [LongMemEval-S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) 的 500 题排除 30 个拒答题。以 SHA-256(question_id) 大端整数模 5 为零划出 91 题开发集，余下 379 题留出。划分是本研究定义的。开发集只比较 18 组参数，按 All@5、All@10、All@1 再按循环顺序决胜。初版 78/91，BM25 为 79/91。加入独立保留和后缀归一后选中的版本为 81/91，StemBM25 为 80/91。主检验以留出集为准。
- [LoCoMo](https://github.com/snap-research/locomo) 有 1,986 题，排除第 5 类 446 题、空证据 4 题、无法按原始 ID 完整定位的 9 题。剩余 1,527 题来自 10 个对话。用精确轮次 ID 投影到会话，去掉图片、说明文字、日期和说话人元数据。这里仅评估文本会话证据。
- 本地 CPU 运行。方法顺序随机种子 811。基础对照为完整历史、朴素 BM25 检索、两轮抽取摘要、逐轮 BM25、同词形 BM25 和逐轮 MiniLM 最大余弦。抽取摘要按与会话质心的相似度选两句，没有复现 Mem0 服务。使用设备、文件校验和、算法参数及其排除项均见[复现指南](memeval/ARTIFACT.md)。
- 主指标按 answer_session_ids 计算。对照口径另用用户 has_answer 且 ID 包含 answer 的非空集合。留出集 41 题没有此类标注，另有 27 题与原金标不同。报告两者分母，严禁把 338 题的结果直接和 379 题比较。
- 同一预算下按排名尽量放入完整会话，放不下时跳过。每会话独立用 cl100k_base 计数，包含双方角色名和换行，不含阅读器问题及提示词。另用两套抽取模型共享相同问题和截断规则测回答敏感性。

## 6. Results

所有内嵌表从[归档记录](memeval/results/sha256.json)和[表格生成器](memeval/report.py)产生。All@k 数值均为题数。Held 分母 379，全量为 470，LoCoMo 为 1,527。完整历史保留全部会话，因此证据找齐上限是 379/379 和 470/470。完整历史没有前五名次。

### 6.1 检索对照

<!-- table:Retrieval -->
| Method | Held All@3 | Held All@5 | Held All@10 | All@5 /470 | LoCoMo @3 | LoCoMo @5 | LoCoMo @10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Summary | 196 | 219 | 249 | 273 | 427 | 548 | 753 |
| BM25 | 289 | 311 | 338 | 390 | 1078 | 1158 | 1275 |
| TurnBM25 | 278 | 303 | 331 | 379 | 1029 | 1121 | 1259 |
| StemBM25 | 298 | 319 | 346 | 399 | 1102 | 1188 | 1297 |
| MiniLM | 281 | 323 | 355 | 401 | 696 | 845 | 1076 |
| Witness | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
<!-- endtable -->

<!-- table:Paired -->
| Reference | Witness wins | Ties | Losses | Exact p | Any@5 | Tag@5 /338 |
| --- | --- | --- | --- | --- | --- | --- |
| Summary | 101 | 273 | 5 | 2.6256e-24 | 324 | 187 |
| BM25 | 11 | 361 | 7 | 0.480682 | 361 | 281 |
| TurnBM25 | 17 | 357 | 5 | 0.0169005 | 358 | 273 |
| StemBM25 | 1 | 373 | 5 | 0.21875 | 364 | 287 |
| MiniLM | 22 | 327 | 30 | 0.33175 | 367 | 287 |
| Witness | 0 | 379 | 0 | 1 | 363 | 283 |
<!-- endtable -->

第二张表的 Any@5 和 Tag@5 属于相应行的方法。预先指定的 StemBM25 配对结果为 1 胜、373 平、5 负。双侧精确检验在六个不一致样本中计算 2·(1+6)/64=0.21875。样本相关性可能削弱独立性假设。缺少显著性不构成等效性证据。MiniLM 的留出找齐数 323 已超过这套固定 H 逐题择优时的可达上界 320，因此仅改计权规则无法追平这项观测。

<!-- table:Groups -->
| Held group | n | Summary | BM25 | TurnBM25 | StemBM25 | MiniLM | Witness |
| --- | --- | --- | --- | --- | --- | --- | --- |
| knowledge-update | 61 | 38 | 60 | 60 | 60 | 60 | 59 |
| multi-session | 103 | 44 | 69 | 62 | 76 | 79 | 72 |
| single-session-assistant | 45 | 40 | 42 | 42 | 43 | 42 | 43 |
| single-session-preference | 24 | 13 | 17 | 18 | 19 | 23 | 19 |
| single-session-user | 44 | 35 | 44 | 44 | 44 | 43 | 44 |
| temporal-reasoning | 102 | 49 | 79 | 77 | 77 | 76 | 78 |
<!-- endtable -->

知识更新和时间推理方向不同。后者比 StemBM25 多一题，比普通 BM25 少一题。多个分组和 k 值均作为描述性分析，未作多重比较校正。

**留出集重叠检查。** 问句按大小写和空白规范化后无跨集重复。会话另按完整、按序的角色与原文列表计算摘要，忽略 ID 和标注。379 题中有 377 题与开发集共享至少一个会话，50 题的金标会话也出现在开发集的任意位置。剔除这 50 题的事后检查中，剩余 329 题的 Witness、StemBM25、MiniLM 分别找齐 283、287、291 题。Witness 的可达上限为 288 题。所有 6 个主比较分歧仍在。该检查没有排除重复干扰会话或语义改写。此处仅以问题 ID 隔离开发与评测，不能据此推论对全新用户或独立历史的泛化。见[重叠检查](memeval/overlap.py)。

### 6.2 消融

<!-- table:Ablation -->
| Method | Held All@3 | Held All@5 | Held All@10 | All@5 /470 | LoCoMo @3 | LoCoMo @5 | LoCoMo @10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v0 | 285 | 306 | 331 | 384 | 1062 | 1138 | 1261 |
| NoStem | 285 | 306 | 335 | 385 | 1077 | 1160 | 1272 |
| NoDistinct | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
| Uniform | 273 | 307 | 341 | 387 | 1029 | 1137 | 1281 |
| NoRetention | 286 | 313 | 336 | 394 | 1087 | 1178 | 1288 |
| SessionPool | 284 | 310 | 338 | 391 | 1053 | 1155 | 1282 |
| TurnSum | 288 | 317 | 344 | 398 | 1093 | 1192 | 1305 |
| TurnMax | 287 | 312 | 338 | 392 | 1073 | 1169 | 1278 |
| Witness | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
<!-- endtable -->

v0 为原始同轮并集。NoStem 去掉后缀归一，NoDistinct 取消原文折叠，Uniform 改为等赔率，NoRetention 把保留率设为 1。SessionPool 允许跨轮拼接。TurnSum 与 TurnMax 按发言求和或取最大值。取消去重在自然数据上的 All@5 没有改变。TurnSum 在留出集中多找齐两题，在 LoCoMo 的 All@10 也更高。数据没有支持各模块均能提升精度的说法。

### 6.3 预算与延迟

<!-- table:Cost -->
| Method | Mean tokens | 8,192 | 16,384 | Build p50 ms | Build p95 ms | Query p50 ms | Query p95 ms | Print p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full | 104079.8 | — | — | — | — | — | — | 0.4504 |
| Summary | 12529.1 | 190 | 229 | 5.9799 | 10.3649 | 0.0728 | 0.1475 | — |
| BM25 | 13136.8 | 268 | 316 | 4.0050 | 7.1219 | 0.0826 | 0.1711 | — |
| TurnBM25 | 12892.0 | 262 | 310 | 4.0975 | 7.3008 | 0.2633 | 0.5146 | — |
| StemBM25 | 13271.9 | 275 | 323 | 5.3898 | 9.2563 | 0.0882 | 0.1715 | — |
| MiniLM | 12773.7 | 260 | 330 | 1531.5296 | 2214.7431 | 6.0731 | 10.7538 | — |
| Witness | 13728.8 | 266 | 315 | 5.5850 | 9.5606 | 0.1215 | 0.2309 | — |
<!-- endtable -->

预算两列是留出集找齐题数。Print 为完整历史的字符串序列化。词法索引按题重建。向量方法复用跨题相同的用户发言编码，建库计时包括未缓存向量计算。所有方法排除下载、模型加载和预算计数时间。表中没有云模型解码成本。第二次实测见[独立重跑表](research/records/ae-replay-TABLES.md)，趋势与时延波动应一并阅读。

### 6.4 能修复多少个漏检？

<!-- table:Diagnosis -->
| Dataset | Hits | Capacity | Dominated | Joint | Recoverable | Unknown | Oracle bound |
| --- | --- | --- | --- | --- | --- | --- | --- |
| LongMemEval | 396 | 3 | 64 | 0 | 7 | 0 | 403 |
| held | 315 | 3 | 56 | 0 | 5 | 0 | 320 |
| LoCoMo | 1195 | 12 | 286 | 4 | 30 | 0 | 1225 |
<!-- endtable -->

容量不足与固定支配给出了不可行证明。Joint 表示两个约束的联合反证。Recoverable 表示至少找到一个明确的成功收益函数。Unknown 必须保留在上界中，本次均为零。对留出集 64 个漏检，即便逐题选择规则也仅能补 5 个，故上界为 320/379。LoCoMo 的 332 个漏检能补 30 个。可识别性仅限这套线索、会话划分、平局顺序和同题共享的收益规则。多个问题同时使用一个固定函数能否达到这一上界仍未证明。

### 6.5 排序稳定性与切换边界

<!-- table:Stability -->
| Source | Stable / n | Stable hits | Active stable / n | Active stable hits | Float set diffs | H + test p50 ms | Boundary p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| LongMemEval | 273/470 | 237 | 241/438 | 210 | 0 | 0.2738 | 0.1304 |
| LoCoMo | 389/1527 | 312 | 383/1521 | 307 | 0 | 0.1612 | 0.1465 |
<!-- endtable -->

Active 指正分会话超过五个，且至少一个线索组合被多次支持。稳定并不意味着金标齐全。排除平凡集合后，LongMemEval 有 241 题稳定，其中 210 题成功。LoCoMo 对应为 383 和 307。H + test 从已建索引开始，Boundary 从已存的分布开始计时。整数评分与冻结浮点排名在这两套数据上的前五集合没有分歧，这个实测不保证未来输入总是一致。

<!-- table:Boundary -->
| Source | 1% | 10% | 25% | 50% | 100% | Attained | Median infimum |
| --- | --- | --- | --- | --- | --- | --- | --- |
| LongMemEval | 3 | 17 | 43 | 79 | 197 | 134 | 0.583702 |
| LoCoMo | 24 | 164 | 318 | 516 | 1138 | 722 | 0.557212 |
<!-- endtable -->

列头为允许其他容许函数混入 f₀ 的最大比例，数值是该预算内存在换集合规则的题数。Attained 统计下确界处即可改变集合的题数，中位数只在不稳定题上计算。

<!-- table:Families -->
| Source | Ends | 11 p | 101 p | Concave | Proven p-invariant gap | Gain | Loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| LongMemEval | 195 | 196 | 196 | 197 | 1 | 4 | 6 |
| LoCoMo | 1122 | 1122 | 1124 | 1138 | 14 | 21 | 37 |
<!-- endtable -->

对 p=0 和 p=1 两端、11 点和 101 点网格与全体收益曲线进行比较。p=0 使用线性极限。针对 101 点网格未检出的差异，用 x=1−p 展开会话对分差多项式。以整数 Bernstein 系数逐区间证明非负，要求严格时核查端点，未决的区间再二分。15 题全部证明在连续概率区间内保持原集合。Gain 与 Loss 为首个改变集合的截断函数对原始找齐结果的影响，并非按标签择优。

### 6.6 重复实验与跨对话敏感性

<!-- table:Stress -->
| Method | Base All@5 | Exact change | Exact All@5 | Punctuation change | Punctuation All@5 |
| --- | --- | --- | --- | --- | --- |
| StemBM25 | 399 | 183 | 398 | 183 | 398 |
| DistinctBM25 | 400 | 0 | 400 | 185 | 398 |
| NoDistinct | 396 | 109 | 396 | 109 | 396 |
| Witness | 396 | 0 | 396 | 110 | 396 |
<!-- endtable -->

共 470 题。对 TurnBM25 前五之外首个含用户文本的候选，选与问题重叠最多的一句，原样追加八次或逐次追加不同数量的标点。原文重复的稳定性也能由相同去重的 BM25 获得。编辑原文会改变分布，超出固定 H 的定理条件。

<!-- table:Cluster test -->
| Weight | Δ pp | Min leave-one-out | Max leave-one-out | Flip p |
| --- | --- | --- | --- | --- |
| micro | 0.4584 | 0.0000 | 0.8234 | 0.625 |
| macro | 0.5119 | 0.0670 | 0.8015 | 0.4375 |
<!-- endtable -->

按整段对话交换两种方法，枚举 1,024 种符号。micro 按题目等权，macro 按对话等权。组间独立交换假设未必成立，留一范围仅描述敏感性。移除最后一个对话组时微平均净差为零。

### 6.7 阅读器与全文复核

<!-- table:Reader minilm -->
| Ordering | Held F1 | Held EM | All F1 | All EM |
| --- | --- | --- | --- | --- |
| Chronological | 0.01162 | 0 | 0.01024 | 0 |
| Summary | 0.10056 | 25 | 0.10177 | 30 |
| BM25 | 0.11992 | 28 | 0.12543 | 34 |
| StemBM25 | 0.10839 | 25 | 0.11755 | 31 |
| MiniLM | 0.09931 | 20 | 0.10930 | 27 |
| Witness | 0.10899 | 27 | 0.11889 | 36 |
<!-- endtable -->

<!-- table:Reader distilbert -->
| Ordering | Held F1 | Held EM | All F1 | All EM |
| --- | --- | --- | --- | --- |
| Chronological | 0.01900 | 2 | 0.01865 | 3 |
| Summary | 0.09390 | 20 | 0.09654 | 24 |
| BM25 | 0.11390 | 24 | 0.11834 | 28 |
| StemBM25 | 0.10341 | 21 | 0.11467 | 26 |
| MiniLM | 0.09615 | 19 | 0.10648 | 25 |
| Witness | 0.10539 | 24 | 0.11607 | 31 |
<!-- endtable -->

Chronological 表示按时间顺序拼接后右截断。两款抽取器均只读最多 6,000 字符、384 个 WordPiece，强制输出不超过 30 个词元的单跨度。EM 为规范化完全匹配题数，F1 为平均词项 F1。两个阅读器下 BM25 的留出 F1 都更高。

<!-- table:Windows -->
| Context | F1 | EM /96 | Windows | WordPiece positions |
| --- | --- | --- | --- | --- |
| Full | 0.21856 | 17 | 34074 | 12307905 |
| Summary | 0.23476 | 18 | 4138 | 1511788 |
| BM25 | 0.25874 | 20 | 4329 | 1582694 |
| StemBM25 | 0.26243 | 20 | 4341 | 1589348 |
| MiniLM | 0.25733 | 20 | 4225 | 1542875 |
| Witness | 0.26816 | 20 | 4431 | 1623252 |
<!-- endtable -->

留出集六组各按固定哈希取 16 题，MiniLM 共享 34,074 个窗口的逐会话最高分候选。全历史读取 12,307,905 个含问题与特殊词元的非填充位置。它在每个会话内滑窗并取最高未校准分数，窗口越多越容易挑中偶然高分。单跨度模型无法联合推理跨窗口事实。没有实测生成式超长上下文模型的端到端得分。

## 7. Case study

下表列全 6 个主检验分歧样本。会话位置从零开始。证据和候选均为位置列表。

<!-- table:Cases -->
| ID | Type | Gold | Witness | StemBM25 | Witness status | Cap |
| --- | --- | --- | --- | --- | --- | --- |
| dd2973ad | multi-session | [22, 44] | [22, 2, 10, 13, 14] | [22, 2, 13, 44, 10] | dominated | — |
| gpt4_731e37d7 | multi-session | [17, 21, 23, 26] | [26, 40, 22, 17, 21] | [26, 17, 21, 42, 23] | dominated | — |
| e3038f8c | multi-session | [7, 9, 10, 15] | [25, 15, 9, 16, 7] | [25, 15, 9, 7, 10] | dominated | — |
| 3fdac837 | multi-session | [16, 38] | [16, 31, 7, 25, 23] | [16, 31, 7, 38, 25] | dominated | — |
| gpt4_5438fa52 | temporal-reasoning | [3, 24] | [18, 24, 49, 3, 40] | [24, 18, 49, 23, 22] | hit | — |
| 3ba21379 | knowledge-update | [7, 8] | [6, 17, 24, 2, 8] | [2, 7, 8, 17, 14] | recoverable | 3 |
<!-- endtable -->

- **稳定却漏检。** dd2973ad 需要 22 与 44。会话 2、10、13、14 在所有截断中均排在 44 前面，四个非金标超过了三个剩余位置。两个截断把 44 放到第七或第六。
- **能修复的更新。** 3ba21379 的原结果遗漏 7。截断点 3 选出 [6,17,8,7,24]，两个目标排第三与第四。截断点 1 和 2 都失败。切换边界关注任何会话换入，首次换入未必补到目标。
- **改变集合而保留金标。** 77eafa52 的截断点 2 把 39 换成 50，金标 1 和 34 仍在。其他三个截断都保留 39。即使连续改变独立保留率也无法得到这次集合变化。
- **联合约束。** LoCoMo 3-70 的三个非金标 7、17、25 已占满空位。再对 4 与 24、28 与 24 的得分差使用 1527/1534 和 7/1534 的正权重组合，所有截断上的加权差均非负，后一项平局时 28 胜出。因此不能让 24 同时压过两个竞争会话。

```powershell
python -S -m memeval.case dd2973ad
python -S -m memeval.case 3ba21379
python -S -m memeval.case 77eafa52
python -S -m memeval.case 3-70 --source LoCoMo
```

[案例原始输出](research/records/67-casebook.json)包含有理边界、具体比较对与每个截断下的排名。

## 8. Limitations and ethics

- 仅研究词项重叠下的检索。反讽、口语近义词、跨月改口与条件例外有明确失败用例。未处理拒答和多模态问答。自然分布之外的重复试验只用来说明边界。
- 当前权重下的负结果也受当前实现与参数空间限制。论文应如实陈述主假说、迭代顺序和事后理论分析，避免写成预注册的成功验证。
- 删掉直接陈述后，可凭其他线索间接恢复日期。用户原文被去重不代表语义独立，也不提供隐私或遗忘保证。真实部署需额外研究用户同意、纠错、来源撤回与保留周期。
- 发布派生记录、标识符和预测摘要。外部会话原文与模型权重只放本地缓存。哈希可能被枚举。按上游许可使用数据，特别注意 LoCoMo 的非商业限制。论文例子只用会话序号。
- 对不同硬件的浮点复现、其他语言和生成式大模型仍需验证。公开结果不支持宣称已达到顶会录用标准。

## 9. Rebuttal preparation

1. **主指标没有赢，论文价值在哪里？** 承认 315 对 319 的负结果。给出逐题可修复上界 320 与独立校验器。仅在对重复证据的同一函数族内解释方法选择。
2. **这是不是已有凹函数分解换个名字？** 经典分解归于相关文献。需要评议的是共同支持分布、带平局的切换证书和具体错误的不可修复见证。投稿前对等价工作再做精读。
3. **是不是只靠词干和去重？** 同归一化对照更强。关闭去重对自然 All@5 没有影响，人工精确重复下去重 BM25 同样稳定。相关结论不归功于计数本身。
4. **为何只和摘要比较，没有 Mem0？** 两种词法层级、共享归一化、逐轮向量、摘要、全文均在相同数据上实测。明确无 Mem0 结果。云端写入和回答流水线的比较留给独立的端到端研究。
5. **是否使用金标或给了额外预算？** 检索接口只接收问题与发言序列。可修复上界清楚标成事后读取标签的诊断。相同 token 上限下也报告落后结果。
6. **为什么 101 点网格就敢下连续结论？** 网格仅提供变化见证。其余全族不稳定的 15 例另用多项式证明，未决状态单独保留。独立检验器复核支持分布与排序证据。
7. **LoCoMo 的增益是否依赖单个对话？** 是。移除最后一组后微平均差归零。以对话为单位检验 p=0.625。数据不足以支持跨语料稳定领先。
8. **检索成功能推出问答可靠或隐私可控吗？** 抽取式测试与间接推断反例分别表明两项外推均缺证据。区分会话进入候选、答案可读、事实仍有效以及撤回后的不可推断性。

## 10. 写作与答辩安排

英文稿按问题、表示、定理、实验、错误上界、局限组织。正文保留主表、错误上界、案例和关键证明。其余敏感性结果、数据协议与完整证明进附录。中文毕业论文可单列系统设计与实现一章，解释输入隔离、位图状态、数据下载校验、原始记录与独立证明检查。旧产品功能只写在工程背景中。

答辩时先演示 dd2973ad 与 3ba21379，再展示上界和实测间的差。最后离线运行 `python -S reproduce.py --verify` 核查归档，并用 `python -S -m memeval.check_proofs memeval/results` 独立复核证明。完整复现命令为 `python reproduce.py`。英文摘要和本文主表应在每次更换数据、方法或指标后重新核对。
