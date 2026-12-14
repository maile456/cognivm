# CogniVM · 由你决定，助手何时能用记忆

[English](README.md) · [双语官网](https://maile456.github.io/cognivm/) · [离线演示](docs/index.html) · [50 秒配音短片](promo/privacy_demo.mp4) · [答辩 PPT](presentation/privacy_defense.pptx)

投屏点饮料时，助手应该记得你喜欢少糖；问餐厅能否开发票时，它就不该提这件事。CogniVM 在本机保存记忆，**按当前问题决定是否使用，把原文、公屏建议和 Agent 建议分开授权**。改了主意，可以撤回建议，保留原文。

## 先用临时库体验

使用 Python 3.10 或更高版本，默认无需 API 密钥、模型或第三方 Python 包。已有 `product-polish` 工作副本时，在仓库根目录执行最后一行即可。

```bash
git clone --branch product-polish --single-branch https://github.com/maile456/cognivm.git
cd cognivm
python -m cognivm --demo --open
```

程序自动选择空闲端口并打开浏览器。如未弹出页面，打开终端显示的本机地址。**在终端按 Ctrl+C 停止服务，临时库随之清空。** 只关闭网页不会停止服务。

![本机工作台实拍，虚构的病史原文和已授权的少糖建议分开显示](docs/assets/desk-workspace.png)

### 试试同一条记忆在三个场景中的变化

1. 在“私密单人”中点击**填入饮料示例**，再点**检测并预览**。此时可以看到分级，数据库里还没有新增记忆。
2. 点击**确认保存**。核对建议“优先提供少糖或无糖选项”，再点**授权公屏摘要**。
3. 切到**公共屏幕**，填入查询示例，点击**查询记忆**。应看到少糖建议。保持饮食任务不变，改问“餐馆支持发票吗？”，建议应消失。切到**主动提醒**再问饮料，也不应出现。
4. 回到私密模式，点击**撤销摘要**可保留原文。点击**级联删除**则会从活动记忆中移除原文及其已登记的派生项。

**搜索和快捷键。** 在私密模式的「我的记忆」中，可以按原文或摘要搜索，按任务和权限组合筛选。筛选只处理本页已加载的数据，不发送查询请求，切换场景后清空。在对话框按 **Ctrl+Enter**（macOS 用 ⌘+Enter），私密模式下只检测预览，不自动保存；另外两种模式下直接查询。

**核对可见范围。** 公屏摘要采用预设建议。匹配多条建议，或规则识别到否定、撤回措辞时，不主动推荐新摘要。规则可能误读语意，请逐字核对。只想分享建议时，请保持原文私密；撤销摘要不会取消另行授予的公屏原文许可。私密模式可点击**查看当前任务已授权的公屏建议**逐条复核。先切到公屏模式，再共享窗口。多个标签页共享会话，但其他窗口已显示的内容不会自动消失。

### 日常使用与旧库兼容

运行 `python -m cognivm --open` 启动[持久化工作台](http://127.0.0.1:8766/)，默认数据库为 `~/.cognivm/desk/personal.sqlite3`。端口 8766 被占用时可加 `--port 0`。

- **安装到虚拟环境**：在源码根目录运行 `python -m pip install .`。之后在该环境的任意目录使用 `cognivm-desk --open`，需要空白临时库时加 `--demo`。
- **已有旧库**：如果当前目录存在 `build/personal.sqlite3`，新入口会提示明确选择数据库。要继续使用原库，请运行 `python -m cognivm --db build/personal.sqlite3 --open`。源码中的旧入口 `python -m graduation.desk` 仍默认使用这个路径。
- **第一次升级**：旧库没有版本表时，历史工作台卡片仍可在私密模式管理，但不会自动参与回答。对仍然有效的内容逐条选择**重新核对为新版本**，确认保存后再分别授权。旧权限不随新版本转移。

### 改口、临时选择和纠偏

| 你想做什么 | 怎么操作 | 下次会怎样 |
| --- | --- | --- |
| 长期换口味 | 已保存“早上喝美式咖啡”后，新建“现在改喝拿铁咖啡” | 问“咖啡”只用新偏好；删除新版本不会让旧版本复活。 |
| 只是今天例外 | 新建“这次喝拿铁咖啡”，勾选**临时选择**，不要编辑旧卡 | 最多 24 小时；到期后，仍有效的长期偏好重新适用。 |
| 替别人下单 | 勾选**替他人记录** | 保留在私密管理列表，不用于本人的回答。 |
| 以后也按高敏处理 | 预览后选 S3，勾选记住同任务的相似表达，点击**纠正分级** | 文件库重开后仍生效。只提高分级下限，不把该句保存为记忆。私密模式可单独**撤销纠偏**。 |

自动处理改口仅适用于能明确识别的单一属性；含多个属性或含义不清时，请手动编辑。分级纠偏默认只在会话内生效。长期规则保存加盐特征而非原句，仍可能透露偏好。删除一张卡片不会顺带删除独立的纠偏规则。

### 猜错了，怎么纠正？

- **公屏只选这一次**：如果“还是老样子”没有带出需要的建议，重新输入问题，选“只看甜度建议”再查询。也可选“不用记忆”。下次恢复自动。菜单不会列出你有哪些记忆；指定建议不放宽授权，不回退到原文。
- **换种说法也先问我**：[可选的本机语义纠偏](graduation/SEMANTIC.md)需要单独安装、下载并勾选授权。它尝试识别本人同一属性的改写，不代替授权。额外保存的向量可能透露含义，误判可撤销。默认关闭。
- **自己做对照试用**：参见[真人评测包](graduation/FIELDKIT.md)。含两份独立盲审、分歧仲裁和八日交叉试用。当前无真人结果。

### 让本机 Agent 只读已授权建议

用同一个**绝对文件路径**替换下面的 `PATH`。先启动工作台；第二行是 MCP 客户端应启动的标准输入输出服务，不是浏览器网址。`--demo` 的临时库无法跨进程共享。

```bash
python -m cognivm --db "PATH" --open
python -m cognivm.mcp_server --desk-reader --db "PATH"
```

在私密卡片上点击**授权只读 Agent**，核对并确认建议。只允许公屏原文或公屏摘要都不等于授权 Agent。
此模式只提供 `memory_recall`，示例参数为 `{"query":"饮料怎么选","domain_override":"food"}`。只返回适用的固定建议或空列表，不返回卡片原文。授权面向连接此库的只读 Agent，不区分具体客户端。点击**撤销 Agent**只影响后续读取，无法撤回客户端已保存的内容。详见[跨进程演示](graduation/AGENT_TRIAL.md)。

## 实测结果

| 专项检查 | 观察结果 | 适用边界 |
| --- | --- | --- |
| [确认与版本](tests/test_projection_contract.py) · [改口回归](tests/test_memory_versions.py) | 未确认内容不生成可用的指令或日期；旧库、临时覆盖、长期改口分别测试重启行为。 | 不是通用自然语言冲突消解。 |
| [跨会话纠偏](graduation/SEMANTIC.md) | 16 个另留主题：换说法新增 S3 确认从 0/32 到 26/32；困难负例误升从 36/48 降至 3/48。 | 合成短句。原 10 个开发主题的远改写仍只命中 4 个。 |
| [任务用途](graduation/INTENT.md) | 开发 44 → 48/48。独立挑战 48 对中，同时选对建议并对另一问沉默：17 → 25 对；无关问误触 5 → 6 次。 | 自动判断不保证沉默，手动指定不计分。 |
| [千条来源重复读](graduation/READS.md) | 同机各 45 次合并中位数：私密卡片 43.983 → 0.189 ms，公屏查询 22.476 → 4.908 ms。 | 热读，不含 HTTP 和模型。变更后重建开销另列。 |
| [Agent 授权](graduation/AGENT_TRIAL.md) | 3 个标准输入输出会话的 16 次调用均符合预期：5 次返回建议、11 次沉默。 | 使用固定回答器，不测 LLM 表现或客户端缓存。 |

早期[工作流逐条记录](graduation/results/workflow.jsonl)覆盖饮食、出行和日程等六类模拟需求。以下是不同实验，分母与上表分开计算。

| 检查项 | 对照条件 | 启用对应机制 |
| --- | ---: | ---: |
| 受限查询中出现私密原文标记 | 关闭门控 24/24 | 开启门控 **0/24** |
| 公屏可见已授权建议 | 停用摘要 0/6 | 启用摘要 **6/6** |
| 六道二选一题调换选项顺序后合计答对 | 隐藏建议 8/12 | 提供建议 **12/12** |
| 链式与星形依赖中完整清除已登记派生项 | 只删来源行 0/12 | 级联删除 **12/12** |

上述检查只覆盖指定标记和已登记的来源关系。旁观者仍可能从建议推断隐私。删除不覆盖备份、截图、模型参数和未登记副本。事件密钥与事件存放在同一个 SQLite 库，需通过本机文件权限保护数据库。

### 为什么默认使用规则？

在 [1,125 组合成留出对话](privacy_study/results/summary.json)上，滑窗规则五级宏 F1 为 **0.7492**，旧规则拼接全轮为 **0.6578**，移除滑窗后为 **0.4526**。滑窗规则仍把 225 组极高敏样本中的 25 组误判为公开。全量语料来自 250 个底层事实，每个事实有五种排列。[人工盲审样本](privacy_study/data/blind.csv)尚待独立评审。

![四种规则的宏平均 F1 与滑窗规则混淆矩阵，行是预设等级，列是预测等级](assets/privacy_results.png)

[本机 3B 模型对照](graduation/results/model.json)让各方法判断同样的 135 组对话，其中 27 组为极高敏。按需调用 Qwen2.5-3B-Instruct Q4_K_M 后，这批样本中极高敏漏判减少，但总体分级质量下降，延迟也显著增加。因此工作台默认启用规则，模型复核可选。

| 方法 | 正确分级 | 宏 F1 | 极高敏漏判 | 分级耗时 P95 |
| --- | ---: | ---: | ---: | ---: |
| 滑窗规则 | 99/135 | 0.7447 | 3 | 0.558 毫秒 |
| 规则与本机模型级联 | 72/135 | 0.5110 | 0 | 90.429 毫秒 |
| 模型零样本判断 | 36/135 | 0.1791 | 2 | 100.446 毫秒 |

**重启模型进程会有差异。** [单独运行的新进程](graduation/results/cold/model.json)与[另一服务同时在线时的新进程](graduation/results/cold/parallel/model.json)逐条预测和调用路径一致。两者相对原服务，级联方法有 14/135 条预测或调用路径发生变化，正确数为 71/135。纯规则结果保持一致。三批都做过预热，表中为原服务的分级耗时，不含首次启动时间。两个新进程独占运行与并行运行时的级联中位耗时分别为 33.209 和 716.615 毫秒。复跑前建议关闭其他模型服务。

还有两个容易忽略的限制。早期未使用语义模型的[纠偏实验](privacy_study/results/feedback.jsonl)每个主题纠正三次后，近似措辞达到 10/10，换一种说法仍为 0/10。在 8,000 条中文个人信息样本及其遮盖对照上，中文扩展版 Presidio 的二分类 F1 为 0.9843，高于本项目的 0.9136。数据许可、对照方法和单独的按域检索实验见[评测包说明](privacy_study/README.zh-CN.md)。

## 复核与重跑

本轮[实测与复现入口](graduation/TEST_REPORT.md)区分真实推理、历史归档和待真人试验。完整验收运行 `python -B -X utf8 -m graduation.qa`。

在源码根目录用 Python 标准库离线复核实验记录：

```bash
python -B -S -m graduation.qa --verify
```

这条命令从留存记录重算统计结果，不重新加载模型。逐项日志和 `summary.json` 位于终端显示的 `build/graduation/qa/` 子目录。模型对照会报告上文提到的 `DRIFT`。若希望把这项差异视为失败，运行 `python -B -S -m graduation.reproduce --verify --strict`，退出码为 3。

检查答辩文稿并完整解码视频，请安装 FFmpeg 和 ffprobe 后运行 `python -B -S -m graduation.check_media`。要在 Windows x64 上重新加载模型推理，运行 `python -m graduation.reproduce --run`。[复现手册](graduation/REPRODUCE.md)说明模型下载、校验、复用本地服务和输出目录。[评测包](privacy_study/README.zh-CN.md)列出了公开数据的重跑步骤。

## 论文与答辩材料

| 资料 | 入口 |
| --- | --- |
| 毕业论文 | [在线阅读版](graduation/THESIS.md) · [Word 可编辑初稿](graduation/thesis_draft.docx) |
| 软件工程 | [工程设计](graduation/ENGINEERING.md) · [测试报告](graduation/TEST_REPORT.md) · [任务验收表](graduation/ACCEPTANCE.md) |
| 产品演示 | [1080p 配音短片](promo/privacy_demo.mp4) · [外挂字幕](promo/privacy_demo.srt) · [录制与生成脚本](promo/build_privacy_video.py) |
| 答辩 | [演示文稿](presentation/privacy_defense.pptx) · [逐页讲稿](presentation/PRIVACY_NOTES.md) · [答辩问答与现场预案](graduation/DEFENSE_QA.md) |

## 编程习惯记忆与早期实验

运行 `python -m examples.procedural_demo`，可以复现从 Black 改用 `ruff format`、临时指令到期、撤销改口的过程。[程序记忆寄存器](cognivm/correction_memory.py)通过明确的作用域与会话 ID 管理开发习惯，持久化事件写入 SQLite。工作台的隐私分级纠偏另行管理。

[结构化模拟](practical/study/TRIALS.md)中，寄存器在 48 个检查点里有 39 个严格匹配，LastWrite 为 35 个。[LongMemEval-S 先导实验](research/records/public-eval-held.json)中，寄存器与 StemBM25 在前五个检索结果中找齐了 379 题中相同的 319 题所需的全部会话证据。该指标只衡量证据检索。可查看[公开集结果](practical/study/PUBLIC.md)、[失败分层分析](practical/study/FAILURE_ANALYSIS.md)和[早期交互页面](docs/procedures.html)。运行 `python -S reproduce.py --memory-verify` 可离线核验早期研究。

<details>
<summary>历史研究中的 LongMemEval-S 标签核查</summary>

[会话检索研究](memeval/ARTIFACT.md)核对了金标会话 ID 与更窄的发言标记口径。完整历史按定义包含全部会话。

<!-- table:Labels -->
| Scope | n | Same labels | Nonempty different | Empty tags | Full hits |
| --- | --- | --- | --- | --- | --- |
| held | 379 | 311 | 27 | 41 | 379 |
| all | 470 | 387 | 32 | 51 | 470 |
<!-- endtable -->

</details>

完整验收（含真实工作台、MCP 子进程、浏览器、Go 和媒体检查）：[python -B -m graduation.qa](graduation/TEST_REPORT.md) · [Version & cost checks](graduation/DECISIONS.md).
