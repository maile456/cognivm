# 复现实验

在仓库根目录使用 Python 3.10 或更高版本。实验入口只依赖标准库和本仓库代码。请保留 Python 断言，不要加 `-O`。

## 核对已提交的证据

```bash
python -m graduation.reproduce
```

默认全程离线，不下载模型。程序根据 [场景集](../privacy_study/data/scenarios.jsonl) 的校验值和固定种子重走抽样，核对 [分级原始记录](results/model.jsonl) 的样本、标签、预测、调用标志与耗时，再计算 [分级汇总](results/model.json)。它也会检查 [工作流原始记录](results/workflow.jsonl) 是否有缺项或重复，复算 [工作流汇总](results/workflow.json)。这是原始日志的一致性核验。要独立生成预测，请继续下一节。

## 在 Windows x64 上重新推理

```bash
python -m graduation.reproduce --run
```

程序先校验已发布的结果。首次运行会按 [下载脚本](fetch_model.py) 的固定版本获取 Qwen2.5-3B-Instruct Q4_K_M 权重及 llama.cpp b13171 的 Windows Vulkan 发布包，之后优先使用本地缓存。模型大小为 2,104,932,768 字节。请给压缩包、临时解压和日志留出额外空间。模型和运行时各自适用上游许可。

| 缓存文件，位于 `build/graduation/` | SHA-256 |
| --- | --- |
| `qwen2.5-3b-instruct-q4_k_m.gguf` | `626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d` |
| `llama-b13171-bin-win-vulkan-x64.zip` | `71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd` |

下载和缓存均检查哈希。若校验失败，请先把异常文件移至隔离目录，再重试。运行时每次解压到本次输出目录中的临时子目录，在 `127.0.0.1` 的空闲端口启动，只运行一个推理槽位，上下文长度 4096。默认传入 `-ngl 99`。希望只用 CPU 执行推理时可加 `--gpu-layers 0`，该模式仍使用同一 Windows 构建。

脚本在正常结束、报错或键盘中断时清理自己启动的模型进程及临时解压目录。遇到环境问题可查看当次的 `server.log`。推理请求只发往环回地址，程序不读取个人工作台数据库。首次下载依赖网络，已缓存模型和运行时后可断网复跑。

## 复用本机已有的服务

```bash
python -m graduation.reproduce --run --existing-server 18089
```

省略端口时使用 `18089`。脚本只连接指定的 `127.0.0.1` 端口，不接管或关闭该进程。自备服务请使用 llama.cpp b13171，以 `--alias local` 启动，`-m` 指向本仓库 `build/graduation/` 内上述模型，推荐传绝对路径。程序核对本地权重哈希及 `/props` 返回的模型路径、构建号和别名。已有服务自行报告这些信息，运行时二进制的来源需要自行确认。

## 输出与差异

默认在 `build/graduation/runs/` 下新建一个带 UTC 时间戳的目录。`--out` 可指定尚未存在的目录。以下两条命令先生成一批新结果，再离线核对同一批。

```bash
python -m graduation.reproduce --run --out build/graduation/review-01
python -m graduation.reproduce --verify --out build/graduation/review-01
```

每批包含 `model.jsonl`、`model.json`、`workflow.jsonl`、`workflow.json`。`reproduction.json` 另外保存环境信息、各文件哈希、逐样本预测或路由变化以及发生变化的工作流记录。原始 `graduation/results/` 不会被复跑覆盖。

退出码 0 表示实验或日志核验执行成功。`DRIFT` 表示在可比的样本上发现预测、路由或工作流结果不同。要让逐条差异触发退出码 3，请加 `--strict`。此选项不比较耗时。内部校验或推理失败以 1 退出，命令行用法错误返回 2。

### 同一模型两次执行的差异

本机复用原服务重跑时，五路共 675 次分级和路由以及 168 条工作流记录均与参考批次一致。随后用相同权重、构建号、上下文长度和种子新建两个批次，先在原服务仍运行时[启动第二个进程](results/cold/parallel/model.jsonl)，再关闭原服务后[独占运行](results/cold/model.jsonl)。两次新进程的预测和路由逐条一致，工作流结果也与参考批次相同。下表由[参考记录](results/model.jsonl)与独占运行日志按样本 ID 核对。

两次新进程实验中，级联方法的 P50 分别为 [716.615 毫秒](results/cold/parallel/model.json)和 [33.209 毫秒](results/cold/model.json)。复现时应避免同时运行多个模型服务。独占运行仍然出现相同的分级偏差，现有实验没有定位偏差来源。两次新进程在计时前都执行了预热，表中没有测量首次启动耗时。

| 方法 | 参考答对数 / 135 | 新进程答对数 / 135 | 预测或路由变化数 |
| --- | ---: | ---: | ---: |
| zero_shot | 36 | 33 | 27 |
| cascade | 72 | 71 | 14 |
| no_l0 | 39 | 37 | 22 |
| last_turn | 72 | 62 | 13 |
| rules | 99 | 99 | 0 |

不带 `--out` 的离线核验会检查三批分级证据，核对两次新进程结果是否一致，并显示它们相对参考批次的已知差异。因此加上 `--strict` 会得到预期的退出码 3。只比较指定复跑目录与参考批次时，使用 `--verify --out 目录 --strict`。各批次中规则方法的答对数均最高，级联方法均未漏判 S4。两点均仅适用于这批样本。

## 怎样读这些结果

- **分级。** 固定种子 811，从人工构造场景的留出集按每个场景族抽 3 条，共 135 条。种子 812 决定同一样本上五个方法的调用顺序。温度 0，推理种子 811。预热不计入样本耗时。宏 F1 对 S0 至 S4 等权平均，S4 漏判统计真实标签为 S4 却被判为其他等级的数量。P50 取中位数，P95 取升序第 `floor(0.95 × (n−1))` 个值，从 0 开始计数。延迟随负载、硬件和缓存变化，复跑记录保留实测值。
- **场景策略。** 6 个饮食、出行或日程示例，分授权和未授权，每个都经过 3 种使用场景与 3 种方法，共 108 条。公屏与主动提醒中的原文标记命中、已授权公屏摘要的可见性分别计数。明示授权后，题目选项交换顺序，再对完整方案和关闭摘要两路分别调用本机模型，共 24 条。多次干预来自相同示例，不能当作 24 位用户。
- **遗忘。** 12 条工作台重启检查，另有 2 种依赖形状、6 种规模、2 种删除方式，共 24 条对照。测试在一次性 SQLite 库中执行，检查已登记的派生记录及独立对照是否保留。结论限于这些已登记关系和当前探针，不覆盖备份、同义改写或模型参数。

## English quick start

Run `python -m graduation.reproduce` for offline consistency checks. Use `python -m graduation.reproduce --run` on Windows x64 for a fresh inference and SQLite workflow run. With a compatible local llama.cpp b13171 server already running, add `--existing-server 18089`. Both live modes verify the model file and recompute all predictions and choice tasks. Each run writes a new directory under `build/graduation/runs/`. Inspect `reproduction.json` for discrepancies. `--strict` returns 3 on prediction, routing or workflow drift and ignores timing. The archived separate-process trial shows real prediction drift, so this exit code is expected for the offline comparison without an explicit output directory. The scenarios are controlled fixtures and the results describe this test set only.
