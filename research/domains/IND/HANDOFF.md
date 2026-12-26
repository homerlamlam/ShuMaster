# IND 工业与物理系统交接

从 58304e3 增量交付。tasks.json 是待接入清单，每行一个新增任务，按 id 独立计分。coverage.csv 将原有 9 题与新增 23 题分列，合计 32 题。未改公共注册表、试卷、原候选或历史结果。保留同源、相近、难度不均的题，不按技能记录或模型表现筛选。没有调用测评模型。

## 加载与验证

在仓库根目录用 Python 3.12+ 子进程运行（可配置 `SHU_LOCAL_GRADING_PYTHON` 指定本地具备科学计算依赖的解释器）。禁止以作答目录为工作目录或导入路径。开发目录与主仓库同级，换根时设置 IND_ROOT 指向含「题库说明」「领域开发」的父目录。

```powershell
python -B -X utf8 research/domains/IND/adapter.py
python -B -X utf8 research/domains/IND/verify.py
python -B -X utf8 research/domains/IND/verify.py ind-mk02
```

- 总控逐题从路径加载 adapter.py。prepare(task_id, workdir) 接收空 Path，写输入，返回完整适配题面。只给作答者题面和该目录。判分器、素材和参考目录须在作答隔离区外。
- grade(task_id, workdir) 独立从可信原件重建任务，读取 answer.json 或 CAD 的 answer.step，限 16 MB，返回 score 与 detail。直接缺交、格式不符和硬约束失败为 0。输入被篡改也不用于判分。评分过程仅加载本地可信依赖和校验过摘要的上游程序，绝不执行提交脚本。STEP 使用原生 OCCT 解析，生产运行仍应限制进程资源。进程失败或超时作为环境错误重试，不记零。建议调度器独立子进程每次限 180 秒，时长不进入分数。结果通过返回值或独立 JSON 文件传输，第三方库可能向终端打印信息。
- selftest(task_id) 在独立临时目录核对空交、参考、关键反例。verify.py 再测另一份正常交付、输入篡改、非有限数组与排程专项冲突，并在「领域开发/IND/review/题号/」写 review.json 及参考文件。该本地明细含题面、输入摘要、参考、验收分数和理由，禁止公开或挂载给作答者。明细中的原题链接、版本、选题依据与 tasks.json 一致。公开版 details.csv 仅留指标及方法。
- 共享原件为「题库说明/逐题验收/raw/」内 tasks.json 的 raw 文件、同级 mk01 至 mk03.schedule.json 和 geo 内 cadquery-ocp-novtk 8.0.1.1.0。不可用时需恢复校验匹配的缓存。原题历史明细见「题库说明/专项题库初版/分领域/工业与物理系统」。本地 NIST 压缩包名 Practice Data，UCI 242 和 601 压缩包名分别为 energy 和 maintenance，均在「领域开发/IND/」，按 source_url 取原文件并核对 sha。SustainGym 使用同目录 sustaingym-0.1.7-py3-none-any.whl 直接加载，校验 sha，规范化 Windows 包内路径。权利以各来源为准，仓库不分发原件。

## 计分口径与限制

评测基于外部实例、原目标或原环境，采用本地数据交付协议。题面的字段、约束、容差、得分函数在 adapter.py 对应函数中。基准比值截到 0–100。验证通过说明适配器可离线运行，不代表上游整套官方评测分数或真实设备能力。

|专项|输入、判分来源与适配|
|---|---|
|01|NIST L2 sphere 的 ds 和 fit 对，对比正交最小二乘球心与直径，保留原长度单位。另用代数初值与 SciPy 非线性拟合交叉验证。|
|02|BenchCAD Edit 原指令与原实体，原 CodeEdit 入口见 judge。改为 STEP 最终实体交付，检查单实体有效性、毫米包围盒、布尔交并比。保留坐标，拒收未修改原件。不验证代码编辑过程和参数历史。|
|03|SkillsBench ACC 固定原参考的控制逻辑，交双 PID 增益，在完整传感器轨迹重跑。Gymnasium 使用原环境 step 与终止条件，种子 42 单回合，交动作序列。|
|04、05|PYPOWER 5.1.19 内置 case9 和 case14，rundcopf 生成数值基准。按 makeBdc 独立解相角、核支路和节点、totcost 计算成本。迭代上限 150，OPF_VIOLATION=1e-7。只测静态经济调度与 DC 潮流，未新增多期启停或节点价格题。|
|06|SustainGym BuildingEnv 的 OfficeSmall、Warehouse 各 288 步，固定 Tucson 天气与种子42。复演原环境两项加权罚值，功率项非累计 kWh。另有 UCI ENB2012 两个原回归目标，使用预先仿真的负荷值，非动态控制。|
|07|UCI AI4I 原故障分类，去标识符和派生故障字段。与 ENB 同用 default_rng(42) 排列前 80% 训练，单线程随机森林 64 树。使用本地划分及归一化，公开数据存在记忆风险。|
|08|Brandimarte 固定已存排程与摘要，无在线搜索。共享 addition.py 的 CP-SAT 配置为单线程、种子42、确定性预算1。历史下界 40/25/204，工期 40/27/204，mk02 仅为可行基准。额外测漏工序、错工时、前序逆转、同机重叠、整体平移。|
|09|SkillsBench R2R 为六段连续卷材张力控制，沿用原分类，非多批次学习。采用参考的连续 CARE 与滤波反馈，horizon_N 只检查范围，不宣称验证有限时域 MPC。两道独立批式反应题分别检查受限温控和最佳停机，前者用可行基准，后者有解析最优值。|

两道 SkillsBench 保留上游原编号、固定提交和原判分器地址。仅复演参数，不考查提交程序、报告、日志或上游全部断言。NIST、实例库、教学例题和 UCI 无统一百分制，使用本地评分。原第三方输入、数值解和本地评分的角色分别记录。暂无多批次间迭代控制题，IND-09 的三个题号不能解读为三道多批次仿真。pvlib 0.13.1 调用 parse_epw 会报弃用警告，升级前需复验。

## 依赖

本机 NumPy 2.2.3、SciPy 1.17.1、pandas 2.2.3、scikit-learn 1.9.0、PyYAML 6.0.3。其余安装于「领域开发/IND/deps」，不改全局环境。使用 PYPOWER 5.1.19、pyarrow 20.0.0、openpyxl 3.1.5、et-xmlfile 2.0.0、gymnasium 1.1.1、cloudpickle 3.1.1、farama-notifications 0.0.4、pettingzoo 1.26.1、pvlib 0.13.1、h5py 3.14.0。适配器在导入 NumPy 前固定常见 BLAS 和 OpenMP 线程为 1。按步数、固定参考摘要、迭代数与容差计分，不按求解墙钟限时排名。
