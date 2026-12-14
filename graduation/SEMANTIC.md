# 可选的本机语义纠偏：换个说法，还要先问吗？

**默认关闭。** [长期 S3 纠偏](BOUNDARIES.md)通常靠字面相似度匹配。语义选项让同一用户、同一任务的改写也有机会触发确认。它只提高分级下限，既不把纠偏原句存成记忆卡，也不授权保存或展示。S4 仍禁止保存。

## 启用、试用与撤销

在仓库根目录运行。已有依赖和模型时只需最后一行：

```powershell
python -m pip install -e ".[semantic]"
python -B -X utf8 -m cognivm.semantic --fetch build/next/semantic/model
cognivm-desk --db build/next/semantic/demo.sqlite3 --semantic-model build/next/semantic/model --open
```

[编码器](../cognivm/semantic.py)只在显式 `--fetch` 时联网取模型。分词器与固定版本的 BGE-small-zh-v1.5 INT8 ONNX 文件合计 24,449,967 字节，加载前核对大小和 SHA-256；缺失或损坏时启动报错。推理使用本机 CPU，无需聊天模型。

1. 在私密模式选择日程，检测“我用的水彩颜料品牌”，纠正为 S3。同时勾选“记住同任务的相似表达为 S3”和“也识别我换说法的表达”。仅加载模型不会为已有字面规则补建向量。[接口](../cognivm/desk.py)要求 `correct` 中的 `remember` 和 `semantic` 都为布尔值 `true`。
2. 用同一命令重启，检测“画水彩我用哪个牌子的颜料”。归档样本中这句升为 S3；“常用的那套水彩是哪个厂出的”则漏判。若用 `--demo` 代替 `--db 文件名`，退出即丢弃规则。
3. 在私密列表按编号撤销整条纠偏，同时删除对应向量并清空当前会话。省略 `--semantic-model` 仅停用语义推理，原规则仍可按字面匹配。每用户每任务最多 64 条。加盐指纹和向量均非加密或匿名化，向量可能透露原意。

## 为什么不只看相似度

[匹配器](../cognivm/boundaries.py)优先处理精确匹配。对编码器版本一致的语义规则，模糊匹配先排除明显的泛问、假设和换主体情形，再以语义余弦 ≥ 0.61 **或** 字面分 ≥ 0.55 选候选。只检查余弦最高的一条：若有共同短语且存在可比较的剩余方向，去掉共同方向后的余弦还须 ≥ 0.45，避免把“同一话题”当成“同一属性”。返回前复核规则是否仍有效。

编码上限为 512 个词元，不静默截断。写入时编码失败不新建较弱的字面规则；检测时编码出错则[回查字面规则并要求确认](../cognivm/adaptive.py)。

## 三轮证据与代价

[配对试验](semantic_trial.py)在独立数据库中教学，关闭后重开，与停用纠偏时的同句分级比较。表中数字是**新增 S3 次数**，每列分母均为 16；前两列期望升档，后三列是误升档。不是保存次数或总体准确率。

- [首轮](results/semantic/pilot/summary.json)在 [heldout](data/semantic_transfer.tsv) 上误升泛问 2 条、他人 14 条、同主题不同属性 6 条。
- [第二轮](results/semantic/second/summary.json)在旧集上将前两类降到 0，但在新 [confirm](data/semantic_confirm.tsv) 上把不同属性 **16/16** 全部误升。两组都已用于迭代，不能再当最终盲测。
- [第三轮](results/semantic/summary.json)加入剩余方向检查。以下仅列本轮新增、此前未见的 [challenge](data/semantic_challenge.tsv) 话题，每题只教一句。中间两行是离线消融，不是可选运行模式。

| 方法 | 改写 | 隐含表达 | 泛问 | 他人 | 同主题不同属性 |
|---|---:|---:|---:|---:|---:|
| 仅字面 | 0 | 0 | 12 | 14 | 10 |
| 字面或余弦，无过滤 | 16 | 14 | 16 | 16 | 16 |
| 再加主体与范围过滤 | 16 | 14 | 0 | 2 | 16 |
| 完整语义规则 | 13 | 13 | 0 | 2 | 1 |

最后一步将不同属性误升从 16 降至 1，代价是少命中 4 条正例。完整规则仍误升田老师的订阅费、阿姨缝窗帘的用料和本人博文的阅读量。无关话题为 0/240，跨用户、跨任务、撤销后分别为 0/16。这里是人工构造的短句，不代表真实人群、长对话或多条规则并存时的表现。该轮归档的单次检测中位数从 0.068 ms 增至 2.869 ms，不含模型初始化。

## 复核

```powershell
python -B -X utf8 -m graduation.semantic_trial --verify
python -B -X utf8 -m pytest -q tests/test_semantic_boundaries.py tests/test_semantic_wiring.py
python -B -X utf8 -m graduation.semantic_trial --run --model build/next/semantic/model --out build/next/semantic/rerun --check
```

首行无需模型，按[逐行记录](results/semantic/trials.jsonl)和[运行信息](results/semantic/runtime.json)重算三轮归档（1,216、1,952、2,688 行，含重复测量，不相加）。第二行需 pytest，覆盖同意、重启、撤销竞态、异常回退及归档改动。最后一行是真实推理复跑命令；已有输出时须换新的 `--out` 目录。`--check` 比较逐行决策及四位小数的相似度，不要求耗时或原始余弦逐位相同。
