# FIN 离线接入

基线 58304e3，分支 feature/bank-fin。tasks.json 同时是逐题公开索引和接入清单，562 个 ready，另有 4 个旧计分任务沿用公共注册。coverage.csv 按交付计数。8 项均达到 3 份，高于 5 份的专项不抵扣其他专项，距每项 5 份还差 8 份。内部能力统计建议按 family 分层，避免 FinAR 的 534 条同型记录或 RecBench 三档规模主导成绩。未改变公共题库、模型成绩或考试入口。

## 总控操作

在当前目录执行以下命令。使用本机 Python，默认从仓库上级查找共享资料，也可将 FIN_ROOT 指向包含 ShuMaster、题库说明、领域开发的目录。题库说明/逐题验收/pkg 已提供 openpyxl、pyarrow 和 numpy。运行时不联网，不需要 Excel。使用独立 Python 子进程，按文件路径加载 adapter.py，不依赖当前工作目录。

```powershell
python -B -X utf8 test_fin.py
python -B -X utf8 test_fin.py --quick
python -B -X utf8 -c "import adapter as f; print(f.selftest('fin-ss-18-05'))"
```

全量加载注册文件逐项重测，3,929 项检查。quick 只检验非工作簿家族首例及 NASA 争议。build.py 从原始索引重建 tasks.json，先逐题验收，通过后才落盘。details.py 在领域开发/FIN/details.jsonl 生成完整题面、原件定位、参考答案或真值指针和过程。已生成 562 行。不要把该文件、评分代码、tasks.json、测试目录或共享资料暴露给作答方。

1. 仅取 status 为 ready 的任务，用 prepare(id, pathlib.Path) 在空目录准备输入，向作答方传递返回的完整题面和该目录。workdir 与原件分离。
2. grade(id, pathlib.Path) 只读交付并独立加载参考。返回 score 和 detail，环境异常单列，不折算成零分。selftest(id) 在领域开发/FIN 下新建并清理独立临时目录。RecBench large 应串行运行，允许百万行 CSV 和足够内存。勿在宿主执行提交代码，解析不可信文件时仍需由总控限制时间、内存及文件访问。
3. 本地适配分独立于原版历史成绩。除对账外均为整题二值判分。单题选择、取数和多表交付应分层显示。只供离线复验，原件再分发条款另核。

## 来源与判分

各题 source_url 固定版本，source_id 保留上游编号。没有显式编号的 MMLU 使用分卷与零基行号。理由、字段、计算依据和自测结果见每行及本地明细。复用题库说明/专项题库初版/分领域/金融与经济及逐题验收/raw 资料。外补文件均在领域开发/FIN，并按下列规则从对应版本定位。

- TAT-QA 读取 dev/test_gold 按 uid 找出表和段落，去除 questions。answer.json 逐项校验 values、unit 和 evidence。多年度按原题顺序，数值按原参考精度，按美元解释 $。证据仅核直接取值行。4daf23d3 按上游减法取正降幅。f96cce90 披露行与表头错位，题面已明确顺序。FIN-05 两条企业汇率影响只测外部冲击在财报中的体现。FIN-06 两条只测流动性与信用风险。
- SkillsBench weighted-gdp-calc 使用 ShuMaster/source 的原表及专项 CSV 题面。原文年份行 10 为空，实际为 9。独立副本去外链。原名 gdp.xlsx，仅接受题面明确的公式结构，155 格，包含按序列代码和年份双条件查表、净出口占比、含端点分位数、GDP 加权。其他等价公式可能被拒绝，样式只核单元格样式标识等，不替代渲染验收。按原数据重算 2022 年为 22.353305%，原参考 22.3 在上游 0.5 容差内。未改原分。
- SpreadsheetBench v2 Verified 的 spreadsheetbench-v2-verified.zip 本地名 verified.zip，SHA256 为 217f73179be93137f0c56e33c926e2ac9501398b6db506d2f14c017912d06d1c。按 Financial_Model/dataset.json 找 input 和 golden。原名 model.xlsx。01_03、16_05、18_05 各 45、47、41 个缺失格。后者直接涉及现金预算，前两题涉及资本开支，均为综合财务模型恢复。对照输入与参考找出缺失公式，逐格用冻结的上游前置值在受限算术解释器复算，与缓存值比较。Cash Budget T41 原为空，T42 原式乘以该格，缓存为零。只在此处补零。原题涉及的工作表保留已有非空值。无整本动态重算、视觉评分或公式依赖链证明，数值等价但依赖不当的表达式仍可能通过。测试包含原参考文件和独立回填、原样、空件、漏格、数值、量级及复用其他格公式。
- InvoiceBenchmark Condition B 复用 prompts/condition_b_engineered.txt 和 output 下 invoices、ground_truth 对应 0001、0002、0004 的 md/json，均按文件名平铺。answer.json 必须包含按原序的明细、税率、折扣金额、税额、小计、校正合计、一致性和贷项标记。逐行数量乘单价，合计按小计加税减非条件折扣。异常说明核有无，描述不判语义，币种由原票固定。
- MMLU high_school_macroeconomics 测试分卷另存 macro.parquet。answer.txt 只交单个选项。逐题检查四个选项、重复和空交。第 349 行长期失业率选项与暂时冲击的解释存疑，未纳入。概念题不代表宏观预测。
- FinAR-Bench 复用 test.txt 结构表，90 家公司，利润、资产负债和现金流三表，统一 2022、2023。answer.md 按项目和年份精确比对十进制金额，不限行顺序，拒绝错表头、重复、漏项及错单位。逐题先与原结构表唯一匹配。PDF 仅在共享存档，未计视觉理解。
- End Close RecBench 合成数据 CC BY 4.0。small 用共享 csv，medium 和 large 使用各自 payouts、bank_statements、truth_payout_bank 下 part-0000.parquet，另存为 规模-表名.parquet。规则配对涉及币种、到账时差、参考号和金额，符合金融对账。按公开 payout_id 过滤标签，排除 C 层。每档整批一题，分别 73955、654939、3594606 对。pairs.csv 以精确匹配 F1 计分，未知或重复 ID 整份无效，漏项降低召回。合成 ID 顺序可能提供捷径，三档不能作为三种能力。体育胜差题不接入。

## 保留复核

SkillsBench xlsx-recover-data 原件及历史成绩保留。test_fin.py 从原 verifier 静态读取原始值，在内存补齐预算表并检查十年合计。Growth Analysis B8 的 7444.4 为 2019–2023 均值。C8:J8 八列均符合 2019–2024 六年，按该口径 B8 为 7610.3。维持暂停，不替换参考，不重复注册。SpreadsheetBench 旧版 41348 涉及预算编号但不恢复预算。Verified 14_03 有数据表联动差异，留待单独复核。所有原候选继续保留，未按模型成绩或 Skill 调用筛除。
