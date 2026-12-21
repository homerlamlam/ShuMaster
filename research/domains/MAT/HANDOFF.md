# MAT 离线接入

共同基线 58304e3。只枚举 tasks.json 的 ready 行，按 id 加载同目录 adapter.py。coverage.csv 含旧题计数，不重复注册 bike-rebalance 和 exam-block-sequencing。24 个新增题，另有两道 pending 和一道 review。保留全部原候选。未使用模型、Skill 记录或历史成绩筛选。

## 接入清单

1. 在主仓库同层保留 领域开发/MAT，或设置 SHUMASTER_MAT 指向其中的本地快照目录。每题文件为 id.json，包含 data、ref、target。只供可信的准备与评分进程读取。tasks.json 的 sha256 锁定每个包。原始来源与判分入口见 source_url 和 verifier。只有离线副本齐备时才启用，公共仓库不带数据或完整题面。
2. 宿主使用独立子进程 importlib 加载。prepare(id, Path) 写 input.json，返回完整指令，交给作答者的仅有这两项。不要挂载数据目录、源码或注册表。交付为单个普通文件 answer.json，最大 64 KiB。grade(id, Path) 重新读受信包，不采信工作区输入，不执行提交代码。缺件或错误答案返回 0 和理由，快照缺失、校验不符或基础设施异常应由总控标环境失败。selftest(id) 在本地 MAT 目录创建独立临时目录，成功返回题号、参考得分和检查数。
3. 仅在总控仓库做注册表、试卷及清单接线。不要将适配得分与上游原版成绩直接混用。建议每次接入在仓库根目录执行以下命令。

```powershell
python -B -X utf8 research/domains/MAT/verify.py
```

验收环境 Windows、CPython 3.13.8。日常判分仅用标准库。verify.py 逐题测试原参考或本地构造见证、缺交、关键错误、可行替代、无效 JSON 和覆盖输入，另测环境异常。158 次 selftest 交付，24 个参考均为 100。详细判据见 adapter.py 的 cases 和各检查函数。每行任务与下表通过 topic、source_id 对应。

## 选题与评分

|专项|原题与选题理由|交付、判据和限制|
|---|---|---|
|01|NL4Opt test 的 -180744128 比例、-38093970 双需求、-2015083686 倍数、741805703 多个上下界|按原文顺序声明变量及英文关键词。核对方向、系数、约束集合和非负连续解。支持打乱顺序、正比例缩放和重复行。系数归一化到十位小数，绝对误差 1e-7。模型或解错误 0，可行未优 70，达最优 100。未支持任意等价改写。砂石题上游 GREATER_OR_EQUAL 与 must be thrice 有差异，明确按原文等式。|
|02|Solomon C101、C102、C103 同一客户群不同时间窗，刻意保留近重复|逐车回放，核服务、等待、回仓、覆盖与容量。欧氏时间误差 1e-7。需求下界 10 车，参考总长 828.94（两位小数，基准值非独立最优证明）。10 车得 82 加 18 乘参考距离与实际距离比，封顶 100。更多车得 900 除以车数。|
|03|OR-Library ft06、la01、la05 覆盖不同机器瓶颈|按每道工序提交整数起点，机器半开区间独占，核完整性、工艺顺序和工期。目标来自 JSPLIB，见证由单线程 MILP 在给定上界内求出。|
|04|OR-Library cap71、72、73 同一空间运输成本下改变开站费用|提交每个客户的站点。重新累计容量、开站及服务费，金额放大 100000 倍用整数核算。三题每站容量均等于总需求，可整户分配。枚举 65535 个非空子集，逐户最低成本，与 capopt 一致。|
|05|miniF2F 的 aime_1984_p1、mathd_algebra_43、induction_12dvd4expnp1p20 分别检查数列求和、直线、归纳|由第三方原命题转为受限证明证书。用 Fraction 逐项核 98 元恒等式，直线须同时证明斜率和截距再由固定规则得交点，归纳核基例和递推系数恒等式。完整证明 100。未运行 Lean，不提供通用策略语言。|
|06|IPC 2000 BLOCKS-4-0/1/2 从空桌堆叠或拆解重排|四算子 STRIPS 专用状态机，逐步核手空、持有、可移、支撑和终态。BFS 穷尽到首个目标，最短分别为 6、10、6 步。|
|07|TravelPlanner test 第 2、8、9、10、74 行（数据行从 1 起），单人三日不同预算与航线|使用随题 reference_information，固定直飞、两晚、五餐、两景点。按索引验地点、日期、用餐时段、重复和总价，符合得 100。仅使用可解析的往返航班和住宿，沿用快照城市标签，未验证现实地址、实时营业与票价。限制与费用口径在 prepare 明示。|

03、04、06 可行后按 100 × 最优值 / 实际值计分。所有专项不合法交付为 0。上游没有可直接使用的独立判分器时 verifier 指向本地实现。其余原入口保留用于追溯，适配器独立评分。

## 重建与复核

从本地原件重建可在同级目录结构下执行 python -B -X utf8 research/domains/MAT/build.py。会重写本地包，不自动覆盖仓库索引，先在独立副本里核对新生成的 tasks.json 和全部自测再切换。原始外部文件名与哈希见 sources.sha256。jobshop 对应 jobshop1.txt，jsp.json 来自 [JSPLIB](https://github.com/tamy0612/JSPLIB/blob/master/instances.json)，capopt 来自 [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt)。b1 至 b3 对应顺序编号，domain 为相同 PDDL 目录下的 [domain.pddl](https://raw.githubusercontent.com/potassco/pddl-instances/master/ipc-2000/domains/blocks-strips-typed/domain.pddl)。其他来源按任务 URL，NL、MF 读初版专项 CSV，TP 读逐题验收 raw。重建使用 NumPy 2.2.3、SciPy 1.17.1、HiGHS 1.12.0，OPENBLAS_NUM_THREADS=1，求解器 threads=1、seed=0、每题 30 秒 / 100000 节点、相对间隙 0、可行误差 1e-8。SciPy 提示额外参数透传 HiGHS。其余均为确定性单线程，固定参考、有限枚举或单次遍历，不用随机搜索。

- TP:test/6 最低两晚和机票已超预算，TP:test/7 唯一往返与适配餐时冲突。待评估其他交通或餐次，不计分。
- Civ6 由 replay.py 在独立副本重建地图和验证器相对路径，使用 ShuMaster-DevNotes/.venv/Scripts/python.exe -B -X utf8 research/domains/MAT/replay.py（pytest 8.4.1）。原版 Dockerfile 为 python:3.12-slim，此次本地等效路径复放，未启动原容器。参考通过 8/10，底层评估通过，NEIGHBORHOOD 六对坐标与单对断言冲突，CANAL 缺奖励键。越界 CAMPUS 由底层拒绝。保留 review，未放宽原断言，未发布地图。
