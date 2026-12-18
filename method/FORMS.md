# 固定卷选题与回测

回测包根目录包含脚本、四个归一化成绩矩阵、一次成本记录和已生成的报告。解压后在根目录运行下列命令。首次用 uv 获取 NumPy 时需要联网。已有 Python 3.11+ 和 NumPy 2.2.3 时可从 python 开始运行，离线复算无需登录模型。指定新的输出目录。

```sh
uv run --with numpy==2.2.3 python scripts/forms.py banks.json --out replay --probe probe.json --repeat20 20
```

- `index.html` 为本地报告，`forms.csv` 为有序题号，`results.json` 含选题种子、门槛、输入 SHA256、逐配置分数和判定依据。
- 自定义时可用 `--sizes 10 20 30 50`、`--draws 4096`、`--seed 20261217`。每个题量均单独生成。更换数据或种子时移除 `--probe`。未测用量不获得通过标记。
- `--repeat20 20` 对 20 题卷换 20 个种子检验选题稳定性，复用原验证组。只报告通过次数，不用来替换首次试卷。各次结果并非独立新模型试验。

## 可复用的输入

banks.json 是 JSON 数组。每个题库含唯一 name，两个互斥的配置名列表 train、test，每组至少两项。rows 每行含唯一字符串 id、任务分类 group，以及分别按配置顺序排列的 train、test 分数数组，值域为 0 到 1。至少需要与最大题量相同的题数。可选字段如下。

| 字段 | 含义 |
|---|---|
| train_off、test_off | 启用与关闭的配对实验中，原数组表示启用，这两列表示关闭，配置顺序一致。所有任务同时提供 |
| cost | 仅从选题组计算的相对开销，缺失时禁用成本优化 |
| tokens、seconds | 仅用于验收的单题用量和秒数。配对另需 tokens_off、seconds_off。未知就省略 |
| probe.json | 独立的本机用量。包含 name、model、workers、elapsed、check_seconds 以及按原卷顺序提供 id、tokens、seconds 的 rows。只匹配单组运行。由使用者确认相同版本和模型来源 |

scripts/form_sources.py 提供四种历史快照转换示例。它读取预先准备的本地文件，未内置联网抓取。复算直接用已归一化的 banks.json 即可。整理原始资料时先核对题号、分数单位、版本和完整度，再按上游配置切分。不要把同一配置的重复试跑拆到两侧。

## 选题与验收

每套试卷按训练组平均成绩分五层，同分随机打散，每层等量不放回抽样。每个题量生成 4096 个候选，选择训练组损失最小的一套。损失为平均绝对误差，加上区分度偏差的 0.25 倍、题型分布总变差距离的 0.06 倍，以及相对平均开销的 0.035 倍。区分度用各题在不同配置间的标准差近似。配对情形对启用分、关闭分及差值三项误差取平均。权重是本次工程选择，未经跨库校准。等量随机抽卷提供基线。

试卷先冻结，留出配置只做验收。误差单位是百分点。平均绝对误差 ≤ 5，绝对误差第 90 百分位 ≤ 10，配对时增益平均绝对误差也须 ≤ 5。至少 5 个验证配置，完整成绩相差至少 5 分的可比组数 ≥ 10，方向判对率 ≥ 90%，打平也算未判对。总用量 ≤ 500 万 Token，5 路耗时 ≤ 1200 秒。回放按题号顺序分给最先空闲的工作进程。缺失用量、超预算、误差大、排名不稳及证据不足分别标注。此为项目内部试用标准，各对比组共享模型，不代表独立置信度。

## 数据和解释范围

- [SWE-bench Verified](https://github.com/SWE-bench/experiments/tree/40f164d5b8f1d249bf95a6df8b74b577fd8e519d) 的 500 题，28 套 2025 年配置用于选题，11 套 2026-02-17 mini-v2.0.0 配置用于验证。成本优化采用训练配置相对费用中位数。验收来自 GPT-5.2 High 的历史轨迹，计缓存。500 个题号中 3 个调用数不齐，按缺失处理。没有计入容器和判分。该验证组在此前调研中已被分析过。
- [SkillsBench 公开记录](https://huggingface.co/datasets/benchflow/skillsbench-leaderboard/tree/f104580363a9642563593c475620196ecd36687d) 取 PR2/3 历史配对数据，按与 v1.1 题卡匹配的 ID 求交集，历史任务内容未逐一核实为相同版本。保留每组至少 69 个配对 ID 的配置，共同题 64 道。4 个配置选题，6 个配置验证。按任务、配置、模式平均，超时计 0，和此前排除超时的回测口径不同。两种模式都计时。没有 Token 字段值。增益只对应上游配套 Skill。
- [LiveCodeBench 逐题 pass@1](https://github.com/LiveCodeBench/livecodebench.github.io/blob/f186ab5041d6b768733b8ae8145151c867942134/build/performances_generation.json) 的 1055 题，14 个配置选题，14 个 OpenAI、Google 配置验证。采用文件中的逐题均值，不模拟重新采样。模型配置数包含推理强度变体。编程题不能代表开发全流程。
- [Terminal-Bench 2.0 第三方轨迹](https://huggingface.co/datasets/harithoppil/terminal-bench-2-trajectories/tree/55a149973cd83bfe3484d4fe1272fcd8181e3a28) 剔除空奖励，按模型与 Agent 求共同 88 题。5 个 Opus 4.6 配置选题，其余 5 个验证。仅有机器学习与其他两类标签。未与 [4.1 榜单](https://github.com/harbor-framework/terminal-bench) 合并。所查 4.1 提交文件没有可直接对齐的逐题分数。
- 本机记录只用于 20 题 LiveCodeBench 固定卷。使用 [v6 镜像](https://huggingface.co/datasets/drproduck/livecodebench-v6) 和[补充镜像](https://huggingface.co/datasets/bzantium/livecodebench) 同题号及相同题面。Codex CLI 临时只读会话，仅返回代码，提示不调用工具，5 路并发。总 Token 为输入加输出，缓存输入已包含。每题事件流均有两条 error 类型记录，采集器只保存了事件类型，无法确定原因。20 题都有完整输出、用量和验收。独立 WASI Python 3.11.4 中逐例执行，无主机目录映射。标准输入题按空白分隔比较，函数题比对 JSON 结果。用时合计按并行生成墙钟时间加公开样例检查时间和额外用例各题检查时间之和计算，未计下载与准备。非端到端秒表时间，非官方评分器。题面可能出现在训练数据。全对时存在天花板效应，无法说明安装的 Skill 有帮助。
- 这些数据供本地研究复算。回测包不含原始题面、测试用例或本机模型输出。代码许可与上游数据条款分别适用。
