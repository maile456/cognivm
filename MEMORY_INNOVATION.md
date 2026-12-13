# 长对话里的一条记忆应该贡献几次证据？

目标 SIGIR。以 LongMemEval-S cleaned 的公开会话检索为主。本文锁定一个问题并在跑分前声明比较协议。仓库已有的配置撤回实验单独保存，不作为主证据。首创性、其他系统的未验证能力及录用前景均需人工核实。

## 1. 哪些工作已有先例

| 当前实现 | 相关工作与降级理由 |
|---|---|
| Python 的 paging、engine 和 Go 的 vm | [MemGPT / Letta](https://arxiv.org/abs/2310.08560) 已有分层上下文管理。此处的页是文本和哈希，不能直接以 KV 张量命中率表述。 |
| consolidation、cognitive_paradigm、immunity_blame、记忆修正和抽取 | [Mem0](https://arxiv.org/abs/2504.19413) 已研究偏好抽取与更新。[A-MEM](https://arxiv.org/abs/2502.12110) 已研究笔记互联与演化。 |
| ledger、WAL、历史快照、图与时间线 | [Zep / Graphiti](https://arxiv.org/abs/2501.13956) 已研究时间知识图谱。事件回放、可追溯存储和版本控制均是底座。 |
| hybrid_vector_2hop、BM25、标签索引 | [HippoRAG](https://arxiv.org/abs/2405.14831) 已用关联图检索。[RAG](https://arxiv.org/abs/2005.11401) 与[长上下文、分解和时间感知检索](https://arxiv.org/abs/2410.10813) 提供直接对照。全文拼接属于保留全部输入的参照。 |
| 代理、隐私分级、路由、同步、监控、MCP | 保留已有产品功能。记忆质量指标独立于网关指标。 |

## 2. 三个竞争假设

### A · 对重复不敏感的会话证据

对话里，某次旅行的地点和月份可能在同一次发言中出现，也可能分别来自两个互不相关的故事。把整段会话当作词袋会混合两个故事。逐轮计分求和又会让重复提问占优势。取最大值会丢失其他互补的发言。设 Q 是问题的词项集合，Mᵢ 是发言 i 覆盖的 Q 的子集。把用户记住的线索视为一个随机非空子集 C。评分为

    P(存在同一条用户发言 i 使得 C ⊆ Mᵢ | C 非空).

对每条发言只计它首次支持的子集。实现用带权集合计数。

    state = {all_turns: 1}
    for cue in Q:
        split each (witnesses, mass) into
            (witnesses, mass * P(skip))
            (witnesses ∩ posting(cue), mass * P(take))
        discard empty witness sets and sum identical states
    remove mass of the empty cue set and normalize

**性质**。把会话表示成各发言幂集的并，任何已被某次发言包含的子集都不会因为再出现一次而增加评分。存在独立支持的新子集且它的概率为正时，评分严格升高。对手若在会话内追加一个完全重复的用户轮次或一段助手回声，按会话文档频率计算的权重不变，整库排序不变。单词被改述、污染发生在其他会话、内容真伪未知时没有此保证。

**重叠审查**。[词项邻近](https://www.microsoft.com/en-us/research/publication/how-good-is-a-span-of-terms-exploiting-proximity-to-improve-web-retrieval/)、[按轮最大值汇聚](https://arxiv.org/abs/2606.04194)、[形式概念分析下的证据补全](https://arxiv.org/abs/2610.09348)、[ContextFact](https://arxiv.org/abs/2611.29155)、[加权模型计数](https://cdn.aaai.org/ocs/ws/ws0215/12631-57456-1-PB.pdf) 是近邻。不能声称首创集合计数、邻近度、查询分解或去重。要验证的窄命题是，回忆线索能否由同次发言见证这一事件的概率可以同时区分新证据和会话内重复，并改善公开检索结果。

### B · 撤回来源后重建旧信念

改口曾经分隔两段相同观察，撤回中间事件可以让一个过去从未成立的偏好首次满足确认条件。用每段不同会话的支持数量决定是否可以改口。目标为 M(H ∖ F,q)，最近满足 q 个来源的连续同值段。摘要只保留首尾支持集和各门槛的赢家。

    revoke(F): remove leaves indexed by F
    merge(L,R): combine equal boundary runs, then choose rightmost qualifying value
    read(q): return the winner at the root

[反事实撤回](https://arxiv.org/abs/2609.04875) 已讨论选择性重放。这里可对限定的非单调确认规则刻画重放等价性。AC 质疑，LongMemEval 没有标注撤回后唯一正确的个性化策略，从结构化事件到自然语言还有很大差距。保留为前期研究，排除出主论文。

### C · 受前缀复用约束的记忆分页

上一轮的原序前缀只有连续保留才可能复用。设页序列 P，成本 c，相关性效用 u，缓存价格系数 ρ，目标为在预算 B 内最大化 Σu−λ(Σc−(1−ρ)c(LCP(P,P′)))。独立逐页缓存命中估计忽略首个变化会截断整个可复用前缀。

    for each possible common prefix length:
        fix that prefix and solve residual 0/1 knapsack
    return best feasible sequence with its true longest common prefix

AC 质疑，线性效用、实际缓存失效与框架有关。缺多轮服务轨迹与实际 KV 指标。很容易只剩经典背包。

## 3. AC 评议与唯一选择

五分制主观判断。第三栏只反映相对可测性和取胜把握。

| 方案 | 理论新颖性 | 形式化硬度 | 公开基准胜算 | 个人算力 | 结论 |
|---|---:|---:|---:|---:|---|
| A | 3 | 4 | 3 | 5 | 选中。若只比整段 BM25 强，输给逐轮最大值，必须披露。 |
| B | 3 | 5 | 1 | 5 | 语义条件尚缺公开标注。 |
| C | 2 | 3 | 2 | 2 | 账面命中率与实付成本之间存在验证缺口。 |

## 4. 事前评测约定

- [官方 LongMemEval](https://github.com/xiaowu0162/LongMemEval) 的 [S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned)，排除 ID 以 _abs 结尾的拒答题。主口径按 answer_session_ids 在前五个会话全部找齐的比例。另报任一命中、前十全部命中、题型分组和官方脚本的 user.has_answer 口径。公开测试集自划开发部分，SHA-256(question_id) 作为大端整数模 5 为零归开发，其余留出。仅用开发集选择版本，报告全量及留出结果。不得以类别、时间标签、含 answer 的 ID、证据标记或答案作特征。
- 只给排序器问题和有序发言。主轨对每个方法交付所选会话原文。完整上下文不截断，作为花费与可达上界。基线为整会话 BM25、逐轮 BM25 取最大值、查询无关的抽取摘要后检索及额外对照。摘要是可复查的代表实现，不冒称运行 Mem0。
- 初版线索取舍比为 (N−df+0.5)/(df+0.5)，df 按用户会话。另测均匀权重、取消同轮约束、重复相加、只取最强发言。若需迭代仅在开发数据上改变权重或局部性假设，再冻结。增益以留出集配对差异和精确双侧 McNemar 检验为主。多个探索性指标不作为显著性主张。
- 共同预算再评一次，另报传入 token、构建与排序时间。补充弱、强两种本机抽取阅读器的固定截断实验，回答与检索分开。最坏反例公开，模型回答质量不得从证据覆盖率推出。

## 5. 开发集后的冻结规则

[首轮](research/records/32-development.json) 同轮并集在 91 题中找齐 78 题，整段 BM25 为 79，直接合并会话词项为 80。部分遗漏的目标在词面上没有重叠，另一些主题在不同发言中多次出现。修订后把同一会话内完全相同的发言折成一条，每条不同发言以概率 p 独立保留。同一子集有 r 个不同见证时，期望贡献乘以 1−(1−p)^r。它保留精确重复不变性，允许不同说法重复支持同一线索。独立保留只是数学模型，不是经验校准的记忆遗忘率。

[开发网格](research/records/34-retained-witness.json) 选定简单后缀归一、赔率指数 1、p=0.5。按会话频率从低到高取最多 16 个问题线索，同频按字典序。在词表中找不到的线索被省略。选择器按分数排序，同分取较晚者。对每题语料给定的条件下，非空线索集合的共同归一化常数不影响排序。会话数 N 与 df 均不含助手文本的出现次数。

主检验为留出集相对同词形 StemBM25 的 All@5 双侧精确检验。全量报告同时列出原始 BM25、逐轮最大值、抽取摘要、MiniLM 逐轮最大余弦和完整上下文的保留上限。统一字节串表示为以角色开头的发言行，每个会话独立编码并加空行。固定 8192 和 16384 个 cl100k_base token，依序放入完整会话，放不下跳过。完整上下文没有排序，不报告其前五命中。所有次要指标按探索性处理。
