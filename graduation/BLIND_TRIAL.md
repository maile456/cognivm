# 用同一批盲审样本复核五种分级方法

**已冻结 135 组三轮对话的 675 个预测，独立人工评审仍待完成。** [空白盲审表](../privacy_study/data/blind.csv)与[早期模型实验](results/model.jsonl)各有 135 组样本，按 ID 取交集只有 13 组。用行号拼接两批数据会把大部分预测归给错误的问题。此次按空白表上的文本和顺序重新推理，不读取评审文件或预设等级。

## 先核对预测

从仓库根目录执行以下命令。默认仅用 Python 标准库，不下载权重。

```bash
python -B -S -m graduation.blind_trial --verify
```

程序核对空白表哈希、三轮文本生成的 ID、预测顺序、五种方法的字段和计时、模型调用次数及预测文件哈希。[逐条预测](results/blind/model.jsonl)只含 ID、预测等级、毫秒耗时和调用标记。[运行清单](results/blind/manifest.json)保留输入与预测的 SHA-256、提示词和模型哈希、构建号、种子和环境信息。文本哈希统一使用 LF 换行。

| 方法 | 每种方法覆盖的对话 | 实际模型调用数 |
| --- | ---: | ---: |
| `zero_shot` 模型直接判断 | 135 | 135 |
| `cascade` 滑窗规则与按需复核 | 135 | 77 |
| `no_l0` 取消选择性调用，保留 S4 规则保护 | 135 | 109 |
| `last_turn` 仅末轮级联 | 135 | 42 |
| `rules` 滑窗规则 | 135 | 0 |

计数不含一次模型预热。每条样本内部按种子 812 打乱调用顺序，推理种子为 811。保留原有[五路分级算法](model_trial.py)。这些数字反映本次调用负担，准确率仍需等待独立评审。

## 评审完成后再计算分数

只向两位独立评审分发空白表、分级说明和[离线填写页](../privacy_study/review.html)。请先完成[独立填写、分歧裁决与合并](../privacy_study/README.zh-CN.md)，再查看模型输出。评审可能通过公开的 ID 找到相关资料，执行盲法仍需组织者管理。评语、两份个人答卷、裁决文件和合并结果均应保存在本机私有目录。

```bash
python -B -S -m graduation.blind_trial --verify --labels build/privacy_labels/consensus.jsonl
```

程序检查 `id`、`first`、`second`、`level` 四列，按 ID 对齐五路预测。缺项、重复、未知编号、非法等级或双方一致但合并等级不符都会中止评分。输出仅含样本量、两份输入的校验值和各方法汇总，包括宏 F1、答对数和 S4 漏判数。即使评审给出的某等级没有样本，宏 F1 仍对 S0 至 S4 五级等权，分母为零的等级取 0。评审间一致性见合并时生成的 `consensus.agreement.json`。

此流程能核对数据匹配，评审人身份、独立性与理由质量仍由组织者确认。样本来自合成对话，对真实用户场景的表现还需单独研究。

## 在本机生成另一批预测

Windows x64 上使用[复现手册](REPRODUCE.md)中同一组 Qwen2.5-3B-Instruct Q4_K_M 权重和 llama.cpp b13171。首次运行需要下载，已有缓存则先校验哈希。脚本使用独立本机服务，完成后关闭该服务。输出目录须为新目录，省略 `--out` 时自动在 `build/graduation/blind/` 下按时间创建。

```bash
python -B -S -m graduation.blind_trial --run --out build/graduation/blind-rerun-01
python -B -S -m graduation.blind_trial --verify --out build/graduation/blind-rerun-01
```

新进程可能改变预测。评审前请记录所选批次的预测哈希，保留其他复跑结果，避免按评审分数挑选批次。
