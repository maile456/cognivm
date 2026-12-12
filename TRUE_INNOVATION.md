# 编辑之后，云端还剩几个可核对的调用例子？

目标会场 ICSE。以下为在观察新实验分数前锁定的问题、对照与否证条件。检索到的相邻工作并非系统综述，全球首创性、审稿结果均**需人工核实**。

## 1. 仓库清点与降级

基线 a7d8eec。按可执行路径检查 Go 运行时、Python SDK、测试、旧评测、安装/演示和说明。只把下列项目作为可复用基础设施。相邻工作提供概念对照，产品功能未必逐项相同。

| 代码或机制 | 已有路径及判断 |
| --- | --- |
| ac.go、privacy.go/.py、action_index、多串匹配、规则分级、可选本地模型 | [Aho–Corasick](https://docs.rs/aho-corasick/latest/aho_corasick/)、[Presidio](https://github.com/microsoft/presidio)、[ConfAIde](https://arxiv.org/abs/2310.17884) 已覆盖匹配、识别、语境隐私评估等问题。规则库和阈值是工程选择。 |
| pii_vault、bucket_mask、watchlist、流式还原 | [Google 分桶与假名化](https://docs.cloud.google.com/sensitive-data-protection/docs/transformations-reference)。格式适配和保留范围有工程价值，单次文本替换没有跨轮推论保证。 |
| proxy、shield_stats、本地/云路由、离线审计 | [LiteLLM](https://docs.litellm.ai/docs/)、[Cloudflare AI Gateway](https://developers.cloudflare.com/ai-gateway/)、[RouteLLM](https://arxiv.org/abs/2406.18665)。后者研究质量与成本，不能拿来当隐私对照。 |
| vm、paging、symbolic、BM25、hybrid_vector_2hop、记忆抽取/合并 | [MemGPT](https://arxiv.org/abs/2310.08560)、[Mem0](https://arxiv.org/abs/2504.19413)、[Zep](https://arxiv.org/abs/2501.13956)、[RRF](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)。页缓存保存文本、ID 与哈希，未测模型张量命中。 |
| ledger、wal、crud、unlearning、vault_sync、e2ee_sync、并发快照 | [事件溯源](https://martinfowler.com/eaaDev/EventSourcing.html)、[加密擦除](https://docs.cloud.google.com/docs/security/deletion)、[RCU](https://www.kernel.org/doc/html/next/RCU/whatisRCU.html)。本地事件删除不证明外部副本与模型遗忘。 |
| sandbox、capability_canary、临时授权、标记与隔离 | [CaMeL](https://arxiv.org/abs/2503.18813)、[Canarytokens](https://github.com/thinkst/canarytokens)。标签或授权投影不等于端到端信息流证明。 |
| cognitive_paradigm、immunity_blame、consolidation、反馈与修正 | [Titans](https://arxiv.org/abs/2501.00663) 研究梯度惊奇，[Reflexion](https://arxiv.org/abs/2303.11366) 研究反思反馈。这里是局部统计、固定维度、阈值和模板，归因是文本匹配，缺独立泛化验证。 |
| memory_linter、MCP 双端、增强与控制台、CLI、站点、安装与发布 | [回归断言](https://docs.pytest.org/en/stable/how-to/assert.html)、[MCP stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)。均为交付设施。 |

历史数字隔离。gateway/cmd/ablation/main.go 输出格式串固定了部分 Direct 和 v1.0 值。benchmarks/comparative_experiments.py 是自制词袋、拼接和规则对照。EXPERIMENTS.md 中的旧结果不转引。v1.5.0 实际提交 f84a84338664d8508a6a474a206962ea301b2c46，Python SDK 与 a7d8eec 相同，使用标签对象验证来源。

## 2. 三个机制假设，各自的最小反例

**A · 一次编辑后的调用证据选择。** 读文件、运行测试后，下一次局部编辑可能使同一测试文件中的所有例子同时失效。单独的定义或调用都不构成可审阅的配对，第二份独立测试的价值取决于其他 API 的共同失效域。[Concord](https://arxiv.org/abs/2610.05281) 处理发现变化后的刷新，[完整版本发布](https://arxiv.org/abs/2611.21616) 解决混合快照，[DraCo](https://aclanthology.org/2024.acl-long.431/) 做跨文件数据流检索，[工具首屏背包](https://arxiv.org/abs/2608.26130) 选择首屏内容。单靠这些约束没有指定下一次整文件失效时应保住多少对。下面给出形式化和伪代码。

**B · 允许发布的构建结论与不可发布的执行细节。** 终端进度和文件内容处于不同信任级。洞见是用类型化构建计划的静态发布时刻取代按输出到达的时刻发送。设 P 为公开输入，D 是批准公开的离散结果，理想离散轮迹满足 P(x)=P(y) 且 D(x)=D(y) ⇒ trace(x)=trace(y)。仅做文本识别没有约束事件个数，授权检查也没有固定调度。伪代码如下。

    slots = schedule(public_build_DAG)
    for tick in slots:
        result = locally_validate(typed_observation[tick])
        emit(canonical_frame(approved_projection(result), tick))

最小反例是两次同结论构建出现不同条数进度。AC 质疑：声明的离散调度掩盖了真实等待时间、超时和自适应工具选择。固定速率填充与信息流控制已有大量工作，需人工核实差异。放弃。

**C · 对编辑意图的可重放判据。** 同名符号在变基后可能指向另一个定义。洞见是为重命名的使用点保留可重算的绑定约束。设 R_s(u) 为快照 s 的静态解析，π 是编辑映射，只有对每个受影响的 u 满足 R_t(πu)=πR_s(u) 且映射存在且单值，旧建议才可重放。版本完整只规定单次读取来自哪个快照，未建立两个快照之间的语义映射。

    obligations = resolve_uses(before, edit)
    for use, symbol in obligations:
        if ambiguous(mapping) or resolve(after, mapping[use]) != mapping[symbol]:
            return request_fresh_analysis
    return replay

最小反例是引入同名局部声明。AC 质疑：重构工具本就检查名称绑定，π 的可靠构造才是难点。动态分派和跨语言宏拉高验证成本。放弃。

## 3. 选题裁决

主观可行性评分，满分五，非实验数据。

| 构想 | 新颖性 | 理论 | 本机 | 毕设 | AC 意见 |
|---|---:|---:|---:|---:|---|
| A | 3 | 4 | 5 | 5 | 如只做检索拼装应拒稿。必须证明能消掉文件身份，验证精确性，并展示最坏情形和真实提交之间的差距。 |
| B | 2 | 5 | 2 | 2 | 理想时间模型的保证极易被误读。 |
| C | 2 | 4 | 3 | 3 | 绑定判据已有深厚先例，复杂映射会占满毕设。 |

只实现 A。[集合并成本背包](https://onlinelibrary.wiley.com/doi/abs/10.1002/1520-6750%28199410%2941%3A6%3C833%3A%3AAID-NAV3220410611%3E3.0.CO%3B2-Q)、[广义预算覆盖](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.MFCS.2018.31)、[删除鲁棒优化](https://arxiv.org/abs/1711.07112) 都有先例。拟检验的狭窄贡献是针对定义与整文件相关失效的**无文件名状态等价关系与延迟选择定义的精确算法**。现有结果若已给出同一等价关系，应降低创新声明。

## 4. 目标和算法

上游指定 m 个想审阅的 API。一次不可变快照中，dᵢ 是定义片段，Tᵢ 是含直接调用的测试函数片段集合。每个测试属于一个文件 f。成本 c 是片段连同来源头与分隔符的 UTF-8 字节。选择集合 S 后，只有 dᵢ∈S 且有一个 Tᵢ 中的测试仍在 S 内才记一分。令 N(S) 为总分。给定预算 B，最大化字典序

    (min_f N(S 去掉 f 的全部测试), N(S), -Σ_{s∈S} c(s)),  Σ c ≤ B

允许空编辑。只研究一轮内的测试文件失效，无补读，定义保持稳定，调用关系取自同一快照。缓存失效之后才拼接下一轮请求。本地丢弃旧块不撤回云端历史。对一个 API，先加测试再加定义的边际收益可以从 0 变 1，违反普通子模递减假设。两个 API 若都只有同一文件的例子，删一次损失二者。分散到两个文件则最多损失一个。只记录覆盖次数分不清这两种状态。

    frontier = { (multi=∅, partition=∅): (cost=0, chosen=∅) }
    for file in ordered_files:
        options = cheapest_test_subset_per_union_mask(file)
        for state, option in frontier × options:
            move previously singleton hits to multi
            group previously unseen hits into one new block
            discard empty blocks, canonicalize partition, retain cheapest predecessor per key
    for state in frontier:
        for loss_cap L in [0,m]:
            pool = multi + cheapest L definitions per singleton block
            take cheapest affordable prefix of pool
            score with actual largest selected block loss
    return lexicographic optimum with source IDs

证明要点。处理完一个文件，以后遇到的文件都与它不同。每个 API 只可能尚未出现、只由同一个旧文件组支持、或至少两个文件支持。新文件命中会把第二类移到第三类，第三类永远不回退。故重命名已处理文件不影响任何后缀，等价状态中保留最低成本即可。固定测试集合后损失等于选中定义在各单文件组中的最大计数。固定上界 L，每组超过前 L 便宜的定义可交换掉，其余取全局最便宜前缀即可。最优解的真实损失也在枚举范围内，故不丢最优值。以两个标记表示未出现与多重支持，状态数至多 Bell(m+2)，每文件至多 2^m 个并集。忽略回溯和多项式因子，转移上界 O(F·Bell(m+2)·2^m)，面向小查询。若失效概率随文件而变、一次失效两个文件、先前文件再次到达或定义同时变化，则此等价性需要重证。

## 5. 事前协议和失败条件

- 在真实 Go 源上解析测试调用，对同一候选池和同一预算比较标签 v1.5.0 SDK 分页、BM25、另一强检索或优化对照、懂配对的贪心、无鲁棒目标的精确选择和本文算法。独立精确解应该打平，任何优于精确上界的结果均视为错误。
- 记录逐例选择、损失最重文件、当前分、保证分、字节、耗时。按快照与预算报告平局和负例。历史后继变更单独报告，不将重叠查询当作独立用户。观察模型的成功率与静态证据覆盖分开。
- 消融至少隔离相关失效、备用证据、状态合并和延迟选择定义。小图穷举尝试证伪。若收益只来自给本文额外标注，或只在由目标定义的最坏情形出现，必须收窄结论。严禁把受控压力测试写成超越某个未运行的系统。
