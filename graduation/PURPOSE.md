# 何时该用一条已授权建议？

> 历史版本记录。后续实现与独立结果见[三版用途与独立挑战复测](INTENT.md)。

用户允许在公屏显示“优先提供少糖或无糖选项。”，不代表询问饮品订单数量时也该出现它。
[实现](../cognivm/purpose.py)在[工作台选取流程](../cognivm/selection.py)中增加一项必要条件：
任务域、授权、存续期和版本检查通过后，当前问题还得指向这一类决定。它只会缩小可见范围，不能批准公开。

## 边界

- 识别六类中文决定：饮品甜度、菜品调味、点心与忌口、行走路线、住宿环境、日程安排。
  一般需要“主题 + 决策动作”，也支持“饮料”“晚饭”等短查询。识别到报销、翻译、代他人选择等情形则不使用。
  多个决定并存时通常沉默；问“到宾馆怎么走”时按路线处理，不把目的地理解成挑房间。
- 固定建议只看已获准的代码、当前问题和任务域，不为判定适用性读取私密原文。
  已有权直接展示的原文也要匹配用途。点查咖啡时排除红茶偏好，宽泛地问喝什么时两者均可参与排序。
  兼容原来的饮食域“推荐”快捷查询，限明确偏好原文；通用域仍要求二元字符重合。
- 规则是保守的语言线索，不理解所有省略、反讽和指代，也不判断时段是否真实冲突。
  “日程”试验只测是否应调出建议；系统不是精确的日历或过敏原判断器。

## 同一组授权，不同用途

[任务表](data/purpose_pairs.tsv)在编写规则前固定，每类 8 对，每对含一个应使用的问题和一个同域但不应使用的问题。
这是同一开发方编写的**合成挑战集**，不是第三方盲测、真实用户统计或模型问答准确率。
6 条来源同时写入临时 SQLite 库，并经 `inspect → consent → grant` 逐条批准。公屏每次最多显示三条。
正例需要**只出现目标建议**，反例需要**完全沉默**，两者都满足才算整对正确。每一列分母都是 48。

| 方法 | 正例含目标 ↑ | 正例仅目标 ↑ | 反例非空 ↓ | 整对正确 ↑ | p50 / p95（μs）|
|---|---:|---:|---:|---:|---:|
| 原版 86b13cc | 48 | 8 | 48 | 0 | 215.00 / 397.7 |
| 新版移除用途条件，仅要求同域 | 48 | 8 | 48 | 0 | 249.05 / 373.7 |
| 新版要求问题与固定建议有二元字符重合 | 11 | 10 | 6 | 5 | 260.30 / 406.3 |
| 新版按用途选取 | 44 | 44 | 0 | 44 | 234.75 / 407.9 |

漏掉 4 个正例是减少误触的代价。二元字符匹配也会误认意图。例如第 16 对的反例「把“清淡”翻译成英文。」
包含建议原词，却只需要翻译。第 16 对的正例要求选择清淡还是重口味做法。
从[逐次记录](results/purpose/trial.jsonl)按 `pair=16` 与 `phase=fresh` 即可查看三路输出。

| 决策 | 重合整对正确 / 8 | 用途整对正确 / 8 | 用途漏答（题号从 1 开始） |
|---|---:|---:|---|
| 甜度 | 1 | 7 | #4 柠檬水加蜂蜜，缺少主题词 |
| 调味 | 0 | 7 | #14 写外卖口味备注，未理解为选择 |
| 忌口 | 1 | 8 | — |
| 路线 | 0 | 7 | #31 缆车还是爬山，缺少路线词 |
| 住宿 | 0 | 8 | — |
| 排期 | 3 | 7 | #45 再排一次聚餐，未识别日程意图 |

保留上述失误，未按错题追加特例。首次 96 问用于计分；关闭重开后同一批 96 问输出集合在各方法下均一致，
撤销全部建议后各方法均有 96/96 问无输出。重开和撤销不扩大任务样本量。

## 复算与复跑

从仓库根目录执行，Python 3.10+，不需要模型、浏览器或第三方包。

```sh
python -B -S -m graduation.purpose_trial --verify
python -B -S -m graduation.purpose_trial --run --out build/purpose-new
python -B -S -m graduation.purpose_trial --verify --out build/purpose-new
```

第一条复算[原版 288 行](results/purpose/legacy.jsonl)及[新版 864 行](results/purpose/trial.jsonl)，
核对[原版表](results/purpose/legacy.json)与[新版表](results/purpose/trial.json)。
后两条实跑并复算新版三路；如已有同名结果请换新输出目录。验证时核对题目指纹、调用顺序、日志指纹、
建议集合、重开一致性、撤销后沉默、计数与分位数。输入和日志摘要按 UTF-8、LF 计算。

要重新执行旧版，请在含历史提交的 Git 仓库根目录用 PowerShell 导出该版本到新的临时路径，
只复制试验脚本与题目，不覆盖当前源码：

```powershell
New-Item -ItemType Directory -Path build/purpose-old
git archive --format=zip --output=build/purpose-old.zip 86b13cc4c7930d6072ab477bf08eaedbd7c669a9 cognivm graduation/__init__.py graduation/desk.py graduation/workflow.py
python -B -S -m zipfile -e build/purpose-old.zip build/purpose-old
Copy-Item graduation/purpose_trial.py build/purpose-old/graduation/
Copy-Item -Recurse graduation/data build/purpose-old/graduation/
Push-Location build/purpose-old
try { python -B -S -m graduation.purpose_trial --run --legacy --out ../purpose-old-results } finally { Pop-Location }
```

新版两项消融仅在单线程试验进程内临时替换判断建议适用性的函数，所有方法走真实 `Desk.recall`。
问题顺序与方法顺序分别使用种子 811 和 812。延迟来自每种方法首次和重开后的 192 次调用，
计入 SQLite 读取、候选筛选与排序，排除审批、切换、临时替换、模型和网络；p50 取中位数，
p95 取最近秩。旧版为独立进程，系统负载有波动，不能据此断言提速或推断大规模吞吐。
