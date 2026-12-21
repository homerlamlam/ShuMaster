# SCI 离线题库交接

基线 `58304e3`，分支 `feature/bank-sci`。本目录只提供独立适配和接入清单。没有注册到公共试卷、运行真实模型、合并或发布。

## 接入

- 读取 [tasks.json](tasks.json) 的 162 个 ready 对象，以 id 加载同目录的 adapter.py。现有 exoplanet-detection-period、mars-clouds-clustering、lake-warming-attribution、lab-unit-harmonization 保持原入口。合计 166 题。[coverage.csv](coverage.csv) 按专项汇总，[details.csv](details.csv) 按 id 给出输入、交付、私有参考位置、限制与验收结果。原题版本取固定来源链接或 version 字段。其余 103 条原候选见 [backlog.csv](backlog.csv)，不注册，初版备注作为下一步排查线索。
- 在受信任子进程中导入，传入已经存在的空 pathlib.Path。prepare(id, workdir) 返回完整题面并仅复制输入。文件名相对 workdir，KramaBench 输入另有 input/ 前缀。grade(id, workdir) 读取受信任快照和交付，返回 score 与 detail。selftest(id) 在临时目录构造参考、空交与反例，分别要求 100、0、0。缺原件、摘要不符或虚拟机启动失败向上抛异常。不要把异常折算成零分。
- 只把题面和作答目录交给隔离的作答环境。不要向作答进程挂载仓库、题库、其他任务、网络或私有目录。不要在作答目录启动宿主 Python。参考交付由 deliver 生成，仅供离线验证。集成层仍需处理目录隔离、子进程超时、界面和成绩映射。
- 默认从仓库的父目录寻找 题库说明/逐题验收 与 领域开发/SCI。部署时可用 SHU_SCI_ROOT 指向同时含这两个子目录的根目录。必须保留本机私有素材。快照为 领域开发/SCI/<id>.json，含原题正文或组装字段、参考、素材 URL 与哈希。它们与作答目录分离。判分以 tasks.json 的 snapshot 锁定快照。共享 raw 素材在 prepare 时另核 SHA-256。

## 本机复验

在独立工作树根目录运行。使用 Windows Python 3.13.8、NumPy 2.2.3，参考分布求解需 SciPy 1.17.1，图像需 Pillow 12.2。完整验收串行启动 8 次虚拟机，给每次启动预留 150 秒。可选 --wave 使用私有 tools 下 ObsPy 1.5.2 读取 45 条 MSEED 记录。

```powershell
Set-Location research/domains/SCI
python -B -X utf8 verify.py --wave
python -B -X utf8 verify.py --fast
python -B -X utf8 adapter.py sci-sci-38 sci-sci09-item-0
```

--fast 跳过四道需虚拟机的 SciCode。build.py 仅用于在原工作区从现有受信快照重建本地包与 tasks.json，需要原始逐题验收脚本及其 pkg、sci6pkg、linux5、HDF5 和下列外部文件。不要在常规判分时运行。更换来源后必须重新全量验证再用 report.py 导出表格，后者只生成固定验收规格，不运行测试。

## 评分及边界

- SCI-01 把 KRA:astronomy-easy-4 从原 SCI-07 按太阳周期内容归入本项，仅计一次。周期整年与峰谷年份按原答案结构化匹配。引力波的三个模板各验 SNR、总质量，绝对偏差分别不超过 0.25、0.1。只核交付，未重跑 PyCBC。
- SCI-02 保留原聚类题。新增 [Mars-Bench](https://mars-bench.github.io/) 两个独立像素标注任务，测二值分割，不能解释成新增两道点聚类题。按每图前景 IoU 等权，空背景无法靠背景占比得高分。使用 [巨石 v1](https://zenodo.org/records/15494673) 全部四张测试图和 [陨坑 v1](https://zenodo.org/records/15494686) 的四张测试图，文件名见 samples。原始图与掩膜均核 ZIP 长度和 CRC。私有目录保存 15494673-data.zip 以及 15494686-data.zip 的末段（从字节 1059700000 开始，仅用作中央目录），后者的 images-、masks- 前缀 PNG 是按原 ZIP 条目取出的样本。没有复现完整榜单。
- SCI-03 使用 2019-07-04 19 至 20 时的原始台站、波形和独立人工目录，102 条事件。上游允许多对多命中，题面写 ≥0.6，测试分别严格大于 0.4 和 0.6。保留上游 F1 及两阈值结果作诊断。正式分为按时间排序、严格小于 5 秒的一对一 F1 × 100，重复与越窗拒绝。固定目录回放只证明判分一致，未验证 SeisBench 拾取模型与权重。历史固定交付成绩不迁移。
- SCI-03、06 各另有三道 [Earth-Iron](https://huggingface.co/datasets/PrismaX/Earth-Iron/tree/9731e07d2363dbad8d005834f31156a2983ee7e7) 知识题，以 split 与 idx 定位。私有目录存原 multiple_choice 和 true_false Parquet。只比较原选项，判断题有猜中风险，建议和实作分列。雷达逐条核对 15 份 960000 字节 I/Q 与元数据，心率、呼吸率容差分别为 3 和 2 bpm，各按 5、7、9、11、13 条命中累计，每档 10 分。超过一例倍频或半频、缺记录或范围异常计零。仅作信号处理。
- SCI-04、07 的 KramaBench 只判最终答案。数值精确匹配，字符串忽略首尾空白与大小写，年份列表无序。轨道变化率允许绝对误差 0.00005。冲突题只核计数。参考来自原 workload，未重新执行全部论文分析或使用模型裁判。
- SCI-05、08 的 SciCode 以整题注册，逐项运行原测试表达式。1、38 使用原 dev 参考，35、42 按原题物理常数、公式另写参考。38 的原函数头无参数，按题面及测试改为可变参数。目标来自 [test_data.h5](https://huggingface.co/datasets/arcee-train/scicode-test-data/blob/ce6a5cb782c96a699301df0f5a94e2231ad140d2/test_data.h5)。QEMU TCG 使用 linux5 的内核与只读基础包、私有 base.img、640 MiB、无网卡和宿主挂载。仅将代码、测试输入及表达式送入临时 Linux 客机，Python 3.12 与 NumPy 2.2.4 运行，宿主按形状和 allclose 比较，rtol 1e-5、atol 1e-8。每题用例等权，仅覆盖给定输入。宿主不执行提交代码。
- SCI-08 的 Terminal-Bench 两题沿用本机既有离线复判依据。分布验 150000 个正有限概率、归一化误差 ≤1e-6 和双向 KL 距 10 各 ≤0.001。拉曼峰按上游中心、宽度、幅度和偏移容差逐峰计分。不执行附带脚本。
- SCI-09 的 137 题来自 GIFT-Eval 同一 solar/D/short 数据集。只开放首窗前 305 日，最后输入为 2006-11-01，预测 11 月 2 日至 12 月 1 日。原第二窗不开放，避免暴露首窗真值。得分为 100 × max(0, 1 − MAE / 周重复 MAE)，基线为零时只给零误差满分。保留原始 MAE 和基线。该分属于本地分，同源序列不代表 137 类能力，建议按专项汇总。
