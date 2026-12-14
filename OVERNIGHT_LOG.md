# CogniVM 研究执行记录

用户指定起点 2026-12-13 05:06:30 +08:00。各段使用本机实际时间，单独记录命令、输出和状态。起点与终点差值本身不作为有效工作时数的证明。首次操作 git checkout -b ccfa-research 成功。保护 main=a7d8eece24a48a80169a2b2b676dc7f7f7573b83 与原有未跟踪 docs/ai-memory-projects-survey.md。仅本地提交。

## 2026-12-13T05:12:59+08:00 · 01-design

核实标签及 SDK 无差异，隔离旧评测常量。完成机制普查和三个构想评议，锁定单个测试文件失效下的调用证据选择。基线 Python 16 项，Go 全包通过。 [测试原始记录](research/records/01-design.json)

## 2026-12-13T05:14:42+08:00 · 02-exact-packing

新增无标签分组动态规划和独立按文件计分器，固定种子生成 140 个小图，穷举定义和测试子集。并核对保留标签、定义枚举及名义覆盖变体。 [测试原始记录](research/records/02-exact-packing.json)

## 2026-12-13T05:16:30+08:00 · 03-go-calls

加入 go/types 抽取器，保留方法接收者、直接泛型调用和嵌套子测试，拒绝有语法或类型错误的输入。测相同方法名、变量遮蔽、接口、函数值与 CRLF。 [测试原始记录](research/records/03-go-calls.json)

## 2026-12-13T05:17:41+08:00 · 04-finite-oracle

增加独立有限模型核验。三定义三测试在规定的非空调用掩码、连续成本、分组形状及所有整数预算上比对，另取四定义五测试的 7 个校准分片。逐片记录最坏覆盖直方图、CPU 时间与校验和。 [测试原始记录](research/records/04-finite-oracle.json)

## 2026-12-13T05:21:18+08:00 · 05-snapshots

冻结 21 个项目提交与 6 个标准库包，记录逐快照源码摘要与后继失效域。检索基线共用按片段入包约束。按 v1.5.0 逐文件校对 SDK，取原 L2 页顺序。 [测试原始记录](research/records/05-snapshots.json)

## 2026-12-13T05:22:26+08:00 · 06-independent-controls

独立 HiGHS 逐情形建模，贪心同时尝试绝对增益和密度。固定 50 组穷举核验，含空问题与同文件多调用。 [测试原始记录](research/records/06-independent-controls.json)

## 2026-12-13T05:27:54+08:00 · 07-paired-traces

python -m research.experiment research/results 完成 1611 例，10 个选择器。重读原始选择并逐文件验算，全量精确目标与 HiGHS 相同。W 对强贪心 36 胜、1575 平，标准库全平。真实后继 Next 3007 低于 nominal 3031，说明最坏情形保证未转为普遍历史收益。固定保留原表，后续迭代专注相同候选池的多档预算成本。 [测试原始记录](research/records/07-paired-traces.json)

## 2026-12-13T05:29:38+08:00 · 08-budget-curve

python -m research.profile research/results 对 537 组查询编译单一预算曲线，重新按三个预算对 HiGHS 核分。批量中位 1.9831 ms，分算 5.3473 ms，531 组更快。并用随机小图逐字节验算。覆盖目标保持不变。 [测试原始记录](research/records/08-budget-curve.json)

## 2026-12-13T05:31:52+08:00 · 09-review

三位模拟审稿人的六项质疑已逐项实验或划定边界。1404 例可双删中 1399 例下界失效。真实后继有 365/1080 例低于下界。逐例测试复制、文件双射与逆序不变性。 [测试原始记录](research/records/09-review.json)

## 2026-12-13T05:38:23+08:00 · 10-reproduction

python -X utf8 reproduce.py --output build/ae-fresh 已从提交源码和工具链全量重跑。主实验 1611 条非计时字段完全一致，曲线、边界、Go 网关、提取与 Python 全过。命令输出和退出码见 research/records/fresh-run.jsonl。更新中英文入口。 [测试原始记录](research/records/10-reproduction.json)

## 2026-12-13T05:40:35+08:00 · 11-paper

完成中英文标题与摘要、形式化证明、三项贡献、对比消融开销表、局限与八项答辩质疑。python -m research.paper --write 从原始轨迹填表，再与双语 README 交叉检查。 [测试原始记录](research/records/11-paper.json)

## 2026-12-13T05:42:06+08:00 · 12-curve-verifier

扩展九片段有界核验，按 1 至 6 个目标分层，验证同成本模型的整数预算曲线，与穷举全表的摘要比较。已验证续跑、重复分片拒绝、六种切分抽样及 1 定义 8 测试的全部组形。 [测试原始记录](research/records/12-curve-verifier.json)

## 2026-12-13T05:44:07+08:00 · 13-two-definitions

python -m research.finite --run --defs 2 --complete 已验证两定义七测试的 32805 个图、1049760 个预算决策。单预算和曲线与独立穷举一致。 [测试原始记录](research/records/13-two-definitions.json)

## 2026-12-13T05:45:41+08:00 · 15-local-replay

加入本地调用示例预览。实际解析当前项目的三个目标，分别模拟原包与 vm_test.go 整体失效，记录片段名、剩余对数、字节数及哈希。默认不落源码。 [测试原始记录](research/records/15-local-replay.json)

## 2026-12-13T05:46:10+08:00 · 16-selected-domain

首次演示的 vm_test.go 未被选中，移除它后哈希保持不变。本轮改用实际入选的 cognitive_paradigm_test.go，验证剩余配对数和更新后的字节数。 [测试原始记录](research/records/16-selected-domain.json)

## 2026-12-13T09:51:59+08:00 · 17-offline-audit

06:47:20 前可计 1:40:50。用户转达重启后 09:46:56 起继续，实际分片时间另核算。接续 1732 个已核验分片，启动 4+5 与 5+4 两组。首次关闭第三方包的回放因载入 tiktoken 报 ModuleNotFoundError，已将其导入移至真实评测路径。现可仅用标准库核验日志、论文与两份 README。 [测试原始记录](research/records/17-offline-audit.json)

## 2026-12-13T09:55:05+08:00 · 18-successor

执行 python -m research.successor research/results，重新解析 20 次相邻版本变动。1080 个有后继的案例中，十种方法按文件存留的调用边均在后继快照复核通过。新增跨文件绑定变更反例。 [测试原始记录](research/records/18-successor.json)

## 2026-12-13T09:56:43+08:00 · 19-data-integrity

对六份冻结结果进行 LF 规范化后生成 SHA-256 清单，验证每个文件独立变更时均触发错误，完整复现会写独立清单。 [测试原始记录](research/records/19-data-integrity.json)

## 2026-12-13T10:57:51+08:00 · 20-archive-solver

增加源码归档上的独立选择器复算入口。在没有 Git 和 Go 的代码路径上重新求解 1611 个目标三元组，核对动态规划、贪心和 HiGHS。 [测试原始记录](research/records/20-archive-solver.json)

## 2026-12-13T12:59:38+08:00 · 21-cooccurrence

python -m research.cooccurrence research/results 事后核对 2388 个由共同调用关系构造的查询。保留与移除来源测试时，CogniVM 最坏覆盖分别有 34 与 20 例高于强贪心，外部包两种设置仍均持平。保留移除后无见证的案例。 [测试原始记录](research/records/21-cooccurrence.json)

## 2026-12-13T13:13:48+08:00 · 22-archive-selection

用户聚焦隐私与记忆，停止旧选题扩展穷举，两个进程人工结束，退出 1。4+5 与 5+4 核验为部分覆盖。两组共完成 7835 个单预算分片，曲线仅按已保存范围计。旧工作完整归档至本地 codex/archive-call-evidence。 [测试原始记录](research/records/22-archive-selection.json)

## 2026-12-13T13:19:01+08:00 · 23-memory-design

用户确认以长期记忆为核心。归档旧方向于 codex/archive-call-evidence@703705c，仅恢复此前由本轮改动的研究文件，保留旧日志。先验设计锁定按不同会话连续支持形成偏好、撤回后与未摄取历史一致的函数。验原 SDK 及网关。 [测试原始记录](research/records/23-memory-design.json)

## 2026-12-13T13:20:46+08:00 · 24-memory-engine

新增可撤回的会话记忆。覆盖多确认门槛、改口、恢复、负证据撤回、乱序会话、压缩、命名空间和规范前缀。按所有切分分别核验四条观察的区间合并。 [测试原始记录](research/records/24-memory-engine.json)

## 2026-12-13T13:21:47+08:00 · 25-exact-controls

四个精确比较基线为按序全量重放、按键倒序早停、SQLite 窗口函数、双向分段索引与阈值堆。实现及随机小例核验独立于主算法。 [测试原始记录](research/records/25-exact-controls.json)

## 2026-12-13T13:22:02+08:00 · 26-real-traces

冻结 7 个工具的 993 条 PyPI 发行版声明，截止 2026-01-01 UTC。再次在线核对元数据和本地摘要。属性为 Requires-Python 原文，源 ID 是发行版本，撤回为模拟。 [测试原始记录](research/records/26-real-traces.json)

## 2026-12-13T13:22:50+08:00 · 27-bounded-oracle

用限制增长串枚举单属性的会话分区与值分区，逐个撤回每个来源，并将所有门槛与独立重放比对。完成长度 5 的全部 2704 种历史。 [测试原始记录](research/records/27-bounded-oracle.json)

## 2026-12-13T13:24:41+08:00 · 28-legacy-replay

从 v1.5.0 标签抽取原版 Python SDK 并隔离运行全部六个有序 OS 改口对，原版删完活动页为空，新模块 q=1 恢复第一项。此处只验证两步反事实恢复。 [测试原始记录](research/records/28-legacy-replay.json)

## 2026-12-13T13:45:21+08:00 · 29-memory-protocol

从 ccfa-research 新建 ccfa-memory，锁定 SIGIR 主任务。三案比较与评分、公开基准指标、开发留出规则和证据计数假说先于主评测记录。此前研究仅作背景。 [测试原始记录](research/records/29-memory-protocol.json)

## 2026-12-13T13:45:43+08:00 · 30-longmemeval

固定作者 LongMemEval-S cleaned 版本及 SHA-256，验证 500 题、23867 会话、246750 轮。13 个重复会话 ID 均与金标无交叠。原始对话仅存 build/datasets。 [测试原始记录](research/records/30-longmemeval.json)

## 2026-12-13T13:47:04+08:00 · 31-cue-counting

实现基于同一次发言的线索子集并集计数。通过 350 个随机支持关系与直接幂集逐一对照，并覆盖回声、互补、空集和并列。 [测试原始记录](research/records/31-cue-counting.json)

## 2026-12-13T13:48:41+08:00 · 32-development

首轮 python -m memeval.dev research/records/dev-v0.jsonl。在 91 题中，v0 78、BM25 79、pooled 80。保留负结果，检验更宽证据边界。 [测试原始记录](research/records/32-development.json)

## 2026-12-13T13:50:42+08:00 · 33-models

校验 MiniLM 稠密检索权重与两款真实抽取式阅读器，运行开发集首例向量计算及 384 词元窗口冒烟。均在本地 CPU 执行。 [测试原始记录](research/records/33-models.json)

## 2026-12-13T13:51:46+08:00 · 34-retained-witness

只在开发集搜索不同发言保留概率、词形规范化和线索权重。求和时按独立保留后至少剩一位见证的概率计入，精确枚举验证。选择顺序为 All@5、All@10、All@1，最后按固定循环顺序。 [测试原始记录](research/records/34-retained-witness.json)

## 2026-12-13T13:52:53+08:00 · 35-freeze

dev 上锁定归一化、独立保留率 0.5，赔率指数 1。主对照 StemBM25 同词形，留出 379 题。冻结前没有检查留出集检索指标。 [测试原始记录](research/records/35-freeze.json)

## 2026-12-13T13:57:09+08:00 · 36-long-ranking

python -m memeval.run memeval/results/main.jsonl 已落盘全量会话排名、逐会话实际 token 计数和分阶段耗时。留出 379 题上 Witness 315，BM25 311，StemBM25 319。没有在主指标上超过同词形对照，保留该结果。 [测试原始记录](research/records/36-long-ranking.json)

## 2026-12-13T13:59:33+08:00 · 37-reader-scoring

原数字测试暴露摘要调用 int.encode 异常，未提交失败版本，修为先转字符串并通过测试。两种抽取模型共享相同问句与上下文上限，右侧截断。 [测试原始记录](research/records/37-reader-scoring.json)

## 2026-12-13T14:03:32+08:00 · 38-dense

python -m memeval.dense memeval/results/dense.jsonl 全量 470 题，114902 次发言、89540 个不同用户文本。检索时每题独立按会话汇聚，跨题只复用相同字符串的向量编码。 [测试原始记录](research/records/38-dense.json)

## 2026-12-13T14:04:42+08:00 · 39-locomo

LoCoMo 仅用文本，查询对应证据按会话投影。全量 1986 题，1527 合格。各类及每段对话的分母与三个截断结果均落盘。 [测试原始记录](research/records/39-locomo.json)

## 2026-12-13T14:07:10+08:00 · 40-stability-theorem

首轮主指标未领先。追加相同支持分布的一项性质，不调整排名参数。用整数表示证据质量，检查全部截断线性函数对应的前 k 集合是否一致。对照子集穷举与所有四段小整数边际收益，验证充要条件。 [测试原始记录](research/records/40-stability-theorem.json)

## 2026-12-13T14:08:15+08:00 · 41-certificates

两套公开基准逐题导出支持度直方图，按精确整数重建证书和使前五集合改变的反例规则。区分不足五个非零候选时的平凡稳定。 [测试原始记录](research/records/41-certificates.json)

## 2026-12-13T14:10:02+08:00 · 42-reader-evaluation

python -m memeval.answers memeval/results 真实 CPU 运行 MiniLM 与 DistilBERT，每款 470 题、六种输入顺序。保留逐例回答摘要与匹配词数。MiniLM 加载时有两个未用于抽取头的池化张量。分数是诊断用强制非空短跨度 F1，不与生成答案的官方评分等同。 [测试原始记录](research/records/42-reader-evaluation.json)

## 2026-12-13T14:12:06+08:00 · 43-window-protocol

事后补充阅读诊断，按留出题型分层各 16 题，锁定 96 个 ID。每个会话滑窗覆盖全部文本，窗口重叠 32，大于候选答案长度 30。全量上下文与每种前五候选共用同一 MiniLM 阅读输出。 [测试原始记录](research/records/43-window-protocol.json)

## 2026-12-13T14:20:51+08:00 · 44-bounded-retraction

重启后续跑的结构化偏好撤回实验已结束。长度 8 共 828 个分片，17,139,600 段历史，70,408,980 次撤回。仅作此前支线的复核，独立于会话召回研究，不计入两项公开基准。 [测试原始记录](research/records/44-bounded-retraction.json)

## 2026-12-13T14:22:44+08:00 · 45-competitive-sets

修订 41 的分母。原始 positive_k 字段仅指至少五个得正分的会话，保留以兼容原始记录。排除正分候选不超过五个或支持数从未超过一的必然稳定情形后，两套语料分别有 241/438、383/1521 题稳定，其中 210、307 题找齐金标。逐题复核了全部整数分布。 [测试原始记录](research/records/45-competitive-sets.json)

## 2026-12-13T14:23:14+08:00 · 46-dialogue-dependence

LoCoMo 按 10 段对话整体交换进行 1024 种穷举。逐题平均差 +0.458 个百分点，双侧 p=0.625，移除最后一段对话后净增益归零。对话等权平均差 +0.512 个百分点，p=0.4375。两种检验均依赖组间交换假设，仅作探索。 [测试原始记录](research/records/46-dialogue-dependence.json)

## 2026-12-13T14:24:46+08:00 · 47-switch-boundary

将同一分布的稳定性判定细化为精确切换边界，输出归一化凹函数混合比例、线性截断点、发生跨界的会话对、边界能否达到。100 组随机小例对照直接有理数评分，另对平局和端点做显式断言。冻结排名未改。 [测试原始记录](research/records/47-switch-boundary.json)

## 2026-12-13T14:25:50+08:00 · 48-boundary-audit

python -S -m memeval.boundaries memeval/results 落盘 1997 个逐题边界。允许在归一化原曲线中混入 10% 任意共享增凹曲线时，两套语料可换集合 17、164 题。混入 100% 时为 197、1138，与原整数证书的不稳定题数完全一致。 [测试原始记录](research/records/48-boundary-audit.json)

## 2026-12-13T14:27:36+08:00 · 49-concave-definition

补充同一支持度分布的证明、单位选择、位宽和时间复杂度，明确后验分析。固定接下来的端点、11 点、101 点敏感性对照口径，限定每条结论的函数族。 [测试原始记录](research/records/49-concave-definition.json)

## 2026-12-13T14:28:26+08:00 · 50-locomo-dense

python -m memeval.locomo_dense memeval/results 对两名说话者使用相同纯文本投影，每对话组一次建库。真实 MiniLM 最大余弦命中数 696/845/1076，依次为 ALL@3、5、10，分母 1527。 [测试原始记录](research/records/50-locomo-dense.json)

## 2026-12-13T14:29:40+08:00 · 51-retention-grid

python -S -m memeval.sensitivity memeval/results。101 点概率网格分别发现 196、1124 题变化，完整增凹类分别 197、1138。第一个换集合的截断函数在两套语料增 4 失 6、增 21 失 37。以构造例验证连续概率族也可能只覆盖部分增凹规则。 [测试原始记录](research/records/51-retention-grid.json)

## 2026-12-13T14:31:56+08:00 · 52-continuous-retention

python -S -m memeval.continuous memeval/results。101 点概率网格未能解释的 15 个变化均以整数 Bernstein 系数证明在整个 [0,1] 内概率排名集合不变。4-38 与 5-92 各需一次区间二分，未决数为零。 [测试原始记录](research/records/52-continuous-retention.json)

## 2026-12-13T14:44:03+08:00 · 53-evidence-ceilings

python -S -m memeval.ceilings memeval/results。对每个错误用固定分布检验是否有足够多的非金标在所有截断下都排在某金标之前。留出 64 次遗漏中 56 次因此无法靠改收益解决，3 次要求超过五个会话，5 次可由某个截断修复。另有 LoCoMo 4 例暂未判决。 [测试原始记录](research/records/53-evidence-ceilings.json)

## 2026-12-13T14:46:01+08:00 · 54-joint-ceilings

对四条未决题使用两个约束的正有理组合排除共同可行性，显式处理平局。仅这四条派生记录发生变化。LoCoMo 的 332 条遗漏均已分类，逐题允许读金标选函数最多挽回 30 题。 [测试原始记录](research/records/54-joint-ceilings.json)

## 2026-12-13T14:51:43+08:00 · 55-full-history-panel

python -m memeval.windows memeval/results 分层 96 题完整扫描结束，核对 34074 个窗口、12307905 个未填充 WordPiece 位置（含问题和特殊符）。整段、StemBM25 和 Witness 的 EM 分别 17、20、20。第二阶段完成，文中将与官方生成式评测明确区分。 [测试原始记录](research/records/55-full-history-panel.json)

## 2026-12-13T14:53:26+08:00 · 56-repetition

python -m memeval.stress memeval/results。在 TurnBM25 前五之外选定同一候选，重复最高重叠发言八次。完全重复时 Witness 和直接去重的 BM25 均为 0/470 换集合，分别添加标点时为 110/470 和 185/470。使用助手回声复核 470 次召回输入不变。 [测试原始记录](research/records/56-repetition.json)

## 2026-12-13T14:54:18+08:00 · 57-limits

阶段 3 的定向边界测试完成。5 个反例覆盖改口与条件例外、反讽、同义词漂移、删直接事实后的间接推断，并确认助手回声不进入用户索引。这些是可复现限制，不是成功率估计。 [测试原始记录](research/records/57-limits.json)

## 2026-12-13T14:55:16+08:00 · 58-review

完成阶段 3 审稿复盘。保留语义和时间边界，加入去重对照、预算对比、两种阅读器和整段滑窗对照。区分可证的集合一致性、证据找齐和回答正确性。 [测试原始记录](research/records/58-review.json)

## 2026-12-13T14:56:29+08:00 · 59-manifest

锁定 13 份主实验与 2 份开发集日志的 SHA-256 和 LF 行尾。提供标准库追踪比较器，唯一豁免为记录时钟的字段。锁定本机实验软件直接依赖。 [测试原始记录](research/records/59-manifest.json)

## 2026-12-13T14:59:36+08:00 · 60-fix-dev-replay

从空目录复现发现历史 dev 脚本引用了后来新增的 StemBM25。固定第一版方法名单后，新生成的 91 行与提交的 dev-v0 逐字节相等。首次目录仅用于诊断。全流程将在独立新目录重跑。 [测试原始记录](research/records/60-fix-dev-replay.json)

## 2026-12-13T15:00:47+08:00 · 61-proof-checker

通过独立验证器检查全部 1997 份分布、406 条失败证明与可行反例。校验器不调用原求解器。首轮流程已在修正开发协议时主动止于稠密建库，保留故障目录。15:00:20 在 build/ae-full-02 开始第二轮。 [测试原始记录](research/records/61-proof-checker.json)

## 2026-12-13T15:02:52+08:00 · 62-offline-tables

离线一键入口复算 15 份原始记录、开发选择、全部主表、异议题和次要诊断。生成 TABLES.md 与归档完全相同。完整运行先校验输入后建立新目录，保留命令日志和输出，拒绝覆盖已有目录。 [测试原始记录](research/records/62-offline-tables.json)

## 2026-12-13T15:05:27+08:00 · 63-artifact-guide

补齐一键复现手册，区分归档验证、完整复算与新目录复核。记录平台、模型版本、授权链接、原始输入体积、预算和短阅读器截断规则。 [测试原始记录](research/records/63-artifact-guide.json)

## 2026-12-13T15:08:12+08:00 · 64-bilingual

中英文研究首页同步原始记录生成的对照、消融与可修复性表。原 README 完整保留为 PRODUCT_GUIDE.md。首次链接检查误将代码块中的 H[r] 后括号当作链接，修正为仅检验正文后通过。 [测试原始记录](research/records/64-bilingual.json)

## 2026-12-13T15:20:55+08:00 · 65-enumeration

使用相同分词器和独立的逐条原文组合穷举法核对 22,419 和 42,348 个题目会话对，所有分布完全吻合。早先用 JSONL 读取单个 JSON 格式的分层名单记录时报错，已按单一 JSON 对象重新读取。 [测试原始记录](research/records/65-enumeration.json)

## 2026-12-13T16:00:14+08:00 · 66-complete-replay

阶段 4 完成。python -X utf8 reproduce.py --output build/ae-full-02 于北京时间 15:00:20 开始，15:59:07 入口成功结束。17 个子命令状态全为零，15 份新日志除时钟外逐字段和归档相等。第二次生成的表格仅 9 行计时不同。保留 [命令输出](research/records/ae-replay-commands.jsonl)、[二次表格](research/records/ae-replay-TABLES.md) 与 [二次哈希](research/records/ae-replay-sha256.json)。 [测试原始记录](research/records/66-complete-replay.json)

## 2026-12-13T16:02:21+08:00 · 67-casebook

阶段 5 复查论文例子。逐题命令输出金标位置、切换边界、各截断结果和遗漏证书。验证 3ba21379 从第 3 个截断开始找全，77eafa52 只换集合不换找齐结果，dd2973ad 稳定却遗漏。 [测试原始记录](research/records/67-casebook.json)

## 2026-12-13T16:07:01+08:00 · 68-manuscript

形成英文题目三选、中文毕设题目、中英摘要、三个可核验的贡献、复杂度、14 组主表与辅助结果、案例和 8 条答辩预案。摘要明确区分事前主检验与事后可修复性诊断。 [测试原始记录](research/records/68-manuscript.json)

## 2026-12-13T16:09:24+08:00 · 69-split-overlap

按完整角色与内容做跨集摘要匹配。无重复问句，377/379 题共享至少一个会话，50 题的金标会话也出现在开发集。剔除 50 题后 Witness、StemBM25、MiniLM 的 All@5 分别为 283、287、291，分母 329。主结论不变。更正 68 日志表格计数为 15 张（含两张分阅读器表）。 [测试原始记录](research/records/69-split-overlap.json)

## 2026-12-13T16:13:35+08:00 · 70-archive-audit

从 3e2bd03 执行 git archive 导出独立 ZIP。逐文件核对解压后的 255 个文件，ZIP 大小 11,141,809 字节，SHA-256 ad1e964f8589fcbdc1672936c9ea31828ec3f43767ef48f41ae95b7955a853ba。验收不依赖现有数据模型缓存，[独立副本的五条验收命令与原始输出](research/records/ae-export-tests.json)全部成功。按共享金标会话全文将 379 题归为 370 个连通组，6 个分歧均来自单题组。该核查不排除语义相似和共享干扰会话。 [测试原始记录](research/records/70-archive-audit.json)

## 2026-12-13 · practical-memory-stage1

Selected correction-driven procedural memory after auditing current engine and adversarial benchmark logs. Existing tests: 13 passed with repository-local temp directory. Prior benchmark scan recorded B update score 4/10, 91.5% context-token saving versus full context, and public LongMemEval Witness 315/379 versus StemBM25 319/379. The numbers are archived prior-run logs, not new claims.

## 2026-12-13 · practical-memory-statefix

Added conservative plural-token normalization to the correction register lexical recall path. This keeps stored values exact and does not add an embedding or LLM call. Added regression tests for plural slot wording and repeated same-session corrections. With `TEMP` and `TMP` set to the repository-local `.tmp`, `python -m pytest -q tests/test_correction_memory.py tests/test_cognivm.py` passed 17 tests. The fixed 20-row practical scenario run reported register `20/20` correct and `20/20` clean, versus naive `12/20` correct and `8/20` clean. Register mean injected value length was `5.7` characters versus naive `8.0`; measured register P99 was `152900 ns` in this run. Raw rows and summary are in `practical/results/`.

## 2026-12-13 · public-memory-eval

Added `memeval/public_eval.py` and `tests/test_public_eval.py`. The evaluator exposes FullContext as a retention-only baseline, BM25, StemBM25, Summary, and a text-only CorrectionRegister projection. Selectors receive only the question, user-turn content, and session order. `answer`, `answer_session_ids`, and `has_answer` are consumed only after ranking for scoring. On the existing local LongMemEval-S dev split (91 questions), the recorded All@5 counts were BM25 79/91, StemBM25 80/91, Summary 54/91, and CorrectionRegister 80/91. FullContext has no ranking cutoff and is reported with null All@k metrics. Raw JSON is in `research/records/public-eval-dev.json`. Focused tests passed 2/2 with a repository-local basetemp.

## 2026-12-13 · held pilot and integration

Recovered from a denied read of the pinned local corpus by rerunning `python -m memeval.public_eval --scope held --output research/records/public-eval-held.json` with the required file access. [Raw held pilot](research/records/public-eval-held.json) contains 379 rows. StemBM25 and the one-slot projection agree on every All@5 hit (319), BM25 gets 311 and Summary 219. FullContext has no cutoff. The pilot's misleading full_context_tokens counts whitespace-separated words in user turns. Discard it for cost analysis. Likewise practical/results/*_tokens are character counts and *_ns includes construction. These 20 edited development fixtures use support=1, and their naive comparator ignores scope. The default engine uses support=2. Added the pilot sources and engine integration, deduplicated exports. `python -m pytest -p no:cacheprovider -q tests/test_cognivm.py tests/test_correction_memory.py tests/test_public_eval.py` passed all 19. Subsequent projections are exploratory given prior access to held scores.

## 2026-12-13 · Procedural demo, pilot audit and manuscript

Added the bilingual quick start, six reviewer challenges, English and Chinese abstracts, pilot tables and eight defense questions. `python -S -m examples.procedural_demo` checked Black → Ruff, verbose before expiry, empty at expiry, and Black after withdrawal. A direct file invocation initially missed the source checkout on `sys.path`. The documented module entry point and both README snippets ran successfully. `python -m pytest -q tests/test_publish.py tests/test_correction_memory.py tests/test_cognivm.py` passed 19 tests with one local cache permission warning. The [held pilot](research/records/public-eval-held.json) has 319 joint hits and 60 joint misses at five for StemBM25 and the one-slot projection. Median build plus query costs from `timing_ns` were 15.0582 and 22.8305 ms respectively. This comparison measures retrieval. Weekly frequency and task-level user value remain unverified. The new memory reproduction entry points and main tables are integrated separately.

## 2026-12-14 · 作用域局部重放与临时覆盖

将全库扫描改为按作用域维护长期获胜值和临时覆盖，按词项定位候选并复核可见值。修复编号复用、遗忘后源事件仍留在内存、读取改变版本、过期覆盖压制长期默认值。`python -m pytest -p no:cacheprovider -q tests/test_correction_memory.py tests/test_cognivm.py tests/test_public_eval.py` 实测 22 passed。`python -S -m examples.procedural_demo` 五次断言通过。独立重跑开发用例仍为 20/20，计时含对象构造，仅供回归。之前对写入和查询的常数或对数复杂度假设不成立，按槽位候选数、词项数、历史长度和临时覆盖条数记账。

## 2026-12-14 · Independent bounded survivor check

Compared the default register in `36ad974` with a direct selection from surviving events. [The report](practical/study/oracle.json) covers 18,521 histories, 77,553 unchanged or single-removal variants and 153,041 clock checks. Both active and recall matched the reference at every clock, including overlapping leases, duplicate assertions and reversals. This bound covers one slot with two values and two sessions, all words up to length three with TTL 0/1/4 and durable length four with tied clocks. `python -m pytest -p no:cacheprovider -q tests/test_procedure_oracle.py tests/test_correction_memory.py --basetemp .tmp/oracle-pytest-01` passed 14 tests. An independent `practical.oracle.replay` under build produced byte-identical output. `python -S -m practical.oracle` verifies the checked-in file without dependencies.

## 2026-12-14 · Multi-topic public projection and latest-cue control

`python -m memeval.public_study --output practical/study` ran against both local, hash-verified snapshots with seed 811. See [tables and protocol](practical/study/PUBLIC.md), [470 LongMemEval-S records](practical/study/long.jsonl) and [1,527 LoCoMo records](practical/study/locomo.jsonl). The earlier pilot had inspected held results. The exploratory multi-topic register gets 319/379 held All@5, matching StemBM25 and LatestCue. On LoCoMo, the corresponding counts are 1,189, 1,188 and 1,189. At dialogue/question 3/95 both projections move the gold session 26 into the first five. Register and LatestCue select identical top-five sets on all 1,997 questions. Register held build/query medians are 28.50310/0.21780 ms versus 23.71900/0.21900 for LatestCue. Both average 13,271.0 cl100k_base tokens per query. No additional retrieval benefit from cross-session support is established. `python -S -m memeval.public_study --verify` passed both corpora. `python -m pytest -p no:cacheprovider -q tests/test_public_eval.py tests/test_public_study.py tests/test_longdata.py --basetemp build/public-study-tests-2` passed 17 tests, resolving the earlier temp permission failure.

## 2026-12-14 · Scoped developer workflow replay

`python -m practical.trials --output practical/study` logged [68 checkpoints × 10 methods](practical/study/trials.jsonl), with [tables and all nine workflow misses](practical/study/TRIALS.md). Seed 811 shuffles policy order over five passes. The [six synthetic histories](practical/workflows.jsonl) have 49 updates and 48 dependent queries. Default Register and scope/TTL-matched LastWrite reach 39/48 and 35/48 exact, 48/56 and 47/56 pair recall, 3/48 and 10/48 contaminated. Nine decisions favor Register and five favor LastWrite. Each wins three histories. Threshold1 ties Register on exact but has 51/56 recall and 6/48 contaminated. Register and LastWrite average 4.08 and 4.44 cl100k_base tokens. Local read medians are 37.25 and 29.85 microseconds and write medians are 44.90 and 2.00 microseconds. Earlier pilot fixtures remain a separate development split. No user study or model answers are implied.

`python -m pytest -p no:cacheprovider -q tests/test_practical_trials.py tests/test_correction_memory.py` passed 19 tests. `python -S -m practical.trials --verify` reproduced all decisions offline using logged token counts. `python -m practical.trials --replay build/structured-replay-811` recomputed counts with tiktoken 0.13.0 and matched every non-timing field.

## 2026-12-14 · Artifact reproduction and red-team boundary pack

Added `reproduce.py --memory-verify` for dependency-free verification of 470 LongMemEval-S rows, 1,527 LoCoMo rows, 68 structured checkpoints x 10 policies, the bounded survivor oracle and the offline demo. `reproduce.py --memory` writes a fresh build directory and never overwrites checked-in traces. Added linked bilingual documentation, `PAPER_OUTLINE.md` result tables, and `practical/study/PROBES.md` with six attacks and explicit unmeasured claims. Targeted artifact suite `python -m pytest -p no:cacheprovider -q tests/test_publish.py tests/test_correction_memory.py tests/test_cognivm.py tests/test_public_eval.py tests/test_public_study.py tests/test_procedure_oracle.py tests/test_practical_trials.py` passed 42 tests. `python -S reproduce.py --memory-verify` passed all four checks. `git diff --check` passed.

## 2026-12-14 · Final clean replay

`python reproduce.py --memory` initially hit the known sandbox read restriction on the pinned 277,383,467-byte LongMemEval-S cache. Re-running the same command with file access created `build/memory-20261214-002133-323402`, regenerated 470 LongMemEval-S rows and 1,527 LoCoMo rows, replayed 68 checkpoints x 10 policies, verified 18,521 oracle histories and ran the offline demo. All four subprocesses exited zero. The fresh directory is retained for inspection. The final full test suite with repository-local temp paths passed 137 tests. Branch remains `ccfa-memory`; no push was performed. The pre-existing untracked `docs/ai-memory-projects-survey.md` was left untouched.

## 2026-12-14 · Defense presentation artifact

Generated `presentation/thesis_defense.pptx` with 14 slides, 16:9 layout, embedded public and structured workflow charts, bilingual-facing headings, slide notes, and a matching `presentation/SPEAKER_NOTES.md`. The PPTX archive contains 14 slide XML files and 14 notes files, size 907398 bytes. `python -m pytest -p no:cacheprovider -q tests/test_publish.py tests/test_correction_memory.py` passed. The presentation repeats only values from `practical/study/PUBLIC.md` and `TRIALS.md`, and labels simulations and negative retrieval results explicitly.

## 2026-12-14 · Promo video

The host had no `ffmpeg` or `ffprobe` command. Pillow and OpenCV 4.13.0 were available, with OpenCV FFMPEG support and `mp4v` writing. Added `promo/build_video.py` and `promo/storyboard.md`. The script reads checked-in `practical/study/trials.jsonl`, `long.jsonl` and `locomo.jsonl`, renders 7 scenes at 1920x1080, 24 fps, and generated `promo/promo.mp4`. OpenCV reopened the output and verified 1,152 frames, 48.0 seconds, 1920x1080 and a readable video stream. The encoder choice and absence of ffprobe are explicit in the storyboard.

## 2026-12-14 · Official landing page polish

Replaced the legacy security-first landing page with a bilingual CogniVM procedural-memory page in `docs/index.html`. It now presents the actual correction/TTL/withdrawal workflow, checked public and structured results, the negative retrieval conclusion, GitHub and manuscript links, a one-click local demo copy action, OpenGraph metadata, and responsive layout rules including a 390px breakpoint. A static link/resource check found all local href/src targets present. Committed as `896cc39`.

## 2026-12-14 · product-polish final verification

On branch `product-polish`, added `DESIGN_INNOVATION.md`, standalone speaker notes, bilingual showcase links, and the file-backed procedural-memory persistence documentation. The new sidecar path is `<db_path>.procedures.json`; a local restart check restored `black`, then recorded a correction and observed `ruff format`, with three serialized events present. No external service or network was used.

Verification from the repository root:

- `$env:TEMP=(Resolve-Path .tmp); $env:TMP=$env:TEMP; python -m pytest -p no:cacheprovider -q` → `139 passed in 20.32s`.
- `python -S reproduce.py --memory-verify` → 470 LongMemEval rows, 1,527 LoCoMo rows, 68 checkpoints × 10 policies, and the bounded oracle (`18,521` histories, `77,553` variants, `153,041` clock checks) verified.
- `python -S -m examples.procedural_demo` → correction, temporary TTL, expiry, and withdrawal outputs matched the checked-in demo assertions.
- OpenCV reopened `promo/promo.mp4` and read the first frame: 1,152 frames, 24 fps, 1920×1080, 48.0 seconds.
- Static resource scan over the README files, landing page, storyboard, and speaker notes found zero broken local targets.

The public retrieval study remains a negative/generalization boundary: Register ties the recorded StemBM25/LatestCue top-five counts rather than establishing a universal retrieval improvement. The structured workflow is a fixed simulation, not a user study. `ffmpeg` and `ffprobe` are absent on this host, so the promotional video uses Pillow and OpenCV `mp4v`. The pre-existing untracked `docs/ai-memory-projects-survey.md` remains untouched.

## 2026-12-14 · Post-commit artifact regeneration

After commit `3ae7728`, regenerated `promo/promo.mp4` with `python promo/build_video.py` and `presentation/thesis_defense.pptx` with `python presentation/generate_ppt.py`. Video generation reported 1,152 frames at 24 fps, 1920×1080, 48.0 seconds, 11,628,014 bytes. PPTX validation reported a valid ZIP with 14 slide XML files, 14 notes XML files, and 907,398 bytes. The regenerated PPTX was committed separately as `2a9b83c`; the video bytes remained identical to the checked-in artifact.

A post-regeneration full suite still passed `139 passed in 29.96s`; `git diff --check` passed. The only remaining untracked path is the pre-existing `docs/ai-memory-projects-survey.md` research draft, deliberately left untouched.

## 2026-12-14 · GitHub delivery

The verified `product-polish` branch was pushed successfully to `origin/product-polish`. Remote advertised the pull-request URL: https://github.com/maile456/cognivm/pull/new/product-polish. The `main` branch was not modified and no force push was used. The pre-existing untracked `docs/ai-memory-projects-survey.md` remains outside the commit set.
<ALL_DONE>

## 2026-12-14 · Deep product-polish rework

This pass addressed the four review blockers without claiming a universal retrieval win.

### Public benchmark diagnosis

`python -S -m practical.failure_analysis --output .tmp/failure-analysis-rerun.md` was rerun against the locally cached, hash-verified snapshots with file access. The recorded strata are selector-visible proxies because LongMemEval-S and LoCoMo do not label typed corrections, revocations, or habits.

- LongMemEval-S: `temporal_update` 169/214, `correction_or_update` 144/149, `habit_or_preference` 45/54, `multi_hop` 239/300, `negation_or_withdrawal` 2/4. Register and StemBM25 are tied in every reported stratum and in the held total `319/379`.
- LoCoMo: `temporal_update` 371/423, `correction_or_update` 55/69, `habit_or_preference` 79/93, `multi_hop` 99/326, `negation_or_withdrawal` 5/6. Register and LatestCue are tied in the total `1189/1527`; the only recorded stratum difference is one additional Register hit in `habit_or_preference`.
- The concrete misses and questions are preserved in `practical/study/FAILURE_ANALYSIS.md` and the rerun output. These results rule out a claim that Register beats BM25 on general retrieval.

The product-specific structured replay remains a separate, typed contract. From `practical/study/TRIALS.md` and `practical/workflows.jsonl`, Register reaches `6/6` exact and `0` contaminated on `expired`, `scope`, and `correction` strata, and `3/3` exact and `0` contaminated on `stale`. The matched controls are LastWrite `5/6`, `0/6`, `0/3`, and Summary `4/6` respectively. Register still fails the deliberately adversarial `one-shot` (`0/3`) and `implicit-change` (`0/2`) strata, documenting its lexical and explicit-event boundary.

### Persistence and artifact checks

- Procedural events now use the main SQLite `procedural_events` table with WAL, `synchronous=FULL`, busy timeout, restart replay, four-instance concurrent writes, and rollback invisibility tests. The implementation does not claim cross-table atomicity for one `ingest()` call.
- Full suite: `$env:TEMP=(Resolve-Path .tmp); $env:TMP=$env:TEMP; python -m pytest -p no:cacheprovider -q` → `142 passed in 64.26s`.
- Offline verifier: `python -S reproduce.py --memory-verify` → LongMemEval-S 470 rows, LoCoMo 1,527 rows, 68 checkpoints × 10 policies, 18,521 oracle histories, 77,553 variants, and 153,041 clock checks, all exit zero.
- PPT regeneration and layout gate: `python presentation/generate_ppt.py` then `python presentation/check_layout.py` → `14` slides, `violations=0`, `max_chars=56`; the checked-in PPTX is `122,865` bytes.
- Dynamic promo regeneration: `python promo/build_video.py` → `1,152` frames, 24 fps, 1920×1080, 48.0 seconds, 13,069,330 bytes. The animation shows the live timeline and changing agent prefix. `promo/interactive_demo.html` is self-contained and has no network dependency.
- The host has no `ffmpeg` or `ffprobe`, so MP4 encoding uses Pillow plus OpenCV `mp4v`. This is recorded in `promo/storyboard.md` and is a reproducibility constraint.
- The landing page was checked in a real browser at 1280px and 390px. The 390px view had no horizontal overflow, and the hero buttons, state card, bilingual switch, tables, and dynamic-demo link remained usable. Static local resource checks found no broken targets.

Historical log entries before this pass mention the superseded JSON sidecar from the earlier implementation. Current README, Chinese README, design document, and code use only the SQLite `procedural_events` table. The old entry is retained as audit history.

### Before → after

| Review point | Before this pass | After this pass |
|---|---|---|
| Public retrieval claim | Easy to overread as a general memory win | Explicitly negative: Register ties StemBM25/LatestCue on the public totals, with concrete failure strata |
| Product-state evidence | JSON sidecar and toy wording | Transactional SQLite table, WAL/full sync, restart/concurrency/rollback tests |
| Presentation | Dense 14-slide deck | Evidence-first 14-slide deck, layout gate reports zero violations |
| Promo | Static text-card video | Dynamic timeline/browser-style animation plus self-contained interactive HTML |
| Website | Product claim and evidence were easy to conflate | Hero, demo, tables, bilingual controls, and 390px responsive check make the scoped-state claim explicit |

No `git push` has been run for this rework yet. The pre-existing untracked research draft `docs/ai-memory-projects-survey.md` remains untouched.

## 2026-12-14 · GitHub About and Pages

The About homepage field resolved to `https://maile456.github.io/cognivm/`. The live page returned HTTP 200 but served the old proxy title from `main:/docs`. Prepared `product-polish:/docs` for publication with a self-contained local demo and branch-qualified README and manuscript links. The survey draft is excluded from Git. `python -m pytest -p no:cacheprovider -q` passed 142 tests in 50.49 seconds. `python -S reproduce.py --memory-verify` passed the public traces, structured replay, oracle and demo. The deploy source and public response are checked separately after push.

## 2026-12-14 · Narrated and subtitled promo artifact

Added offline narration and subtitle generation for the promotional video. `promo/build_audio.py` synthesizes six timed Chinese SAPI segments at the existing six scene boundaries, pads each segment to its exact window, writes a 48.0-second mono `promo/voiceover.wav`, writes bilingual `promo/subtitles.srt`, and uses the bundled `imageio-ffmpeg` binary to burn subtitles and mux AAC audio into H.264 `promo/promo.mp4`. The host default SAPI voice is Microsoft Huihui Desktop (`zh-CN`).

Validation from the repository root:

- `python promo/build_video.py` followed by `python promo/build_audio.py` completed sequentially.
- FFmpeg decode with both `0:v:0` and `0:a:0` exited zero.
- OpenCV reopened the final MP4 as 1,152 frames at 24 fps and 1920×1080. The final file is 1,054,890 bytes.
- The WAV is mono, 22,050 Hz and exactly 48.0 seconds. All six subtitle windows have speech before their end boundary, with no clipped segment after the rate and copy adjustment.
- A rendered frame at the evidence scene was visually checked. It shows `39/48` versus `35/48`, `319/379` and `1189/1527`, with the bilingual subtitle kept below the evidence card.
- The full suite passed `143 passed in 49.04s`, including `tests/test_promo_audio.py`.

The media build is local-first and does not claim a professional voice actor or a user study. The `ffmpeg` binary is supplied by the already installed `imageio-ffmpeg` package, while the narration voice is the Windows SAPI default.

## 2026-12-14 · Pages deployment and media correction

The GitHub repository About homepage remains `https://maile456.github.io/cognivm/`, and GitHub Pages is now configured to publish `product-polish:/docs`. Deployment for commit `b2fc34a` completed successfully. Live checks returned HTTP 200 for both the homepage and `/interactive_demo.html`; the homepage title is `CogniVM — Memory that stops repeating old decisions` and the demo title is `CogniVM — Interactive memory demo`.

During the final promo frame audit, the evidence scene was corrected to use only `split=workflow` rows from `trials.jsonl`, changing the displayed structured result from the erroneous combined `55/68` to the checked-in `39/48` and `35/48`. The subtitle was shortened and reduced to 13pt so the bilingual caption no longer covers the evidence card. The regenerated MP4 decodes with both video and audio maps, contains 1,152 frames at 24 fps and 1920×1080, and its WAV source is exactly 48.0 seconds.

## 2026-12-14 · Verified About link and synchronized the final voice track

GitHub About links to `https://maile456.github.io/cognivm/`. Pages reported `built` for `product-polish:/docs`. Both the homepage and `interactive_demo.html` returned HTTP 200 and matched the checked-out HTML after normalizing line endings. The two READMEs and the package homepage now link to this same site.

The film keeps six scenes and splits the narration into 11 bilingual cues. The five state changes each have their own line. Expiry clears verbose output while the formatter remains Ruff. The experimental frame now names LatestCue so viewers can identify which baseline tied Register. Both scored 319/379 on held LongMemEval-S and 1189/1527 on LoCoMo. StemBM25 scored 319/379 and 1188/1527. Simulated workflow exact matches were 39/48 for Register and 35/48 for LastWrite.

- Ran `python promo/build_video.py` then `python promo/build_audio.py`. The silent draft stays in `build/`. The local Microsoft Huihui Desktop voice produced 11 cues at 1.00× tempo, with a minimum of 0.335 seconds of trailing padding. The generator trims silence and checks the duration before replacing the film.
- Inspected the 11 cue previews and checked the revised results frame at 34.5 seconds. Captions sit below the content. FFmpeg `-xerror -map 0:v:0 -map 0:a:0 -f null -` decoded 1,152 frames and the AAC track without errors. The H.264 MP4 is 1920×1080 at 24 fps, 48.0 seconds, 1,163,234 bytes. Its SHA-256 is `b32312b1f41d69828c74b07396164d3d39a878300c48b5560b79c01b5a338a6c`.
- `python -m pytest -p no:cacheprovider -q tests/test_promo_audio.py` passed 2 tests in 1.55 seconds. The decoded AAC matched the WAV at correlation above 0.95 in each window. All 11 windows contained audio followed by at least 100 ms of quiet. These checks measure timing and signal agreement, not pronunciation.
- `python -m pytest -p no:cacheprovider -q` passed 144 tests in 54.26 seconds. `python -S reproduce.py --memory-verify` passed 470 LongMemEval-S rows, 1,527 LoCoMo rows, 68 checkpoints across 10 policies, 18,521 histories, 77,553 variants, 153,041 clock checks and the local demo.
- Git initially could not read files moved out of a Windows private temporary directory. Publishing now stages each output beside its final path to inherit the project directory permissions. All three SHA-256 digests stayed unchanged. Git read all three files from the desktop account. The final suite passed 144 tests in 52.95 seconds and offline verification passed again.

## 2026-12-14 · Graduation task 1 — every returned field and registered descendant

Before implementation, a synthetic S2 appointment was visible in the Python MCP prefix for both shared contexts. The Go prefix suppressed it but the JSON `l2_paged_blocks` retained the marker. Python reported two corrections erased while one was visible until restart. The current Python and Go regression tests inspect complete responses, explicit approval, expiry, mutations and registered sources. The Python path also exercises a diamond graph, migration and transaction failure. `python -m pytest -p no:cacheprovider -q tests/test_governed_memory.py tests/test_privacy.py tests/test_mcp_server.py tests/test_cognivm.py tests/test_correction_memory.py` passed 41 tests in 2.86 seconds. `go -C gateway test -mod=readonly -count=1 ./...` passed the core package in 3.851 seconds. Four command packages have no tests. `go -C gateway vet ./...` and race tests passed. The shared-view test ran in Chrome at 390 and 1280 px. No raw marker or overflow appeared in either shared mode. Hosts, old backups, disk remnants and unmanaged copies remain outside the logical removal guarantee.

## 2026-12-14 · Graduation task 2 — consent desk and evaluation

- Added a local owner desk and a four-turn detector. The production desk has no switch to disable the exposure gate. A grant stores only a code from a reviewed vocabulary. Editing removes old views. Recovery reads replacement tags even after the replacement expires. The desk keeps at most three preceding questions in RAM and discards the history on a domain change. Model responses do not enter this history.
- Windows fixture cleanup initially failed because SQLite's transaction context did not close a connection. Explicitly closing the connection fixed cleanup. Re-ran `python -B -X utf8 -m graduation.workflow --run --model --out build/graduation/final-workflow`. 168 observations verified. In 24 restricted requests the source marker appeared 24 times with gating removed and zero times with gating enabled. Six approved suggestions supported 12/12 matched choices versus 8/12 without suggestions. Source-only deletion cleaned 0/12 fixtures, registered lineage cleaned 12/12, with unrelated controls preserved. These are synthetic interventions, not a user study.
- `python -B -m pytest -p no:cacheprovider -q tests/test_graduation.py tests/test_privacy_study.py` passed 26 tests in 3.82 s. `python -B -m graduation.check_browser` passed Chrome 1280/390 px, zero errors and overflow, 2 removed and 0 remaining in both cases. The test also covers a failed edit and a restart after expiry.
- The 1,250 generated conversations cover 250 facts in 50 families. Across 1,125 held cases the windowed rules got 830 correct, macro F1 0.749224 versus 0.657778 for legacy whole-dialogue rules. The 45-family paired bootstrap interval for the difference is [0.015175, 0.180112]. Of 225 S4 examples 25 were classified S0. On 8,000 public Chinese PII examples plus masked mates the localized Presidio configuration scored F1 0.984320 versus 0.913612 for the prototype. The recipient-domain proxy on 490 CIMemories tasks removed 1,880/2,450 disallowed slots and reduced positive-score coverage from 472 to 323 tasks. No official generation score is claimed.
- Reference 3B trial, 135 held examples, seed 811. The rule-only macro F1 was 0.744680, the cascade 0.511025 and zero-shot 0.179053. The cascade made 74 calls with zero S4 misses in this sample. A second process produced different predictions. See the reproduction report for sensitivity. Human labels remain outstanding. The survey draft is excluded.

## 2026-12-14 · Graduation tasks 3–4 — reproducibility, website and defense media

The managed reproduction ran on verified Qwen2.5-3B-Instruct Q4_K_M and llama.cpp b13171. Reusing the original process reproduced 675/675 classifications and routes. Two fresh servers, tested with and without contention, agreed with each other. Relative to the original process the five paths changed 27/14/22/13/0 predictions or routes. The cascade got 71/135 instead of 72/135. Median latency was 33.209 ms alone and 716.615 ms alongside the other server. All 168 workflow records were stable. The cause of the classification differences is undetermined. `python -B -S -m graduation.reproduce --verify` verifies all archived classification tables and reports the drift. Optional `--strict` detects it with exit 3. All servers started for this run were stopped.

`python -B -m privacy_study.check_site` passed Chinese and English at 320/390/820/1024/1280 px, including the grant interaction, copy fallback, six measured bars and local link targets. The former homepage remains at `docs/procedures.html`. `python -B -S -m graduation.check_media` checked 16 slides against all 16 scripts, two screenshot slides, 11 native table slides, and a 1,200-frame 1080p24 H.264 recording made from the working desk. The 50 s video decoded fully with audio in all 10 Mandarin caption windows. SHA-256 696b41457d2ee0a05e14137070be2d0c09096b0a84d74aea94a35b06bdea424e. The deck was opened and rendered using PowerPoint. Both old and new media remain available.

## 2026-12-14 · Shared-view transport regression

`python -B gateway/check_shared_view.py` twice observed Windows error 10054 on a deliberately rejected POST. A split-body probe reproduced six resets in 24 requests. The shared-view handler now drains a bounded body under a deadline before returning 403. The rerun returned 24/24 denials for each shared-mode body condition and 24/24 successes for the private control. Rejected content was absent from the final snapshot. All seven compatibility checks passed after the change, including Go vet, race, 10 runs of the split POST test, four browser cases and both historical offline checks. `graduation/results/compatibility.json` retains the original failures and exact commands.

## 2026-12-14 · 工作台跨标签页与编辑回归

场景切换后，旧标签页的读取和修改请求现在必须携带与服务端一致的 `expected_context`。不一致时只返回 409 和提示。前端在切换时清空显示并忽略迟到的回答。查询、编辑和新输入各自重置草稿或授权，样例重置上文及任务域。已经显示在另一窗口的内容仍需所有者主动清除。

首轮专项检查有 12 项因旧临时目录访问受限而未开始，另有一次 Windows 拒绝 POST 时提前断开。改用独立临时目录。工作台在返回 403 前限时读取并丢弃小请求体，不解析或执行被拒请求。补充分包拒写后原记录仍存在的断言。`python -B -m pytest -p no:cacheprovider -q tests/test_graduation.py tests/test_privacy_study.py tests/test_governed_memory.py` 修复后 39 项通过，耗时 4.73 秒。`python -B -m graduation.check_browser` 在 1280 和 390 像素均通过旧页拦截、草稿隔离与迟到回答隐藏，删除 2 项、残留 0 项，未见脚本错误或横向溢出。原始日志在本机 `build/graduation/qa/desk-*.log` 与 `build/desk-qa/browser.json`。

## 2026-12-14 · 独立盲审样本的预测冻结

原模型批次和空白盲审表各含 135 组，按 ID 仅重合 13 组。使用 `python -B -S -X utf8 -m graduation.blind_trial --run --out graduation/results/blind` 让本机 3B 服务按盲审样本重新预测。五种方法共记录 675 个预测，零样本、级联、去 L0、末轮、规则分别调用模型 135、77、109、42、0 次，不计预热。文件只保存编号、预测、耗时和路由。`python -B -S -m graduation.blind_trial --verify` 已核对 135 个编号及校验值。盲审测试和原有参考批次复核共 5 项通过，耗时 1.02 秒。独立评审及存在分歧时的裁决留待真人完成。忽略根目录的裁决表与共识文件，评语不进公开版本。

## 2026-12-14 · 论文、开箱资料与整体验收

按正式任务书八项整理 `graduation/ACCEPTANCE.md`，工程文档与 `graduation/TEST_REPORT.md` 互相链接。中英文首页给出明确分支的克隆命令，官网增加验收、实验与测试入口。公开 Word 初稿、源文与生成脚本在 `graduation/thesis_draft.docx`、`graduation/THESIS.md`、`graduation/build_thesis.py`。Word 16.0 实际导出并逐页检查。收紧附录后恢复到 18 页，9 张原生表、2 张嵌图、12 个原生脚注。论文表格与原始记录、脚注链接、图像及 16 页 PPT 讲稿通过交叉核对。`build/graduation/blind_review.zip` 为独立离线评审包，Chrome 离线导入、导出、重新载入的 135 行保持一致，等级和理由全空。

`python -B -m graduation.qa` 的 14 条标准命令均以 0 退出。记录见 `graduation/results/final_qa.json`。191 项 Python 测试在 59.93 秒内通过，Go 两个包普通测试和竞态检测通过，另三个命令包无测试，vet 无诊断。工作台两个宽度、网关四种受限组合及官网双语五种宽度通过。重跑存储及策略，核验 168 条工作流记录，选择题复用留存输出。视频 `promo/privacy_demo.mp4` 完整解码 1,200 帧，十段字幕均有音频信号。补入官网入口后再跑八项材料及评测包测试和五种宽度的双语浏览器检查，均通过。

独立执行 `python -B -S -m graduation.reproduce --verify --strict` 确认返回 3，模型重启后的路由或预测差异仍然存在，纯规则及工作流未见差异。盲审成绩、真实用户效果与学校验收均未宣称完成。公开材料不含原始任务书、私人评语、签名或个人数据库。后续需要两位评审独立精标、第三方处理分歧、学校模板排版、导师审阅、查重及答辩。

## 2026-12-14 · 工程复核 1：工作台读路径与多连接写序

- 基线 f945a78：两个提前打开的 SQLite 连接依次提交 A、B、C，逻辑时钟为 1、2、1，卡片逆序错误为 B、C、A。现在持有写锁后读取索引最大值，保留撤回行的时钟；交错写入、并行写入与重启均有回归用例。已有历史时钟不重写，同值按 rowid 排序。
- 先按策略选择本次查询需要的 ID，再批量读内容；卡片批量取来源与后代。无到期待清理项的临时库（1000 条来源、500 个授权）实测卡片查询 3003→5 条 SQL，公屏查询 2003→4。初测和复测的卡片中位耗时有显著波动，未以其中最快值作为稳定承诺。脚本：python -B -S -m scripts.bench_desk。
- python -B -m pytest -p no:cacheprovider -q tests/test_desk_scale.py tests/test_cognivm.py tests/test_governed_memory.py tests/test_graduation.py：58 passed。工作台旧、新读取逻辑与同一版存储的配对走查：142 张卡片相符，192 个查询差异为 0。临时原始记录 build/polish/desk-{before,second,final,compare}.json。

## 2026-12-14 · 工程复核 2：私密卡片管理与实拍演示

- 私密库新增本地搜索、任务/范围筛选、每批 12 条的渲染和键盘预览。切场景清空筛选、草稿及列表。区分临时库与持久库，明确授权原文和建议的区别。
- python -B -m graduation.check_browser：1280、390 两档实测均无脚本错误和横向溢出，旧页冲突、迟到响应、组合筛选、13 卡分页、删除探针均通过。python -B -m privacy_study.check_site：双语官网 320/390/820/1024/1280 通过。保留论文原截图，另存 docs/assets/desk-workspace.png。
- python -B promo/build_privacy_video.py --output-dir build/polish/promo 录制真实临时库，复用原配音和字幕。python -B -S -m graduation.check_media 验证替换后的 50 秒视频：1200 帧、10 段字幕及声音信号、完整解码通过。旧成片由 Git 保留。

## 2026-12-14 · 工程复核 3：确认记忆跨重启

- 复现：SDK 正反馈只更新内存；下次启动没有恢复确认过的条目。改为先在写事务核对所有来源、状态与期限，再更新确认投影；失败不会提前增加票数。保留待确认与负反馈的会话范围。多来源条目不降格为单来源精确事实重建。
- 同样的字面内容在不同实体、任务域、现实或虚构语境下不合并、不互相替换。延迟确认按投影写入顺序重放。
- tests/test_feedback_replay.py 新增 10 个回归检查；与 SDK、工作台、程序记忆、MCP 等八个文件合计 92 passed（build/polish/feedback-test.log）。

## 2026-12-14 · 工程复核 4：装得上，也能安全切换新旧库

- 修复源码可用、安装后没有工作台的问题。拆出 cognivm.cli / desk / server，随 wheel 分发 desk.html；保留 graduation.desk 的旧库语义。临时演示不读个人库，新入口遇到旧库要求明确选择。损坏库、重放失败、端口冲突和中断均有资源回收回归。
- “我不要少糖，要全糖”、取消预约、同域多条不同候选不再按词表顺序给出新授权。保留“不加糖”等正向要求。只做有限措辞判断。单次撤销覆盖同来源同域的重复直接授权，编辑中断恢复只查控制元数据；本机模型返回空白时展示真实筛选结果。
- python -B -m pytest -W error 运行工作台、建议、规模、CLI、反馈五组测试 87 passed。Windows Python 3.10.19、3.13.12 的空虚拟环境分别安装同一个非 editable wheel，python -I scripts/smoke_wheel.py 实启 HTTP、校验内置页面并重开带授权的临时 SQLite，均通过；console --help 均为 0。日志：build/polish/install-20261214173356/smoke.log 和 build/polish/desk-regression.log。

## 2026-12-14 · 工程复核 5：性能证据与使用说明

- 同一脚本分别在 f945a78 的 git archive 和新工作台临时 WAL 库上核对卡片、顺序、授权与公屏返回。每档独立统计 SQL，预热 2 次，再计时 25 次。1,000 来源 + 500 授权：私密列表 3,003 → 5 条 SQL，中位 68.085 → 45.488 ms；公屏饮食召回 2,003 → 4 条，中位 46.763 → 26.470 ms。公屏最大值反而从 53.170 升至 61.037 ms，不能保证每次更快。对照不是端到端或并发压测。
- graduation/results/desk_scale/BENCHMARK.md 列出三个规模、上下界、复测命令和原始样本链接。新增测试从日志重建表格，在临时库实测读预算。工作台、说明文档、QA 与基准专项合计 23 passed（build/polish/release-preflight.log）。
- 双语首页、README、工程报告和答辩演示入口一致；旧网关文档标注版本边界。Chrome 320/390/820/1024/1280 px 各两种语言、19 个链接与复制反馈通过（build/site-qa/report.json）。

## 2026-12-14 · 工程复核 6：验收流程与 CI

- 验收器逐项输出独立日志，原子更新状态及 SHA-256，记录超时、中断、未启动与失败，失败后继续收集其余结果。增加 --verify，只核对已保存记录。增设 Windows / Linux 安装包检查和 Linux 完整验收工作流，远端执行与本机验收分开。
- tests/test_release_qa.py 在本机 7 passed。python -B -S -m graduation.qa --verify：5/5 退出 0（build/graduation/qa/20261214T093901-966774Z/summary.json）。归档的 3B 级联相对原服务仍有 14/135 个预测或路由变化，纯规则 0，工作流差异 0。此次未重新推理，不把日志可核验等同于模型稳定。盲审只核对编号与预测。

## 2026-12-14 · 工程复核 7：拆分发布与远端自动化

- 首次独立导出的候选源码包通过 14/14 项验收，Python 3.10.19 和 3.13.12 各 261 passed。GitHub 拒绝新增 Actions 工作流，原分支没有被修改。完整候选和配置留在本机 codex/desk-ci 分支，没有修改账户授权。
- 对外分支不带工作流，也不声称有远端 CI 结果。保留完整本地验收器和贡献者说明。重新导出不含工作流的源码包进行验收。

## 2026-12-14 · 工程复核 8：发布包复验

- 对不含工作流的 26683f7 执行 git archive 并独立解压。Python 3.10.19 下 261 passed / 22.90s；3.13.12 下 261 passed / 25.56s。python -X utf8 -B -m graduation.qa 的 14/14 项通过，包括 Go test、vet、race，168 条存储与策略复核、浏览器和音视频。逐项重算 14 份日志哈希，校验测试后归档源文件字节均未改变。实测值与边界见 graduation/TEST_REPORT.md、graduation/results/polish_qa.json。
- 本机 dist/polish-26683f7/ 内含实测源码 ZIP、安装 wheel、检查原始日志和 SHA256SUMS。另核对 23 个安装包文件、基准 21 个源码摘要和 190 处文档本地链接。验收完成后仅追加本段、报告和结果 JSON，文档/表格专项 8 项通过。原始日志留本机，主干及原有论文改动、未跟踪调研文档与学校个人材料均未纳入本次变更。

## 2026-12-14 · 1/5 确认与投影

修改实现前在 86b13cc 运行第一批 55 条行为合同：53 失败、2 通过（本机 build/refactor/contracts-red.log）。其中投影 17 失败、2 通过。自动规则只在单证据确认事务内落库；精确提取与分页按主体、任务域、模态隔离，并保留明确的独立程序记录。拒绝与未确认不触发正式投影，旧版不合格投影不重放。测试注入 SQL 失败覆盖直接写入和延后确认。
python -B -X utf8 -m pytest -q tests/test_projection_contract.py tests/test_feedback_replay.py tests/test_cognivm.py tests/test_correction_memory.py tests/test_governed_memory.py：63 passed（本机 build/refactor/s1.log）。尚未执行发布验收。

### 2/5 现行版本与纠偏

即时和延迟确认事务登记单一槽位，永久改口退休旧值；临时选择不删除基底，过期可恢复。历史记录需重新核对并作为新版本确认，不继承旧许可。旧工作台库没有版本证据的卡片先留作管理。Desk 与受信 SDK 读取共享决策，普通 MCP 排除 Desk 数据。合并上文须重新预览，个人 S3 特征仅显式同意后跨会话保留，按域匹配及撤销。
先复现旧库迁移、主动恢复与临时编辑 3 个新增失败（more-red.log）。本机 build/refactor/s2b.log：版本、纠偏、原工作台、反馈、规模、建议、基准、投影八组 122 passed。规则限显式单槽改口，不代表通用自然语言冲突消解。

### 3/5 用途筛选与回放

在 86b13cc 独立归档的 Desk 跑 288 行，在新 Desk 跑 864 行。48 对开发探针（非盲测、非官方分数），原版/域内全开、字面重合、用途约束成对正确 0/48、5/48、44/48；无关触发 48、6、0；相关包含目标 48、11、44，4 个漏例见 graduation/PURPOSE.md。用途约束 P95 407.9 μs，域内全开 373.7 μs，不宣称更快。python -B -S -m graduation.purpose_trial --verify 复算通过；本机 s3.log 90 passed。
纠偏专项 python -B -S -m graduation.boundary_trial --check 复跑对齐 1560 行（不含耗时）。重启后近表达明示 10/10 对默认 0/10，远改写 0/10，撤销重启 0/10。原始记录与脚本同存 graduation/，详见 BOUNDARIES.md。

### 4/5 只读 Agent 与工作台

新增显式 --desk-reader --db 文件，使用 SQLite mode=ro，工具列表仅 memory_recall，不运行 Schema 初始化或主动过期清理。单独核对 Agent 建议，公屏撤销与 Agent 撤销分开。私密手动浏览不触发自动回答。保留旧版公屏原文和旧许可并存的兼容行为，新授权摘要优先。修正回归中 PUBLIC 未导入及旧许可优先级后，phase4-format.log 95 passed；浏览器实测 1280/390 两宽度，无脚本报错或横向溢出，实际点击合并预览、临时覆盖、双授权、纠偏与撤销。真实 stdio 三进程 16/16 符合固定脚本预期，5 次有建议，11 次无建议，合成原文标记出现 0 次。参见 graduation/AGENT_TRIAL.md，非 LLM 准确率。

### 5/5 对照、边界与验收候选

补做独立状态机：原生 SDK 在覆盖到期或删除时错误淘汰长期页，另发现评估时钟不一致、编辑中断窗口和待确认 Desk 入口问题。先记录 7 个失败，再让版本视图使用请求时钟、只清除永久退休页，编辑提交同时标记被替换来源。rc-versions.log 71 passed，final-target.log 30 passed（用例有重叠）。真实重跑两次公开记忆与开发者任务、隐私 19116 行、3B 本机推理 135 组及 168 条工作流。3B 对旧服务级联 14 条差异、与独立冷启动非计时字段一致；不是每次推理都可逐字复现。千条公屏中位数 12.846 → 18.486 ms，成本上升；另一次未配对运行 62.465 ms 也留档。参见 graduation/DECISIONS.md。新增 6 个完整验收项，保留 5 项离线历史复核入口。候选待独立验收，尚未推送。

### 验收结论 · 5c6a99a

独立 git archive 解压后 python -B -X utf8 -m graduation.qa，20/20 项退出 0。Python 3.13.12：341 passed（81.86s）；3.10.19：同批 341 passed（93.61s）。Go test、vet、race 通过。实测 1280/390 工作台和共享页，320–1280 五宽度双语官网；50s 视频 1200 帧、10 条字幕时段均有音频、完整解码通过。两版隔离 wheel 安装和只读 MCP 查询撤销通过；最初额外安装探针写成字面换行导致空响应，修正探针后复测，两版均通过。用途实跑 864 行、纠偏 1560 行仅计时字段不同。
核对 20 项日志哈希、263 处本地链接、27 个 wheel 文件、25 项基准代码摘要、归档受测文件逐字节未变。见 graduation/results/refactor/acceptance.json 和 graduation/TEST_REPORT.md。本地 dist/decisions-5c6a99a/ 放置干净源码、wheel、checks.zip 和 SHA256SUMS。预留用户论文及调研文件不纳入提交；评分边界、4 个用途漏例、升版时旧卡需复核、耗时上升与未完成人工盲审见 graduation/DECISIONS.md。最后提交仅追加验收凭据和文档，发布目标仅 product-polish。

### 2026-12-14 · 读取路径回归与修复（3995051 后）
- 先跑 tests/test_read_paths.py：3 failed、2 passed（重复解密、无条件重发、相同授权重复计算）。修改后含版本、撤销、并发、用途等七套测试 75 passed。浏览器 1280 / 390 两档通过，无页面异常或横向溢出；测试日志 build/next/read-{red,green}.log 和 browser-read.log。
- 私密卡片按连接写计数与跨连接提交版本失效；返回副本，退出私密、清空、关闭即释放。客户端显式提交随机修订号，未变才返回 null，旧调用方照常获取列表。查询只复用一份无正文的索引，每次重新检查授权、读取选中内容与判断用途。相同表示只计最新一条；过期、回拨和事务内绕开旧快照。耗时另用同机前后对照测量。

### 2026-12-14 · 真人评测工具（不冒充真人实验）
- 先写导入、重复会话、撤回和无配对失败测试；首次模块缺失，追加两项红测后修复。人评与工作台 33 passed，其中人评 7 项。Chrome 390/1280 宽度各走通盲审与试用两条合成路径；日志 build/next/fieldkit-{desk,browser}.log。
- 新增两套独立乱序 135 题、仅争议题仲裁、冻结预测评分，和专库八日交叉试用、事前需求、评分、退出、配对汇总。仅分发三个独立 ZIP，不提交组织者映射、答卷或个人库。流程见 graduation/FIELDKIT.md。无真人参与或实得问卷。

### 2026-12-14 · 用途判定与独立重放
- 15 个用途测试先失败；不同正文重复解析先测得 15 次，改为按次准备过滤器。按任务、主体、请求动作与对象选择，不查试题 ID 或预设回答。最新合并测试 201 passed（build/next/final-core.log）。
- 开发 48 对：44 → 48；第一次独立集 36 对：24 → 27，误触 2 → 5。该集转为诊断，迭代后 34/36。第二组预先另冻 48 对：17 → 25 → 25，目标唯一 19 → 29 → 29，误触 5 → 8 → 6。保留负例，不再按挑战集调参。三版分别 2376 条新决策与归档逐条相同（除计时），见 graduation/INTENT.md 和 build/next/final-check.log。

### 2026-12-14 · 语义纠偏与前端验收
- 双勾选 S3 语义授权，默认仍零推理依赖。接入前三项接口测试失败；此次用途选择和跨连接撤销也先跑出 3 项失败，修复后纳入上述 201 项。陈旧管理操作收到失效信号就清屏；下一次直接工作台召回也丢弃失效卡片。浏览器真实操作 1280/390、离线模型、撤销、仅本次指定或不用记忆均通过（build/next/browser5.log）。手动选择不计自动命中。
- 三轮语义试验 1216 / 1952 / 2688 行全部保留。第二轮相邻属性误升 16/16；最后另冻 16 主题：26/32 改写触发，困难反例误升 3/48；原 10 主题远改写由 0 到 4，仍漏 6。晨泳改写实测可触发，但“我的自行车停放地点”换成“我把单车停在什么地方”仍漏（早期浏览器试跑 browser3.log），未针对这句话加规则。再次推理 2688 行一致（build/next/semantic/rerun.log）。详见 graduation/SEMANTIC.md。

### 2026-12-14 · 对照复测
- 临时 WAL、交替三轮，各 15 次，所有计时保留。千来源热卡片合并中位 43.983 → 0.189 ms，热公屏 22.476 → 4.908 ms，未修改状态 JSON 323025 → 220 字节。写后仍需重建，机器负载波动较大，逐轮结果见 graduation/READS.md；回执与验收器测试 10 passed。
- 本机重跑 LongMemEval-S 470、LoCoMo 1527、结构化 68、隐私实验 19116 行。排除已声明的耗时字段，与历史记录差异均为 0。原始数据 build/memory-20261214-201356-749375、build/next/privacy；行数与 SHA-256 见 graduation/results/round2/replays.json。
- 第一轮本机 3B 运行会话中断，83 行不计。新目录 cold3b 重跑完整 135 组 × 5 方法、168 条工作流；相较旧常驻服务级联差异 14 条、工作流 0，与上轮冷启动同决策。规则 99/135，级联 71/135；不以脚本通过掩盖原模型漂移。原始模型与工作流见 graduation/results/round2/。

### 2026-12-14 · 可复现入口与试用包
- 整理双语入口、历史实验标识、硬件与人评限制；10 份说明的本地路径逐项通过。以本轮最终运行时重新打包 build/next/fieldkit-final/，三份 ZIP 的 CRC、两份 135 题、参与者程序与源码逐文件一致性及独立解压 trial.py --check 均通过。组织者保留映射，不在 Git 分发。
- 额外 GPU 复核在模型第 59 组收到 llama.cpp bad allocation，失败记录见 build/next/confirm3b/server.log；不合并入已有完整运行的分数，另用 --gpu-layers 0 在新目录重测。

### 2026-12-14 · 发布前终检（只追加回执，不修改受测源码）
- 候选 6cd9c07 干净源码包：26/26 验收命令退出 0。Python 3.13.12、3.10.19 分别通过同一批 450 项；Go test、vet、race 通过。双版本空环境安装同一 wheel 后 CLI、网页、SQLite 重启与授权通过。核对 28 个安装文件、26 个基准指纹、321 个本地链接及所有验收日志，源码包未被改写。见 graduation/results/round2/acceptance.json。
- 干净包另跑真实 CPU 语义推理 2688 行及启用模型的 390/1280 浏览器流程。五份新增题表中共 456 个输入字段在运行时 Python 源码中逐句检索为 0 命中；未将题表打包为运行时资源。此检查不等于证明没有数据偏差。
- GPU 额外复跑失败后，CPU 独立重测完整 135 组 × 5 方法和 168 条工作流。对比本轮完整加速运行：规则 0、级联 1、零样本 1、去 L0 2、仅末轮 1 条预测或路由差异，工作流 0；原始文件 graduation/results/round2/cpu/。软件测试通过不代表推理逐位一致。
- 本地 dist/round2-6cd9c07/ 有源码 ZIP、wheel、实测日志 checks.zip、SHA256SUMS，已核验 CRC 和哈希。真人评测仅分发 build/next/fieldkit-final/ 中对应的独立 ZIP；须组织者落实同意及审批，未招募、未代填。保留原有未提交论文和综述。
