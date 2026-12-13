# 当用户撤回一段会话，代理该记得什么？

以 ICSE 为目标的研究设计。本文把长期记忆的形成、修订和撤回作为核心。先前的代码片段研究已归档在本地 codex/archive-call-evidence 分支，指标与本题分开。选题与验证规则在主实验前锁定。首创性和录用潜力需人工核实。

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

具体到记忆，cognivm/consolidation.py 把同一实体的相同文本合并，并记录强化次数。cognivm/engine.py 的写入会撤下发生冲突的旧条目。cognivm/unlearning.py 对已批准候选执行删除并再编译脏页。这里缺少一个明确的等价条件，规定旧条目在后来的证据撤回后是否应该重新成立。ETHICS 边界也很明确，撤回来源和永久禁止某个主题是两种用户意图。

## 2. 三个矛盾与候选机制

### A. 同一代理重复十次，和十次独立工作会话各确认一次，应该等价吗？

一个仓库先后用 A、A、B、B。每个字母来自独立工作会话。要求两份连续一致的跨会话证据才接受改口。撤回最后的 B 应恢复 A。另一个序列 A、B、A 没有已确认值。撤回中间的 B 会让 A 首次成立。只追踪当前赢家的正向来源，连第二种情形需要更新的事实都找不到。

**洞见**。跨区间拼接只会改变相邻的两段证据。保存这两段的有限来源集合以及各确认门槛下最近满足条件的值，即可精确回答历史撤回。云端可使用比本地更高的门槛，两种视图共享同一摘要。门槛是证据要求，不替代访问控制。[HabitusMem](https://arxiv.org/abs/2611.25855) 讨论偏好演化，[Supersede](https://arxiv.org/abs/2606.27472) 研究更新，[Forgetting Without Restarting](https://arxiv.org/abs/2609.04875) 已形式化反事实代理状态并重放后缀。我们只处理可分解的结构化状态，任意模型生成的下游决策仍可能需要重放。形式和算法见第四节。

### B. 今天知道的事实和昨天当时可知的事实能否共存？

**洞见**。编程工具先产生日志，代理很久后才读到，修改生效日期和摄取日期应分开索引。对有效时刻 t 和观察时刻 u，返回

    argmax (valid_start, ingest_time) among e:
        valid_start ≤ t < valid_end and ingest_time ≤ u < retract_time
    for each correction: split the valid interval in the newest observation version
    on read(t,u): choose version at u, predecessor at t, reject gaps

仅按写入顺序保留最新偏好会把晚到的构建信息误投到早期上下文。AC 质疑，双时态数据库、时间知识图谱与 [Zep](https://arxiv.org/abs/2501.13956) 有直接先例。只实现索引差异太小。淘汰。

### C. 撤回与后续记忆写入的因果依赖如何区分？

**洞见**。工具计划所依赖的记忆即使没出现在输出文本里，也可能影响后续写入。令 D(e) 为写入 e 的显式、传递读取依赖，S 为撤回来源。只有 D(e)∩S 为空的写入可保留。

    tag(tool_result) = union(tags of plan's reads) ∪ own_origin
    ingest(e) = persist(payload, tag(e))
    on revoke(S): quarantine intersecting tags, replay from the earliest affected choice

文本过滤缺乏读取关系。AC 质疑，人工声明读取集的完整性难证，[CaMeL](https://arxiv.org/abs/2503.18813)、来源图与选择性重放已有相关工作。影响控制流的依赖若无法分离，只能保守扩大影响范围。淘汰。

## 3. 模拟评审

主观评分，五分最高。和实验数据分开。

| 候选 | 新颖性 | 理论硬度 | 本机可实现性 | 毕设稳妥度 | 评语 |
|---|---:|---:|---:|---:|---|
| A 可撤回的偏好确认 | 3 | 4 | 5 | 5 | 有强基线。要证明有限摘要充分，量化必须保存多少历史信息。 |
| B 双时间回忆 | 2 | 3 | 5 | 4 | 应与既有时态数据库做差异分析。 |
| C 因果隔离 | 3 | 4 | 2 | 2 | 对自主工具计划的完整追踪超出已观测输入。 |

仅实现 A。[追溯式数据结构](https://erikdemaine.org/papers/Retroactive_TALG/paper.pdf) 已研究修改历史操作，[增量视图维护](https://www.cs.umd.edu/projects/hermes/publications/abstracts/mvi.html) 已有删除后重推。[AfterDeleteBench](https://arxiv.org/abs/2610.31366) 与 [Subtract or Replay?](https://arxiv.org/abs/2607.27539) 是撤回评测和状态重算的重要近邻。候选贡献限于有折返、去重与多门槛的记忆函数及其精确区间摘要。线段树、重放、分级授权和反事实定义本身都有先例。

## 4. 形式化

输入为已许可、已规范化的有序三元组 (session,key,value)。会话 ID 只表示来源区分，不推断统计独立性。先过滤撤回集合 F，再按项目属性 key 投影。把连续同值的观察合成极大段 r。s(r) 为不同会话数。给定 1≤q≤K，记忆 M(q) 为满足 s(r)≥q 的最后一段的值，空缺则不注入。若用户要永久忘掉整个属性，另行清空它的全部证据。撤回一次会话时，其他来源的相同信息仍可保留。

契约为任意确定、同序的后续外生事件及查询下，撤回后生成的规范记忆前缀与从一开始就没摄取 F 的前缀逐字节相等。比较内容、顺序与缺失状态。物理时间、内存占用、已发请求、磁盘副本和受旧记忆影响的未来事件不在此等式中。

每个非空区间保存是否同值、首尾两段的值及至多 K 个不同来源、长度 K 的答案表。来源取规范排序前 K 个，确保有歧义的合并顺序也产生同一摘要。合并时对任意 q 执行

    join(L, R):
        if either empty: return the other
        bridge = same(L.last, R.first) ? union_capped(L.last,R.first) : empty
        winner[q] = first_defined(R.winner[q], bridge if support≥q, L.winner[q])
        extend first only when L is uniform and bridge exists
        extend last only when R is uniform and bridge exists
    revoke(session):
        remove all its observations via the reverse index
        repair distinct affected ancestors bottom up
        render only surviving winners in canonical key order

**充分性**。跨边界最多产生一个合并段。若右侧已有胜者，它要么更晚，要么正是合并段的同一值。若右侧无胜者，则依次检查合并段和左侧胜者。截断并集的前 K 个元素只依赖两边各自的前 K 个，故截断不会影响可见门槛。由串接归纳可得结合律。删除叶子等价于拼接空串，根上读取等价于重放。相同后续外生操作延续等价性。

**必要信息**。对一个固定值 A，考虑由 U 个可选来源里任意 K−1 个构成的单段。两个不同子集存在一个在前者而不在后者的会话 x。再拼入 (x,A)，门槛 K 下只有后者达标。因此任何精确可组合摘要至少需要 log₂ C(U,K−1) 位区分边界。此结论只针对来源集合的辨识信息。

**开销假设**。单属性 n 次观察，固定上限 K 下追加和单叶撤回为 O(log n) 量级，读取为 O(1)。线性归并有序来源可得 O(K) 合并，若实现采用集合排序则应报告 O(K log K)。批量撤回应按实际受影响祖先数计。内存与构建时间要同报。

## 5. 预注册评测口径

- 原 v1.5.0 的真实确认与删除路径用单独小型兼容性实验，报告其原有契约，避免把未支持的多门槛操作算成得分。与直接全量重放、按受影响键重放、SQLite 窗口查询和独立有序段索引比较同一函数。
- 主指标为重放等价、撤回到更新可读状态的延迟、构建和查询成本、最坏尾部以及空间。主方法超过精确重放的正确性意味着评测错误。比较不同历史长度、会话扇出、改口频率与门槛，报告非优势区域。
- 消融来源去重、跨界合并、旧胜者恢复，以及按共同祖先修复的工作量。全量和定向重放、逐字节对照与穷举独立复核。真实仓库历史是软件工程配置观察，模拟工作负载标为模拟。仅分析结构化记忆，避免把函数等价冒充真实偏好预测准确率。
