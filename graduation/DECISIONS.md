# 已记住，不等于现在该提起

> 历史版本记录。后续实现与独立结果见[用途复测](INTENT.md)、[可选语义模型](SEMANTIC.md)和[更新成本](READS.md)。

这轮重构针对版本、用途和授权三件事。以工作台为例：确认少糖后，公屏点饮料可提示少糖；问发票不提示。临时改选全糖会挡住通常的偏好，过期后再用少糖。永久改口不同：删除新卡后保持空白，不再自行翻出旧偏好。

## 哪条记录有资格进入回答

1. 拒绝或尚未确认的内容不进入正式程序、日期或分页。确认状态、程序投影和版本登记同事务；内存页可重建。只把多来源声明当成一个整体，不能从其中一条擅自提取永久规则。
2. 按实体、模态、域、单一属性划分版本。确认顺序而非文本时间决定先后。永久更正退休旧版；临时覆盖不改退休位。隐藏状态沿登记的依赖边传递，替换次序本身不是内容依赖。删除只清理活动库的登记关系。不同连接通过 SQLite data_version 识别外部提交；不承诺多次查询组成同一个快照。
3. 先过滤状态，再按渠道检查许可，然后按任务判断用途。工作台和受信 SDK 对工作台卡片使用同一选择函数。独立 SDK 来源、手写程序槽与工作台卡片不是同一种存储接口；独立程序槽的撤回仍遵循该接口的重放规则。
4. 只读工具只取单独批准的固定建议，不返回原文或记忆 ID。不要把传统读写 MCP 指向个人工作台文件。只读是进程本身的访问方式，不是文件系统隔离；获准建议也可能被客户端复制。否定识别和任务推断均为有限词表，不判断真实日历冲突。
5. 管理操作与回答分开。原文不因“仅作上文”被自动保存；合并后须重新预览。跨会话 S3 纠偏须明示，特征仍可能透露偏好。旧库管理卡片须另行确认，升级前保留备份。

[独立状态机](../tests/test_version_oracle.py)按种子 811 运行 53 步并比较工作台、同库 SDK 和另一连接。它发现了临时遮挡被误当作永久退休的问题：清理内存页只应移除已退休来源。另测到期前 1 毫秒、到期点、编辑提交与清理之间中断、手动恢复与旧库迁移，见[版本测试](../tests/test_memory_versions.py)。

## 这轮实测改变了什么

| 问题 | 观测 | 不能推出 |
|---|---|---|
| 同域不同用途 | [48 对合成问题](PURPOSE.md)，旧版目标出现 48 次、无关误触 48 次；新方案目标出现 44 次、无关误触 0 次。只取目标且另题沉默：0 → 44 对 | 不能声称必要召回不降。四例漏答保留；仅在私密页面提供手动复核，不自动放宽 |
| 纠偏能否跨重启 | [10 个主题](BOUNDARIES.md)，明确同意后近似表达 10/10，远改写 0/10 | 不是语义泛化或真实用户留存 |
| Agent 实际获得什么 | [独立 stdio 客户端](AGENT_TRIAL.md)，3 次启动、16 次请求；返回建议 5 次，静默 11 次 | 固定回答器，不计作 LLM 正确率 |
| 检索证据是否更全 | [两次公开数据重跑](results/refactor/memory-children.log)：LongMemEval-S All@5，BM25 390/470、Register 399/470；LoCoMo 1158/1527、1189/1527。与 LatestCue [逐题持平](results/refactor/memory-paired.log) | 不是端到端回答分，也不是用途规则在公开基准上获胜 |
| 分级 | [隐私重跑](results/refactor/privacy-delta.log)：合成留出集规则全轮 730/1125、增强滑窗 830/1125。显性 PII 的 F1 为 0.913612，落后中文扩展 Presidio 的 0.984320 | 不是人工精标或生产认证 |
| 3B 重新推理 | [原始记录](results/refactor/model.jsonl)：规则 99/135，级联 71/135；相对原服务有 [14 条预测或路由变化](results/refactor/reproduction.json)，相对既有独立冷启动五种方法一致（不比耗时）。[168 条工作流](results/refactor/workflow.jsonl)与参考一致，二选一完整 12/12、关闭摘要 8/12 | 不保证模型逐次一致。人工独立盲审、仲裁和多日试用仍待进行 |

## 性能代价

以同一个[基准驱动](../scripts/bench_desk.py)，在同一台 Windows 主机依次运行独立导出的 [86b13cc](results/refactor/desk-baseline.json) 与[本轮代码](results/refactor/desk-release.json)。每组预热 2 次、计时 15 次，中位数（毫秒）。每次验证返回值。临时 WAL 库，不含浏览器、网络和模型。

| 来源数 | 私密列表 原 → 新 | 公屏查询 原 → 新 | SQL 数 列表 / 查询 |
|---:|---:|---:|---:|
| 10 | 0.444 → 0.502 | 0.207 → 0.281 | 5 / 4 |
| 100 | 3.350 → 3.777 | 1.333 → 1.463 | 5 / 4 |
| 1000 | 36.146 → 42.889 | 12.846 → 18.486 | 5 / 4 |

新方案在这次对照中更慢。另一次[未配对的本机运行](results/refactor/desk-v2.json)千条列表为 214.514 ms、公屏 62.465 ms，不剔除慢样本。SQL 次数有界不表示耗时恒定；列表仍构建全部卡片。前端分批显示不是后端分页。

## 复核

从完整源码运行；重测与复算分开。完整验收会在独立目录重新运行用途、纠偏、真实 MCP、浏览器、原有工作流策略和其余检查。不会启动模型或拉取外部数据。

~~~sh
python -B -X utf8 -m graduation.qa
python -B -S -m graduation.reproduce --verify --out graduation/results/refactor
python -B -S -m scripts.bench_desk --out build/new-desk.json
~~~

独立重跑采用以下命令，要求新的输出目录。参见[模型及运行时](REPRODUCE.md)、[隐私评测环境](../privacy_study/README.md)、[记忆重跑记录](results/refactor/memory-delta.log)。公开数据的未加工文本和模型权重不随项目重新发布。

~~~sh
python -B -X utf8 reproduce.py --memory
build/privacyeval-env/Scripts/python.exe -B -X utf8 -m privacy_study.run --run --output build/new-privacy
python -B -X utf8 -m graduation.reproduce --run --out build/new-3b
~~~
