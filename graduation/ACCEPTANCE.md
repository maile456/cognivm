# 毕业设计任务书逐项验收表

**课题**　基于端侧自适应语义分级与语境门控的个人智能体可控记忆管理方法研究与应用

截至 2026 年 12 月 14 日，单机原型可演示，四类对照与六项消融有逐条记录，论文已有初稿。**人工精标核心集、论文定稿、查重和现场答辩仍待完成。** 任务书列出的完成时间为 2027 年 5 月。以下按正式任务书第二部分的八项要求自查，最终认定以学校评审为准。

## 八项要求与证据

| 任务 | 项目现状与复核入口 | 验收边界或待办 |
| --- | --- | --- |
| 1. 需求分析与分级标准 | **已形成项目规范。** [需求与验收点](ENGINEERING.md)列出写入、授权、召回与撤销流程。[隐私标准](../PRIVACY_STANDARD.md)将任务书 L1–L4 映射为 S1–S4，另设 S0，定义长期、限时、明示授权及拒绝保存的条件。 | 敏感度编号与检测阶段 L0、L1 分开。分级有误差，工作台保存前仍需确认。 |
| 2. 多源多轮基准与人工精标 | **样本规模达标，精标待完成。** [中文合成集](../privacy_study/data/scenarios.jsonl)含 1,250 组三轮对话，来自 50 个场景族、250 个底层事实。按族划分 125 组开发、1,125 组留出。[数据清单](../privacy_study/results/manifest.json)记录 pii-bench-zh、CIMemories 子集版本和校验值。 | 合成集每个事实有五种排列。当前标签由场景设计预设。135 组盲审表尚待独立标注。公开子集、中文合成集和真实用户研究须分开报告。 |
| 3. 记忆底座与端侧自适应检测 | **限定任务内已实现。** [记忆引擎](../cognivm/engine.py)按确认状态和版本控制使用。[检测器](../cognivm/adaptive.py)结合轻量规则、同域上文、可选本机 3B 复核与会话纠偏。[工作台](../cognivm/desk.py)支持单独保留同域 S3 规则。 | 默认用规则。抽取覆盖[六类固定建议](../cognivm/abstraction.py)，尚未验证任意对话的多事实抽取。纠偏默认只在会话内有效，长期规则另行同意、另行撤销。 |
| 4. 语境门控、抽象与血缘遗忘 | **已实现并做重启检查。** 工作台按本人、版本、任务用途、场景和期限筛选，再按相关性和时间衰减排序。公屏和只读 Agent 分别授权、撤销。[事件账本](../cognivm/ledger.py)记录来源，[删除流程](../cognivm/unlearning.py)清理已登记派生项并探测残留。 | 删除保证限于活动记忆及已登记依赖。墓碑、来源边、旧备份、旧 Go WAL、截图、模型参数和未登记副本不在清除范围。建议仍可能暴露偏好。 |
| 5. 四类基线对照 | **已分任务实测。** [公开数据结果](../privacy_study/results/summary.json)含 Presidio、中文扩展与 Qdrant 原生向量检索。[本机模型](results/model.json)含零样本对照。[工作流](results/workflow.json)含单表删除、原文误唤醒和问答效用。 | Qdrant 对照只测检索层。许可域由项目定义，未跑 CIMemories 官方生成评分或完整记忆代理对照。问答效用限于六道题交换选项顺序。 |
| 6. 六项消融与自适应分析 | **均有对照记录。** 下表分别列出检测、纠偏、展示与删除的变化。 | 各项使用对应任务的分母。模型进程重启后存在预测差异。未做长期真实用户跟踪。 |
| 7. 软件工程与测试 | **单机原型已实现。** [设计说明](ENGINEERING.md)覆盖架构、数据库、接口和恢复。[前端](../cognivm/desk.html)支持多轮输入、风险预览、增删改查、范围选择、摘要授权和来源追溯。见[专项测试](../tests/test_graduation.py)与[测试报告](TEST_REPORT.md)。 | 一个服务进程面向一个所有者，标签页共享会话。需主动选择公屏模式。其他窗口已显示的内容不会自动消失。 |
| 8. 论文与答辩 | **材料已备，校方流程未完成。** [Word 初稿](thesis_draft.docx)、[可编辑正文](THESIS.md)、[答辩幻灯片](../presentation/privacy_defense.pptx)、[逐页讲稿](../presentation/PRIVACY_NOTES.md)、[演示短片](../promo/privacy_demo.mp4)与[答辩问答](DEFENSE_QA.md)。 | 补入人工精标结果，按学校模板和导师意见修订。本人完成查重、送审、签字及现场答辩。公开版不含学号和签名。 |

## 新版四项专项复核

下表区分功能回归、合成任务与跨进程接口试验。它们不代替下文六项历史消融，也不等于人工验收。

| 专项 | 检查内容与结果 | 边界 |
| --- | --- | --- |
| 1. 先确认再使用 | [投影回归](../tests/test_projection_contract.py)检查待确认、拒绝、失败回滚、重启，以及本人、他人、现实、虚构和不同任务的隔离。 | 验证的是派生日期与程序记忆的可见条件，不是语言理解准确率。 |
| 2. 版本与个人分级 | [版本回归](../tests/test_memory_versions.py)区分永久改口、最多 24 小时临时覆盖及替他人记录。旧库卡片须在私密模式重新核对。对 [10 个合成主题](BOUNDARIES.md)清空并重开后，近似句新增 S3：会话组 0/10、明确长期组 10/10；撤销后 0/10。 | 只自动处理可识别的单属性改口；两组均未泛化至未教过的远义改写。长期分级规则与卡片分开撤销。 |
| 3. 同一任务域内的用途判断 | [48 对合成问题](PURPOSE.md)同时考察“该用时只给目标建议”和“不该用时沉默”。旧版 0/48、二元字符重合 5/48、用途判断 44/48。各方法重开前后输出集合一致，撤销后均为 96/96 问沉默。 | 仍漏答 4 个正例。重开和撤销是重复检查，不计为新问题；不是公开基准或人群盲测。 |
| 4. 单独授权只读 Agent | [标准输入输出试验](AGENT_TRIAL.md)在 3 个会话中检查 16 次调用，5 次给出预期建议、11 次沉默，均与预期相符。只给公屏原文或公屏建议不等于开放 Agent。 | 使用固定回答器，不测 LLM 问答质量；只核对预设标记，不追溯第三方日志和客户端副本。 |

## 六项历史消融分别证明了什么

下表按“移除模块 → 启用模块”排列。模型数值取参考进程，延迟只计分级调用，未计启动、界面操作和完整回复生成。

| 模块 | 同条件对照 | 观察结果 |
| --- | --- | --- |
| [L0 选择性门控](results/model.jsonl) | 同批 135 组，`no_l0 → cascade` | 模型调用 108 → 74 次，分级中位耗时 43.981 → 32.589 毫秒，宏 F1 0.199057 → 0.511025。S4 硬拦截始终保留。 |
| [跨轮滑窗](../privacy_study/results/zh.jsonl) | 留出 1,125 组，增强规则仅末轮 → 滑窗 | 宏 F1 0.452628 → 0.749224，中位耗时 0.0977 → 0.3355 毫秒。仍有 25/225 组 S4 被判为 S0，见[混淆矩阵](../privacy_study/results/diagnosis.json)。 |
| [纠偏原型](../privacy_study/results/feedback.jsonl) | 10 个主题，分别提供 0、1、2、3 次反馈 | 近似表达启用原型后依次命中 0、10、10、10 组，停用时均为 0 组。远义改写两组始终为 0/10。 |
| [语境门控](results/workflow.jsonl) | 24 次受限查询，直取来源 → 场景过滤 | 返回原文标记 24/24 → 0/24。该检查只识别预设标记。 |
| [授权抽象](results/workflow.jsonl) | 六类已授权需求，隐藏建议 → 展示建议 | 看到建议 0/6 → 6/6。本机模型二选一答对 8/12 → 12/12。 |
| [血缘清除](results/workflow.jsonl) | 链形与星形各六组，单表删除 → 级联撤销 | 重启后目标及登记后代均不可见 0/12 → 12/12，两组独立对照均保留 12/12。 |

**选型依据。** 在同批 135 组上，纯规则宏 F1 为 0.744680，高于级联的 0.511025，但 S4 漏判为 3 组，级联为 0 组。在 8,000 条公开个人信息正例及其遮盖配对上，中文扩展 Presidio 的二分类 F1 为 0.984320，本方法为 0.913612。两项实验的标签和分母不同，分别用于判断分级和显式信息检出能力。

## 人工精标如何收尾

1. 以本项目的双人盲审方案为例，向两位评审分别发放[分级标准](../PRIVACY_STANDARD.md)、[空白表](../privacy_study/data/blind.csv)和[离线标注页](../privacy_study/review.html)。先下载到本机再打开页面。评审独立填写全部 135 组的等级和理由，保留原编号与三轮原文，不看预设标签和算法预测。
2. 将两份导出表分别保存为 `build/privacy_labels/a.csv`、`build/privacy_labels/b.csv`。在仓库根目录运行第一条命令。若发现分歧，程序会停下并生成同目录的 `disagreements.csv`。请第三人仅对分歧项独立裁决，导出为 `judge.csv` 后再运行第二条。两人全数一致时跳过第二条。
3. 检查 `consensus.agreement.json` 的裁决前一致率、分歧数和 Cohen κ（可定义时）。第三条命令按 `consensus.jsonl` 重算已有中文检测预测的成绩。分开报告预设标签与人工标签结果，保留理由和差异分析，个人评审文件留在本机。

```powershell
python -m privacy_study.corpus --review build/privacy_labels/a.csv build/privacy_labels/b.csv
python -m privacy_study.corpus --review build/privacy_labels/a.csv build/privacy_labels/b.csv --adjudication build/privacy_labels/judge.csv
python -m privacy_study.run --verify --labels build/privacy_labels/consensus.jsonl
```

**注意样本编号。** 盲审表与[模型参考批次](results/model.jsonl)各有 135 组，按 `id` 只重合 13 组。已按盲审表重新推理并[冻结五种方法的 675 条预测](BLIND_TRIAL.md)。请只向评审分发空白表和离线工具。共识文件生成后，在仓库根目录按编号复算。

```powershell
python -B -S -m graduation.blind_trial --verify --labels build/privacy_labels/consensus.jsonl
```

## 现场演示与离线复核

在仓库根目录用 Python 3.10 或更高版本启动临时工作台。打开终端打印的地址，按[演示步骤](../README.zh-CN.md)确认保存饮料示例、授权建议、切换公屏和提醒，再回到私密模式撤销或删除。退出后临时库随进程关闭。

```powershell
python -m cognivm --demo
```

若演示只读 Agent，须先用 `python -m cognivm --db "PATH" --open` 创建或升级文件库，核对卡片并单独点击“授权只读 Agent”。MCP 客户端启动 `python -m cognivm.mcp_server --desk-reader --db "PATH"`，两处 `PATH` 换成同一绝对路径。旧库没有版本信息的工作台卡片先点“重新核对为新版本”，不得沿用旧授权。不要拿临时库或真实病史做跨进程演示。

专项复核：第一条用临时库重跑持久纠偏并对照档案；后两条核对保存的用途与 Agent 记录。重新执行跨进程试验见[脚本说明](AGENT_TRIAL.md)。

```powershell
python -B -S -m graduation.boundary_trial --check
python -B -S -m graduation.purpose_trial --verify
python -B -S -m graduation.agent_trial --verify
```

以下前两条命令离线核对已存实验，第三条重跑工作流中的存储和策略检查，二选一题复用已记录回答。若需重新推理或重测公开子集，请分别按[模型复现手册](REPRODUCE.md)与[评测包说明](../privacy_study/README.zh-CN.md)操作。

```powershell
python -B -S -m privacy_study.run --verify
python -B -S -m graduation.reproduce --verify
python -B -m graduation.workflow --run
```

模型复核会提示 `DRIFT`。与参考进程相比，[独占新进程](results/cold/model.json)的级联预测或路由有 14/135 组变化，正确数从 72 降至 71。启用 `--strict` 时返回 3。常规核验成功表示日志与统计相符，跨进程逐条一致性仍未通过。
