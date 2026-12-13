# CogniVM · 让智能体记住跨会话的纠正

[English](README.md) · [选题与协议](MEMORY_INNOVATION.md) · [审稿复盘](REVIEW.md) · [论文大纲](PAPER_OUTLINE.md) · [原产品手册](PRODUCT_GUIDE.md)

前两天都用 Black，今天决定这个项目改用 `ruff format`。明天再让助手格式化代码，它该收到哪条指令？如果撤回这次决定，旧习惯还能恢复吗？CogniVM 按作用域保存当前做法和它的证据来源。

## 项目展示

- [项目官网](https://maile456.github.io/cognivm/) · [离线网页](docs/index.html)，含纠正、临时有效期和撤回的交互演示。
- [浏览器动态演示](promo/interactive_demo.html)，可离线全屏播放完整工作流。
- [48 秒宣传片，普通话配音与中英双语字幕](promo/promo.mp4) · [字幕](promo/subtitles.srt) · [独立音轨](promo/voiceover.wav) · [分镜脚本](promo/storyboard.md)
- [答辩介绍 PPT](presentation/thesis_defense.pptx) · [演讲稿](presentation/SPEAKER_NOTES.md)

当实验表格更新后，可用以下命令重新生成本地展示产物：

```powershell
python promo/build_video.py
python promo/build_audio.py
python presentation/generate_ppt.py
python presentation/check_layout.py
```

## 在本地体验

在仓库根目录运行 `python -m examples.procedural_demo`。示例使用 Python 3.10 以上版本和模拟时钟，自动核对五次输出，离线即可运行。

```text
两次独立会话确认 Black  →  black
明确换工具              →  ruff format
本次临时要求详细输出     →  verbose
到达过期时刻            →  []
撤回换工具的决定        →  black
```

```python
from cognivm import CogniVM

vm = CogniVM()
for day in ("Monday", "Tuesday"):
    vm.record_procedure("formatter", "black", session_id=day)
vm.record_procedure("formatter", "ruff format", session_id="Wednesday", correction=True)
print(vm.recall("Which formatter should I use?").render_system_prefix())
```

[程序记忆寄存器](cognivm/correction_memory.py)按实体、槽位、模态和领域区分作用域。普通观察按不同会话计票，明确纠正即时生效。召回检查有效期和查询词匹配。状态更新无需调用模型。调用方负责传入作用域和稳定的会话标识。自由表达的改口、反讽和隐含例外仍可能漏掉。

当 `CogniVM(db_path=...)` 使用文件型数据库时，程序事件与冷账本共用同一个 SQLite 数据库，保存在 `procedural_events` 表中。磁盘数据库启用 WAL、`synchronous=FULL` 和 busy timeout。重启只重放已提交行，多实例并发由 SQLite 锁处理，遗忘会把对应来源标记为 revoked。现有账本追加路径仍会先提交加密事件，再提交程序投影，因此不宣称单次 `ingest()` 的跨表原子性。

## 实验与复现

公开检索表见 [`practical/study/PUBLIC.md`](practical/study/PUBLIC.md)，结构化工作流、消融与开销表见 [`practical/study/TRIALS.md`](practical/study/TRIALS.md)，有限范围的撤回一致性检查见 [`practical/study/oracle.json`](practical/study/oracle.json)。在仓库根目录运行第一条命令可离线验收，第二条在 `build/` 下独立重跑。

六类红队攻击与已知边界见 [`practical/study/PROBES.md`](practical/study/PROBES.md)。

```powershell
python -S reproduce.py --memory-verify
python reproduce.py --memory
```

独立重跑会在 `build/` 创建新目录，不覆盖仓库中已落盘的记录。

[LongMemEval-S 先导实验](research/records/public-eval-held.json)中，**证据找齐率没有超过 StemBM25**。两者在 379 题中找齐了完全相同的 319 题。先导实验将显式改口都映射到同一个槽位，难以代表结构化的开发流程。该指标也没有测量模型最终是否答对、是否照做。

[结构化工作流重放](practical/study/TRIALS.md)中，Register 严格一致 `39/48`、污染 `3/48`，LastWrite 分别为 `35/48` 和 `10/48`。[失败分层诊断](practical/study/FAILURE_ANALYSIS.md)解释了公开语料为何无法证明类型化纠正或撤回收益。这些是固定模拟和可见词面代理，不是用户研究。

<details>
<summary>历史研究中的 LongMemEval-S 标签核查</summary>

[历史会话检索研究](memeval/ARTIFACT.md)核对了金标会话 ID 与更窄的发言标记口径。先导实验使用会话 ID。完整历史按定义包含全部会话。

<!-- table:Labels -->
| Scope | n | Same labels | Nonempty different | Empty tags | Full hits |
| --- | --- | --- | --- | --- | --- |
| held | 379 | 311 | 27 | 41 | 379 |
| all | 470 | 387 | 32 | 51 | 470 |
<!-- endtable -->

</details>
