# MEMORY_INNOVATION.md

## 研究问题

开发者每天会反复纠正助手的代码风格、架构选择和输出格式。现有长期记忆通常把每轮内容追加到向量库或摘要，再依赖相似度召回。临时指令、旧方案和新纠正混在一起后，助手会再次提出已经被否定的方案。目标是让纠正形成低成本、可解释、可撤回的程序性记忆。

## 现有机制降级为基础设施

| CogniVM 或常见系统机制 | 处理定位 |
|---|---|
| 事件溯源、WAL、快照、加密删除 | 审计与持久化基础设施 |
| 正则、BM25、向量召回、摘要和分页 | 记忆存取基础设施 |
| Mem0 的抽取与更新、Zep/Graphiti 的时间图、Letta/MemGPT 的分层记忆 | 已有研究或工程模式 |
| 作用域隔离、提示注入隔离、KV 页面 | 产品约束与系统实现 |
| `PreferenceMemory` 的多来源确认 | 可复用底座，本轮加入程序性纠正状态 |

相关工作的版本、论文优先性和相同定义需人工核实。本文只把本地可复现实验作为结果来源。

## 高频痛点

- 同一用户已经纠正多次的格式仍然被旧记忆覆盖。
- 架构方案改口后，旧方案继续污染后续推理。
- 一次性的任务指令被错误保存为长期偏好。
- 召回系统把相关历史全部注入，噪声增加延迟和 token 成本。
- 每轮调用抽取模型和图合并模型会增加延迟与费用。

## 三个候选机制

### A 纠正驱动的程序记忆

**Insight**。把用户明确纠正、重复确认和反证视为小型事件流。每个作用域内的记忆项只维护支持数、反证数、最后确认时间、有效期和状态。查询只读取当前作用域的 `active` 项。

**形式化定义**。记忆项为 `r=(key,value,scope,support,contradict,last_confirmed,expires,status)`。给定支持阈值 `a`、反证阈值 `b` 和当前时间 `t`，状态转移如下。

- `assert(r)` 令 `support←support+1`。
- `correct(r')` 对同 key、同 scope 的旧值令 `contradict←contradict+1`，当 `contradict≥b` 变为 `superseded`。
- `active(r,t)` 当 `support≥a`、`contradict<b` 且 `t<expires`。
- `temporary` 项只有显式确认后才能进入 active。

在给定 key 和 scope 的查询中，返回 `active` 项按 `(support, last_confirmed, -contradict)` 排序。写入只更新一个 key 的有限状态，复杂度 O(1)。查询使用 key 索引，复杂度 O(log n+k)。不增加 LLM 调用。

**伪代码**。

```text
observe(key, value, scope, event):
    r = index[(key, scope, value)] or new_record()
    if event == ASSERT:
        r.support += 1
    if event == CORRECT:
        for old in index[(key, scope, *)]:
            old.contradict += 1
            if old.contradict >= contradiction_threshold:
                old.status = SUPERSEDED
        r.support += 1
    r.last_confirmed = clock()
    r.status = ACTIVE if r.support >= support_threshold and not expired(r) else TENTATIVE

recall(key, scope, now):
    expire records whose now >= expires
    return sort(active records for (key, scope))[:k]
```

它直接解决“教五次还犯”和“旧方案继续污染”。支持和反证是可审计字段，临时事件默认不会晋升。它的开销是哈希表更新和排序，不需要摘要模型。

### B 条件分支时间记忆

**Insight**。为默认偏好和例外条件维护区间与版本 DAG，查询时优先最窄作用域。

**形式化定义**。断言为 `(value, condition, interval, version)`。条件按包含关系形成偏序，窄条件覆盖宽默认项，互斥条件并存。查询返回所有满足时间和条件的极小元素。

**伪代码**。

```text
insert(assertion): add node and parent links by condition inclusion
query(context,time): active = filter(interval and condition)
                  minima = remove strict supersets(active)
                  return unanimous minima or UNRESOLVED
```

它能表达“平时用 A，值班时用 B”，但自然语言条件抽取和公开数据标注不足，容易把问题退化成分类器误差。

### C 纠正反记忆抑噪

**Insight**。把撤回和否定保存为负证据，在检索分数中减去被否定项的相似度，并在正负分差不足时 abstain。

**形式化定义**。正向记忆分数为 `p(q,r)`，负证据分数为 `n(q,r)`，最终为 `p−λn`。当最高分与第二名差距小于 `δ` 时不注入。

**伪代码**。

```text
write(text, polarity): add text to positive or negative posting list
recall(q): score = positive_score(q) - lambda * negative_score(q)
          return EMPTY if margin(top1, top2) < delta else topk
```

它能抑制旧记忆插嘴，但否定意图识别容易误判，也难区分“不要使用旧方案”和“不要记住这句话”。

## Area Chair 与资深开发者评分

| 候选 | 现实有用度 /5 | 学术新颖性 /5 | 延迟和成本 /5 | 本机可复现胜率 /5 | 决定 |
|---|---:|---:|---:|---:|---|
| A | 5 | 3 | 5 | 5 | 锁定 |
| B | 4 | 4 | 4 | 3 | 淘汰 |
| C | 5 | 3 | 5 | 3 | 淘汰 |

A 的理论新颖性需要谨慎表述。有限状态更新、时间衰减和冲突解决分别已有先例，论文贡献限定为面向 Agent 程序性纠正的确定性状态机、工程实现和双轨实测。公开基准若不能证明增益，保留负结果。

## 预注册实验

公开轨使用本机已有的 LongMemEval-S cleaned 470 题和 LoCoMo 1,527 题。主指标沿用原始仓库的 All@5、All@10 和 Any@5，报告全部数据和 `knowledge-update`、`single-session-preference`、`temporal-reasoning` 子集。对照包括 Full-Context、BM25、StemBM25、摘要代表和本方法。由于公开基准没有直接的“用户纠正”标签，本方法在该轨使用可观测的纠正词、时间顺序和会话内冲突规则，任何映射均写入日志。

实用轨使用固定 JSONL，包含代码风格重复纠正、架构改口、临时指令过期、噪声召回和同域多实体五类任务。每条任务给出事件流、查询、预期 active 值和 token 预算。指标是旧值泄漏率、正确纠正率、平均注入 token、查询耗时和状态更新耗时。

## 结论边界

机制保证的是显式事件语义下的状态一致性和低开销。它不自动理解隐含反讽、复杂自然语言条件或未被标记的纠正。公开基准上的效果不能替代真实连续使用体验。所有数字须来自 `research/records` 和 `practical/results` 的原始日志。
