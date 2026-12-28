# 软件工程卷的题目来源与判分范围

[现有 dev 卷](../forms/dev.json)共 20 题。前 7 题保留原顺序和判分方式，第 8–20 题取自三个开源基准。公开八领域汇总卷按原有规则收录同一批题。各题等权，新增题逐题按通过或未通过计分。不同版本的整卷均分不宜直接比较。

## 逐题索引

点击题名查看本地题面，点击原题编号查看上游。第 8–15 题的数字表示在未修复版本上，失败用例数占所选上游用例数的比例。

| 序号 | 题目 | 来源与原题编号 | 范围或旧版失败数 |
|---:|---|---|---|
| 1 | [模拟大模型前缀缓存](../cards/llm-prefix-cache-replay.md) | [SkillsBench · llm-prefix-cache-replay](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668) | 缓存语义和淘汰策略 |
| 2 | [并行文本检索](../cards/parallel-tfidf-search.md) | [SkillsBench · parallel-tfidf-search](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668) | 并行检索与性能 |
| 3 | [数值首尾筛选](../cards/pub-dev-ev-humaneval-146.md) | [EvalPlus · HumanEval/146](https://huggingface.co/datasets/evalplus/humanevalplus/blob/d32357cf319e50e9c8d8dab5ea876c72b0fd321b/test.jsonl) | 函数实现 |
| 4 | [字符串筛选与排序](../cards/pub-dev-ev-humaneval-149.md) | [EvalPlus · HumanEval/149](https://huggingface.co/datasets/evalplus/humanevalplus/blob/d32357cf319e50e9c8d8dab5ea876c72b0fd321b/test.jsonl) | 函数实现 |
| 5 | [循环移位子串](../cards/pub-dev-ev-humaneval-154.md) | [EvalPlus · HumanEval/154](https://huggingface.co/datasets/evalplus/humanevalplus/blob/d32357cf319e50e9c8d8dab5ea876c72b0fd321b/test.jsonl) | 函数实现 |
| 6 | [字典键的大小写](../cards/pub-dev-ev-humaneval-95.md) | [EvalPlus · HumanEval/95](https://huggingface.co/datasets/evalplus/humanevalplus/blob/d32357cf319e50e9c8d8dab5ea876c72b0fd321b/test.jsonl) | 函数实现 |
| 7 | [日志中的 IPv4 与日期](../cards/pub-dev-tb-regex-log.md) | [Terminal-Bench 2.0 · regex-log](https://github.com/harbor-framework/terminal-bench-2/blob/2fd12b88aafdd04a52c298e3940bcb189f9766d6/regex-log/instruction.md) | 正则匹配 |
| 8 | [attrs 预初始化与关键字默认值](../cards/pub-dev-live-attrs-1319.md) | [SWE-bench-Live · python-attrs__attrs-1319](https://github.com/python-attrs/attrs/pull/1319) | verified，2 / 10 |
| 9 | [attrs 验证器与字段过滤兼容](../cards/pub-dev-live-attrs-1320.md) | [SWE-bench-Live · python-attrs__attrs-1320](https://github.com/python-attrs/attrs/pull/1320) | verified，1 / 6 |
| 10 | [attrs 子类初始化钩子](../cards/pub-dev-live-attrs-1321.md) | [SWE-bench-Live · python-attrs__attrs-1321](https://github.com/python-attrs/attrs/pull/1321) | verified，2 / 5 |
| 11 | [attrs 组合转换器与可选值](../cards/pub-dev-live-attrs-1372.md) | [SWE-bench-Live · python-attrs__attrs-1372](https://github.com/python-attrs/attrs/pull/1372) | verified，4 / 12 |
| 12 | [attrs 生成器字段变换与继承](../cards/pub-dev-live-attrs-1417.md) | [SWE-bench-Live · python-attrs__attrs-1417](https://github.com/python-attrs/attrs/pull/1417) | verified，1 / 12 |
| 13 | [Loguru 转义标签与反斜杠](../cards/pub-dev-live-loguru-1236.md) | [SWE-bench-Live · delgan__loguru-1236](https://github.com/Delgan/loguru/pull/1236) | verified，3 / 21 |
| 14 | [Loguru 强制颜色与终端兼容](../cards/pub-dev-live-loguru-1306.md) | [SWE-bench-Live · delgan__loguru-1306](https://github.com/Delgan/loguru/pull/1306) | lite，10 / 29 |
| 15 | [NetworkX 层序遍历与生成器](../cards/pub-dev-live-networkx-8013.md) | [SWE-bench-Live · networkx__networkx-8013](https://github.com/networkx/networkx/pull/8013) | verified，1 / 12 |
| 16 | [Django 提取迁移图遍历方法](../cards/pub-dev-aider-django.md) | [Aider · graph_MigrationGraph_iterative_dfs](https://github.com/Aider-AI/refactor-benchmark/tree/c90dfb67d829f4da2759955a69111fc5f3b0e0fd/refactor-benchmark/graph_MigrationGraph_iterative_dfs) | 提取顶层函数 |
| 17 | [pandas 提取拼接输入清理方法](../cards/pub-dev-aider-pandas.md) | [Aider · concat__Concatenator__clean_keys_and_objs](https://github.com/Aider-AI/refactor-benchmark/tree/c90dfb67d829f4da2759955a69111fc5f3b0e0fd/refactor-benchmark/concat__Concatenator__clean_keys_and_objs) | 提取顶层函数 |
| 18 | [scikit-learn 提取特征筛选方法](../cards/pub-dev-aider-sklearn.md) | [Aider · text_CountVectorizer__limit_features](https://github.com/Aider-AI/refactor-benchmark/tree/c90dfb67d829f4da2759955a69111fc5f3b0e0fd/refactor-benchmark/text_CountVectorizer__limit_features) | 提取顶层函数 |
| 19 | [Django 有序集合反向迭代回归测试](../cards/pub-dev-swt-django-14089.md) | [SWT-Bench Verified · django__django-14089](https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp/blob/70675e4c5e43093a3e5e60cf6128f9757471ab40/data/test-00000-of-00001.parquet) | 测试须先失败再通过 |
| 20 | [Django 负时长解析回归测试](../cards/pub-dev-swt-django-10999.md) | [SWT-Bench Verified · django__django-10999](https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp/blob/70675e4c5e43093a3e5e60cf6128f9757471ab40/data/test-00000-of-00001.parquet) | 测试须先失败再通过 |

## 本地适配与验收

[新增题来源清单](../method/dev_upstreams.json)记录数据集固定版本、实例号、题面摘要、项目版本或输入文件摘要、测试选择或评分来源。上游题面保留英文，统一换行及部分空白。题卡中 `<!-- ShuMaster local port -->` 之后注明本地交付要求。授权见[第三方许可](licenses/THIRD_PARTY_LICENSES.md)和各题 `source/<题号>/LICENSE`。

### 8–15　修复真实项目缺陷

选取 [Microsoft SWE-bench-Live](https://github.com/microsoft/SWE-bench-Live) 的 7 道 verified 和 1 道 lite。使用各自基础提交的源码，将上游测试补丁应用后，抽取相关测试、固定数据和所需依赖，保留断言。用例涵盖本次修复和既有行为。每题的全部所选用例均通过才得分。

- attrs 将原仓库的 `src/` 映射到作答目录，提供 `attr/` 和 `attrs/` 两个包。
- Loguru 分别提供 `loguru/_colorizer.py` 和 `loguru/_colorama.py`。判分使用对应的上游测试和本地导入路径。
- NetworkX 在导入时用提交的 `breadth_first_search.py` 替换对应模块，其他模块来自 [env.txt](../env.txt) 固定的 NetworkX 3.7。原始问题允许拒绝生成器或正确处理生成器，上游测试只接受后者。

共选取 107 个上游用例，未修复版 24 个失败、83 个通过，应用对应上游修复后 107 个全部通过。这里只运行所列用例，未执行各项目完整测试套件。

### 16–18　按指定范围提取函数

使用 [Aider Refactor Benchmark](https://github.com/Aider-AI/refactor-benchmark) 的题面、单文件输入和原题参数。将 [Aider 的语法树检查](https://github.com/Aider-AI/aider/blob/40a5a88d56c2728f693c0ef25e991699b9d74270/benchmark/refactor_tools.py) 嵌入各题判分器，从作答目录读取文件。上游检查同名顶层函数和原类的语法树节点数，要求与各自预期值的偏差小于 10%。这能检查提取范围，无法保证所有调用都正确或行为完全等价。

验收用按题意做的机械提取作为通过样本。该样本只用于校验判分器，不随题目分发，也不作为官方答案。

### 19–20　为 Django 编写回归测试

采用 [SWT-Bench Verified](https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp) 的问题和编写测试要求。将补丁交付改为单个 `test_regression.py`。第 19 题提供 Django 的数据结构模块，第 20 题保留 `parse_duration` 和它依赖的三个正则表达式。两题均使用上游修复前后的独立源码副本。

[本地判分器](../scripts/dev_checks.py)检查被测源码未改动，两版收集到相同且非空的测试集合，旧版至少一个测试失败，修复版全部通过。跳过、收集异常或两版都通过均不得分。验收正例取自 Django 对应的上游测试补丁，适配了独立运行所需的导入和测试基类。

## 能从成绩判断什么

这批题能观察模型能否在现有代码里修复具体问题、维持受测行为、按要求提取函数，以及写出能复现缺陷的测试。5 道缺陷题来自 attrs，题目集中在 Python，不能据此推断其他语言上的表现。[当前作答协议](../scripts/pilot30.py)要求独立完成，无法观察模型是否会主动追问。上游检查也没有单独评估过度设计或多余改动。这些维度不另编题、不自行加分。

本地成绩仅用于相同版本、相同环境下的对照。上游排行榜使用的仓库范围、运行环境或交付方式可能不同。
