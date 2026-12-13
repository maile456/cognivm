# 从定义到测试调用 · 论文与答辩底稿

研究定位为 ICSE 软件工程方法与实证研究。稿件当前证据支持一个受限优化命题。首创性、尚未核实的正式发表状态和真实开发者效用均需人工核实。

## 一、题名候选

1. **一次测试文件编辑后还能保留多少调用证据？** / *How Many Call Examples Survive a Test File Edit?*
2. **字节预算下编程代理调用证据的精确选择** / *Exact Selection of Call Evidence for Coding Agents under a Byte Budget*
3. **利用共同失效关系压缩代码上下文选择的状态空间** / *Compressing the State Space of Code Context Selection through Shared Invalidation*

## 二、Abstract 草稿

编程代理把本地源码片段交给云端模型审阅时，下一次编辑可能使多个测试例子同时过期。我们研究在有限字节下如何保留可由定义与直接测试调用共同核对的 API。假设一次变化只使一个测试文件失效，且在下一轮请求之前无法补读，我们证明，只需区分无调用、有多个文件支持以及共享唯一来源文件的目标，即可保持所有后续选择的最优值。基于这一等价关系，我们推迟选择定义并计算不同预算的精确解。在 CogniVM 的 21 个历史快照与六个 Go 标准库包生成的 1,611 个请求中，算法与独立整数规划的目标三元组全部一致。按单文件最坏覆盖比较，算法在 36 例优于配对贪心，其余持平。实际后继提交使多个文件变化时，优化当前覆盖保留的例子总数多于本文方法。研究给出小目标集上的精确选择方法，并界定了其编辑模型与现实变更之间的差距。

**English draft**

A coding agent may need to include both an API definition and a test that calls it in a cloud review request. One file edit can invalidate many examples together. We maximize the number of such pairs that survive the loss of any one test file under a byte budget, assuming no reread and stable production definitions. We prove that the identities of processed files can be discarded if the optimizer retains which targets share their sole supporting file. This equivalence allows exact selection with deferred definition costs. Across 1,611 constructed requests from 21 CogniVM snapshots and six Go standard library packages, all objective triples matched an independent mixed-integer solver. Worst-case coverage exceeded a pair-aware greedy baseline on 36 requests and tied on the remainder. Under observed successor commits affecting arbitrary files, optimizing current coverage retained more pairs in aggregate. The evidence supports an exact small-query optimizer with a specific edit model. Downstream model quality remains unmeasured.

## 三、三项贡献与引言结构

1. 定义可检查的预算决策问题。目标由一个定义与任一直接调用组合而成，同一个测试可支持多个目标，失效单位是文件。用同一调用次数而共同来源不同的反例说明独立计分丢失信息。
2. 给出文件分组等价定理、延迟定义交换论证，以及同一候选集合跨预算的断点复用。把复杂度主要参数从文件身份转移到请求目标数。
3. 发布可从历史提交重建的案例、独立整数规划与逐文件重放校验器，量化受控最坏情形和真实后继变更之间的差距，并报告双文件失效反例。

引言第一段以代码审阅请求说明为什么定义和例子需要共同出现。第二段展示两个目标都由同一文件或不同文件独占时的差异。第三段限定无补读场景，例如一份已预取的脱机审阅包。第四段先给真实提交的负结果，说明研究问题为何必须限定失效模型。

## 四、相关工作

- [DraCo](https://aclanthology.org/2024.acl-long.431/) 与 [Aider repository map](https://aider.chat/docs/repomap.html) 提供依赖检索和压缩背景。[Agents Don't Paginate](https://arxiv.org/abs/2608.26130) 讨论工具首屏选择与下游表现的距离。本研究固定候选，避免把召回差异计入选择收益。
- [Concord](https://arxiv.org/abs/2610.05281)、[Revision-Consistent Code Context](https://arxiv.org/abs/2611.21616)、[The Working Set of a Coding Agent](https://arxiv.org/abs/2608.16630) 已涉及上下文过期、版本一致性和工作集。本文问题发生在不知道下一个失效文件的选择时刻。
- [集合并成本背包](https://onlinelibrary.wiley.com/doi/abs/10.1002/1520-6750%28199410%2941%3A6%3C833%3A%3AAID-NAV3220410611%3E3.0.CO%3B2-Q)、[广义预算覆盖](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.MFCS.2018.31) 和 [删除鲁棒优化](https://arxiv.org/abs/1711.07112) 奠定组合优化背景。投稿前补查失效域覆盖和等价划分文献，对已有定理做逐条比对。

## 五、Problem Formulation 与 Threat Model

给定本地不可变快照、目标集合 I、定义片段 dᵢ、调用它的静态测试集合 Tᵢ、测试来源文件函数 f 和编码成本 c。定义

    N(S) = Σᵢ 1[dᵢ ∈ S ∧ S ∩ Tᵢ ≠ ∅]
    W(S) = min_{g ∈ F ∪ {空编辑}} N(S ∖ {t | f(t) = g})
    OPT(B) = lex max (W(S), N(S), −Σ c(s))   subject to Σ c(s) ≤ B

上游给定可分享片段、解析有效的类型信息与稳定文件 ID。选包完成后，环境可观察选择并决定使任一测试文件整体过期，代理从准备发送的下一次上下文删除该文件，其他来源保持不变。评价时间点在补读前。云端已有历史的撤回、信息流机密性、终端输出可信度、并发生产代码改动、代理自主纠错均在模型之外。

## 六、Method 与证明安排

- 将处理完的文件前缀映射成 (M,Π)。M 为至少两文件支持的目标，Π 的每个非空块为共享唯一来源的目标。剩余目标未覆盖。处理一个文件时为每个测试调用并集只保留最低成本子集。
- **引理一**。新文件命中的旧单来源目标加入 M，首次命中的目标组成新块。其他目标保留原类。因为后继处理不会回到旧文件，转移只依赖 (M,Π)。归纳后等价前缀中只需最低成本代表。将未见、多来源分别加入带两个标识的集合划分可得 Bell(m+2) 状态上界。
- **引理二**。选定定义后，最大损失恰好是 Π 各块选中数量的最大值。对于限制 L，把每组中被选的高成本定义换成更便宜的未选定义，组内数量不变。各组仅需最便宜的 L 个，再和 M 合并，取最便宜的可行前缀。
- **定理**。全局最优的实际损失 L 必被枚举到，在该 L 下前缀的配对数至少与之相同且损失不增。配对数相同时成本不增。故最优三元组保留。细节与伪代码见 [选题稿](TRUE_INNOVATION.md)。
- **预算曲线**。固定 L，每个长度 k 的最低成本前缀保证至少 max(0,k−L)。对每个保证值与 k 保存最低成本，再按成本取上包络。实际损失小于 L 时，更小的 L 同样被枚举，故无低估残留。至多 (m+1)(m+2)/2 个分值对。改变候选池须重编译。
- **精确参照**。对各定义、测试设置购买变量，按每个失效文件及目标创建存活变量，分别受购买定义与剩余调用上界约束。公共下界不大于任一情形存活数。用足够大的整系数依次优化 W、N 和成本。[代码](research/controls.py) 中求解后按真实选择再次验证。

## 七、Evaluation

**RQ1** 与独立精确解一致吗？**RQ2** 哪个机制贡献了最坏覆盖？**RQ3** 最坏情形与真实编辑相差多少？**RQ4** 重用预算曲线能否减少选择耗时？

[原始选择](research/results/raw.jsonl) · [环境与快照摘要](research/results/manifest.json) · [协议](research/ARTIFACT.md) · [生成器](research/report.py)。固定候选和序列化，按目标数至多六个分组。三种种子与三档字节预算交叉，保留尾组。重叠样本按提交和预算分层描述。下列两张表从逐例记录生成，W/T/L 是全文方法相对该行的最坏覆盖胜平负。

<!-- BEGIN MEASURED TABLES -->
### Measured results

1611 queries, 1188 from CogniVM and 423 from the Go standard library. N = usable pairs now. W = minimum pairs surviving one test-file loss. Next = surviving pairs after actual file changes in the next project revision. Counts are summed over queries. W/T/L compares full against each row on W only.

| Selector | Project W | Project N | Next | Go W | Go N | W/T/L (all) |
|---|---:|---:|---:|---:|---:|---:|
| v1.5.0 L2 | 2096 | 4149 | 2226 | 740 | 2168 | 702/909/0 |
| FTS5 BM25 | 2459 | 5102 | 2782 | 774 | 2255 | 498/1113/0 |
| TF-IDF | 2349 | 4890 | 2632 | 773 | 2235 | 545/1066/0 |
| Pair greedy | 3117 | 5534 | 2943 | 816 | 2313 | 36/1575/0 |
| HiGHS | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| nominal | 2305 | 5684 | 3031 | 651 | 2316 | 775/836/0 |
| single | 2665 | 5658 | 3051 | 672 | 2316 | 516/1095/0 |
| named | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| enumerate | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |
| full | 3153 | 5630 | 3007 | 816 | 2314 | 0/1611/0 |

Requested pairs across project queries = 6714. Next excludes the final snapshot and covers 6093 requested pairs. External requests = 2331.

### Cost across all queries

| Selector | p50 ms | p95 ms | mean bytes | mean cl100k tokens | mean states |
|---|---:|---:|---:|---:|---:|
| v1.5.0 L2 | 3.226 | 7.404 | 13933.1 | 4380.6 | — |
| FTS5 BM25 | 2.961 | 4.670 | 13865.1 | 4374.8 | — |
| TF-IDF | 7.999 | 13.842 | 13842.6 | 4369.6 | — |
| Pair greedy | 2.351 | 6.630 | 10549.2 | 3308.7 | — |
| HiGHS | 21.402 | 44.877 | 10351.6 | 3248.9 | — |
| nominal | 1.326 | 5.014 | 9839.0 | 3096.8 | 96.5 |
| single | 0.915 | 1.563 | 10073.8 | 3169.6 | 37.7 |
| named | 1.853 | 11.862 | 10351.6 | 3248.9 | 145.5 |
| enumerate | 3.969 | 16.982 | 10351.6 | 3248.9 | 96.5 |
| full | 1.729 | 5.988 | 10351.6 | 3248.9 | 96.5 |
<!-- END MEASURED TABLES -->

### 结果解释

- 按最坏覆盖，三个种子相对配对贪心分别多 5、19、12 对。放宽到 32 KiB 时只多 1 对。外部包全平，尚未显示跨项目的实际覆盖优势。
- nominal 移除最坏情形目标，single 限制备选测试。named 和 enumerate 维持精确性但增加状态或时间。核心方法与 HiGHS 打平，速度对比仅限同机当前输入。
- [预算曲线原始记录](research/results/curve.jsonl) 中，537 组有 531 组批量更快，处理三预算的中位数从 5.3473 ms 降至 1.9831 ms。实际后继 Next 为 3007，比 nominal 少 24，比 single 少 44。候选重算开销和云端模型质量均需独立评测。
- [逐例压力测试](research/results/stress.jsonl) 中，可双删的 1404 例有 1399 例低于 W。1080 条真实后继记录中也有 365 条低于 W。两种情形均容许违反定理前提。

### 追加核验 · 下一次提交是否改变了调用绑定？

Next 在原有调用图上按文件变化作废片段。另一个文件中修改工厂返回类型也可能使未改动测试中的方法调用绑定到新接收者。为检查这一情形，选包完成后在后继快照重新核对测试 ID、目标 ID、文件与直接调用边。在 [20 次相邻版本变化的 1080 个案例](research/results/resolved.jsonl) 中，十种方法原来保留的调用边都仍存在。该结果只适用于这批快照。后继可用信息从未传给选择器。

### 事后敏感性分析 · 目标之间的相关性

随机分组可能拆开共同使用的 API。为检验这一点，按每个真实测试直接调用的 2 至 6 个不同目标构造查询。同一快照中相同的集合只计一次。将提问所依据的测试全部移出候选池时，即使没有见证也保留查询。结果见 [补充表](research/results/COOCCURRENCE.md)。保留来源测试时，主算法在 CogniVM 的 861 例中有 34 例的最坏覆盖高于配对贪心。移除来源测试后有 20 例更高。Go 标准库两种设置下各有 333 例，均与配对贪心持平。移除后有 39 例无可用测试。这些问题按代码构造，仍缺实际用户选择目标的分布。

## 八、Limitations 与结论

输入只覆盖可直接解析的 Go 调用。静态关系不证明执行路径或断言质量。无用户会话和模型推理结果，固定的字节预算也不等同于供应商计费。实验历史来自单个项目，标准库只做候选外部检验。组合复杂度仍可能随目标数爆炸。应用建议局限于明确的单测试文件变更和受限补读窗口。若以当前信息量或真实历史为主要目标，优先参考 nominal 与 single 的结果。

## 九、八个审稿问题与 Rebuttal 预案

| 质疑 | 证据与答复 |
|---|---|
| 1. 这就是背包吗？ | 承认背包与覆盖先例。解释跨文件 OR 支持和同域共同失效。请求审查的是限定等价定理与延迟定义选择，首创性需人工核实。 |
| 2. 能否直接调用整数规划？ | 可以。HiGHS 逐例同分，工程选择比较本机时间、小目标规模和运行依赖。 |
| 3. 增益是否太小？ | 与强贪心的 1575 次平局应放在主表。主贡献的证据是精确性、状态合并及成本，通用质量优势无证据。 |
| 4. 旧版本比较是否公平？ | 只报告经标签逐文件核验的 L2 组件，映射、顺序和外部预算均公开。以懂调用关系的贪心和独立精确对照控制信息差。 |
| 5. 评测指标是否自证？ | 将算法对目标的正确性与外部有效性拆开。独立场景规划和穷举验前者，真实后继暴露后者的损失。 |
| 6. 是否适用于多轮任意修改？ | 单文件保证不可跨轮累积。双删失败结果与最小反例公开。快照变化须重读或重新规划。 |
| 7. 有统计显著性吗？ | 报告完整固定集的配对计数、按提交、种子和预算分组结果。重复代码和相关请求不支持独立用户层面的显著性推断。 |
| 8. 能保证云端修复效果或隐私吗？ | 这批数据只计定义与直接调用。模型效果需要额外下游实验。片段准入、内容保密与执行权限依赖原有系统和部署策略。 |

## 十、答辩演示顺序

先用两个 API 画出同文件与分文件调用，现场删一个文件并计数。展示 tests/test_review.py 中的最小反例。再执行 `python -X utf8 reproduce.py --verify`，从 1611 行中核对代表案例。最后展示真实 Next 下降、双文件失效和 32 KiB 的平局，说明选择机制的适用条件。附录给出精确版本、测试日志、结果摘要和复现命令。
