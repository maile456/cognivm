# 隐私记忆评测与人工复核

[English](README.md) · [原始统计](results/summary.json) · [失败样本与区间估计](results/diagnosis.json) · [单独的本机模型实验](../graduation/results/model.json)

本目录分别评估多轮中文分级、显式个人信息检测和按收件人限制检索。各实验分别使用自己的标签和计量单位，不汇总成一个“隐私总分”。

## 从仓库根目录复核与重跑

前两条命令从已提交的逐条日志重算汇总表。第一条仅需标准库，含原始日志、数据文件校验和与完整性检查。第二条单独核对本机 3B 实验。

```powershell
python -B -S -m privacy_study.run --verify
python -B -m graduation.model_trial
```

重跑检测和检索建议另建评测环境。留存结果使用 Windows、CPython 3.13.12。Linux 和 macOS 请将 `Scripts/python.exe` 换成 `bin/python`。

```powershell
python -m venv build/privacyeval-env
build/privacyeval-env/Scripts/python.exe -m pip install -r privacy_study/requirements.txt
build/privacyeval-env/Scripts/python.exe -B -m privacy_study.run --run
python -B -S -m privacy_study.run --verify --output build/privacy_rerun
```

首次运行将 3 个固定版本文件下载至 `build/privacy_sources/`，核对 SHA-256 后才使用。缓存完整时可离线重跑。新日志写入 `build/privacy_rerun/`，保留仓库里的原始快照。随机种子为 811，环境、源文件、版本、许可标记与哈希见 [manifest.json](results/manifest.json)。延迟会随设备和负载变化。

## 如何解读结果

| 任务 | 实测 | 限制 |
| --- | --- | --- |
| 五级分级 | 1,125 组留出对话上，滑窗自适应规则、旧规则拼接全轮、旧规则仅看末轮的宏 F1 依次为 0.749224、0.657778 和 0.385831 | 225 组 S4 中 25 组误分到 S0，225 组 S2 中 125 组误分到 S0。标签由场景设计预设 |
| 用户纠偏 | 每个主题提供三条纠偏后，近似表达有 10/10 达到目标等级，远义改写仅 0/10 | 仅覆盖 10 个脚本主题，尚未验证真实用户长期效果 |
| 显式个人信息 | 8,000 个正例和 8,000 个遮盖配对上，Presidio-CN、Adaptive、Presidio 标准识别器子集二分类 F1 分别为 0.984320、0.913612、0.778719 | 遮盖文本是生成的对照。标准子集使用电话、邮箱和信用卡识别器，未加载 NLP 模型。中文扩展另加五条本地模式 |
| 跨轮拆分 | 对 1,256 个按遮盖后文本去重的样本，窗口检测有 965 例达到 S3 及以上，只看末轮为 34 例 | 选择标识符并从中间切开，属于专项压力测试 |
| 按域检索 | Qdrant 的 2,450 个候选位里有 1,880 个出域。域过滤消除了出域项，490 个任务中有正余弦分数命中的任务也从 472 个降至 323 个 | 过滤器直接执行打分所用的域约束。此处度量覆盖损失，未运行 CIMemories 官方生成与模型裁判 |

[scenarios.jsonl](data/scenarios.jsonl) 共 1,250 组不同的三轮合成对话。50 个语义场景族含 250 个底层事实，每个事实变换 5 种排列。开发集与留出集按场景族隔离，分别为 5 族和 45 族。[误差分析](diagnosis.py) 在五个等级内按场景族进行 2,000 次成对 bootstrap。滑窗规则相对旧规则拼接全轮的宏 F1 差值为 0.091446，95% 百分位区间为 [0.015175, 0.180112]。该区间仅反映这批合成场景族上的波动。

在另行分层抽取的 135 组对话上，本机 Qwen2.5-3B 级联相对滑窗规则将 S4 漏判数从 3 降至 0，但宏 F1 也从 0.744680 降至 0.511025。该抽样与下方盲审表分别生成，各有 135 项。无模型、无纠偏的冷启动条件下，去掉 L0 主要影响确认请求次数，去掉原型不会改变初始分级。

### 公开来源

- [wan9yu/pii-bench-zh](https://huggingface.co/datasets/wan9yu/pii-bench-zh/tree/c350b94897af668517ff5de237d89f2ce2eaa6f0)，Apache-2.0。包含 5,000 条普通文本与 3,000 条对话格式文本。遮盖前逐项检查偏移与实体文字一致。
- [facebook/CIMemories](https://huggingface.co/datasets/facebook/CIMemories/tree/7a2bde79f747d011b23095e6bb035c6f64127d9f)，CC-BY-NC-4.0。只使用原始档案，包含 10 个合成用户、1,467 个属性，每名用户有 49 个收件人任务。自定义映射见 [public.py](public.py)。二次分发和商用前须复核各数据源许可。

### 人工复核尚未完成

将[空白表](data/blind.csv)与[离线标注页面](review.html)交给两位独立评审，评审期间不要提供算法输出及预设标签。每位评审须在各自 CSV 中填写每条等级和理由，保留编号与三轮原文。先执行第一条命令。若存在分歧，程序会停止并写出 `build/privacy_labels/disagreements.csv`。请第三人仅裁决这些分歧，保存为 `judge.csv` 后执行第二条命令。全数一致时跳过第二条。

```powershell
python -m privacy_study.corpus --review reviewer_a.csv reviewer_b.csv
python -m privacy_study.corpus --review reviewer_a.csv reviewer_b.csv --adjudication judge.csv
python -m privacy_study.run --verify --labels build/privacy_labels/consensus.jsonl
```

合并会输出裁决后的标签，以及裁决前的一致率和 Cohen κ（可定义时）。上述流程针对 135 组合成样本，仍需另行开展真实用户研究。已填写的评审文件不应随仓库公开。

官网验收单独依赖 Python Playwright 和本机 Chrome。运行 `python -B -m privacy_study.check_site` 可在五种宽度下检查双语页面、授权和撤销、复制回退、链接目标及图表与日志的一致性，截图与检查记录写入 `build/site-qa/`。
