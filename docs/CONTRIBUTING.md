# 薯大师维护与开发指南

面向仓库维护者、题库开发者与贡献者。[用户功能](../README.zh-CN.md#按任务选择) · [AI 执行协议](../AGENTS.md) · [代码地图与专项测试](CODEMAP.md) · [统计约定](#统计约定)

## 1. 跨平台与 Git 配置建议

- 在仓库根目录使用 Python 3.11+。静态体检的基础功能只依赖标准库。开发和验收使用合成样本。无参执行 `doctor.py` 会扫描本机，`optimize` 和 `disable` 不指定已有体检时也会重新读取本机数据。
- [换行规则](../.gitattributes)默认使用 LF。`cards/`、`forms/`、`source/` 与 `frozen.json` 按原始字节保留，用于题面与素材校验。`forms/*.json` 的 `cr-at-eol` 让 Git 识别既有 CRLF，行尾多余空格仍会报错。不要批量转换换行。查看中文路径可用 `git -c core.quotepath=false status --short`。
- 真实跑分的隔离环境按 `env.txt` / `calculation.txt` 摘要缓存在 `.envs/`。单测优先使用已有开发环境。完整测试依赖以 [CI](../.github/workflows/ci.yml) 为准，含 NumPy、SciPy、Pillow、openpyxl、pytest 和 FFmpeg。缺依赖或系统权限时检查跳过原因，不能把跳过算作通过。

## 2. 架构与模块职责

从[代码地图](CODEMAP.md)按任务查入口、读写范围、关键函数和最短回归命令。图中保留静态体检与跑分的边界，并单独说明中断恢复顺序。

- 客户端适配器只采集可核对的事实，汇总层统一判定归属和统计口径。报告、对话和导出消费同一份结果。更改解析语义时检查缓存失效与旧数据兼容。
- 命令行负责参数和授权边界。把可独立测试的规则放在对应业务模块，外部调用和文件读写集中在适配器。避免让核心规则依赖页面或重复计算。按职责拆分，不按文件行数拆分。
- 修改公开参数、`CHAT_RESULT`、报告字段或试卷时，先找读取端与旧版样本。用行为测试保护兼容性。需要改变语义时明确版本、迁移影响和回退路径。
- `tests.test_architecture` 扫描根目录、`scripts/` 和 `method/` 的直接 Python 文件，包含函数内和条件分支中的显式导入，不解析动态生成的代码。发现循环依赖时沿异常列出的模块定位共享规则。`doctor.py` 必须先核验发布文件，再加载项目脚本。

### 文档怎么维护

| 变化 | 在哪里改 | 合并前核对 |
|---|---|---|
| 用户任务、参数、用量或限制 | [中文](../README.zh-CN.md)和[英文](../README.md) README | 使用相同的例子，核对真实参数和输出。卷型变动用 `python -B -X utf8 doctor.py papers` 查题数、作答数、探针、估算及依赖 |
| AI 行为、权限或反复出现的判断错误 | [AGENTS.md](../AGENTS.md)，必要时同步 [SKILL.md](../SKILL.md) | 后者只保留触发条件和关键约束。能用测试或 CI 检查的优先自动化 |
| 入口、跨模块调用、数据流或验证方式 | [代码地图](CODEMAP.md)和本指南 | 从一个真实问题沿链接找到符号和测试，跑专项，核对图中连线与失败分支 |
| 统计、题源或判分规则 | [统计约定](#统计约定)、[工程题索引](dev-upstreams.md)或对应题库说明 | 记录适用版本、来源、改编、限制和正反例。旧方案注明状态和替代入口，保留决策依据 |

每个主题保留一个主要维护位置，其他文档用相对链接。操作步骤写明前提、运行位置、预期结果和副作用。合并或归档前搜索引用，区分维护文档、历史材料、题面、第三方许可和生成物。`docs/superpowers/plans/` 记录当时的方案与验收，`research/` 收录研究卷及历史快照，不能据此自动扩题或执行旧命令。纯内部变更无须另写日报。

## 3. 离线验收与题库维护

### 常规发布前检查

先记录 `git status --short`、`git diff --stat` 和 `git diff --cached --stat`。修改前跑相关测试。修缺陷要看到同一用例因原问题失败、修复后通过，再验证相邻路径。记录原有失败、跳过和环境差异。

**清单只在发布内容变化时重建。** [重建脚本](../scripts/rebuild_manifest.py) 从 Git 索引选路径，再读取工作区字节。根目录的两份 README、AGENTS、SKILL、`tests/`、`docs/` 和 `.github/` 等不计入清单。`research/`、题面、素材、脚本和页面资源受校验。稀疏副本不能重建完整清单。

1. 在完整的独立副本核清原清单和目标差异。仅暂存审核过的路径，新增运行文件也要逐一纳入。不要在混有他人工作的主目录直接重建，或用批量暂存消除报错。
2. 执行 `python -B -X utf8 scripts/rebuild_manifest.py`。用 `git diff -- manifest.json` 对照本次文件，确保无意外增删或摘要变化。若正在准备发布，核对后单独暂存 `manifest.json`。旧跑分恢复会核对整份清单摘要，须保留原版本。
3. 在根目录执行以下离线检查。最后一条核对静态与完整发布清单以及卷型约束，成功时输出 `VERIFY_OK`。

```bash
python -B -X utf8 -m unittest discover -v
python -B -X utf8 -S -m unittest tests.test_audit_contract tests.test_discovery tests.test_parsers tests.test_metrics tests.test_audit_score tests.test_health tests.test_upgrade tests.test_agent_metrics tests.test_rollout_compression tests.test_desktop tests.test_agy_history tests.test_codex_receipts tests.test_rollout_runtime tests.test_undo tests.test_safe_export tests.test_check_details
git diff --check
git diff --cached --check
python -B -X utf8 -c "import doctor, run30; doctor.verify(); run30.verify_files(); print('VERIFY_OK')"
```

报告或界面变化时，用已安装 Playwright 的 Python 跑 `python -B -X utf8 method/audit_web.py --channel msedge`，也可选 `chrome`。脚本在临时目录生成合成报告，覆盖窄屏、桌面、键盘、剪贴板受限、历史覆盖、预算告警、清单筛选及导出。CI 在 Ubuntu 与 Python 3.12 下使用 Chrome。

做等价重构前，用同一组合成输入保存旧结果。统计逻辑逐字段对照，注意区分未知值和零。导出逻辑核对 CSV 表头、JSON 字段、HTML、分享图尺寸和可见内容。同一机器、字体和图像库可做像素比对。单独记录有意修复的异常输入。核对测试名称，避免套件少跑用例。改动的 Python 文件按 [Ruff 配置](../pyproject.toml)运行 `ruff check <文件路径…>`。

交接时区分原有、本次和并行差异，列出实际运行的命令、失败与跳过、尚未验证的风险。未处理的技术债保留问题位置、影响和复查条件，优先沿用现有跟踪记录。

### 公开题库和本地试卷

- [题卡索引](../method/questions.json) 的键须与全部核心卷 `chosen` 的并集相等。每题核对 `cards/<题号>.md` 中的实际输入、交付和适配，维护标题、领域代码、专项、能力标签和简介。`source` 包含来源名、上游题号或样本标识和链接。既有自制题指向本地题卡，新增题仍须遵守上游要求。不要把同一任务在不同固定卷中的重复出现计为新题。
- Agent 给出按相关度排序的题号。默认轻量取不同专项代表数平方根向上取整，最多五题。中等每专项一题，只有一个专项时取题量平方根向上取整。完全使用全部匹配题。用户编辑后按最终列表冻结。用量按原估算模型计算，试卷等权且只在同题同口径下比较。
- `runs/.papers/` 属于本地数据。快照绑定有序题号、标题、来源及发布清单中题面与素材摘要，按内容编号，校验失败时不接受替代题。执行和恢复另核对整份发布清单、目标 Skill 和客户端配置。同组内多项 Skill 可能只使用其中部分，读取证据按题去重。开关分差只能解释整组效果。
- 用 `python -B -X utf8 -m unittest tests.test_question_bank tests.test_papers tests.test_native tests.test_resume tests.test_web` 核对。用合成报告检查任务、领域、单项、复测、固定卷五种入口及题面来源、复制回退和窄屏布局。

### 新增或修改公开工程题

按[题库维护要求](../AGENTS.md#题库维护)核查来源和授权。题源记录在 [method/dev_upstreams.json](../method/dev_upstreams.json)，题面、输入和判分分别见 `cards/<题号>.md`、`source/<题号>/environment/` 和 `source/<题号>/verifier/`。核对 `forms/dev.json` 与 `forms/domains-all.json` 的顺序与标签。运行 `python -B -X utf8 -m unittest tests.test_dev_upstreams tests.test_papers` 复核题源、输入与卷型关系。另在干净副本复核原始交付、正确交付、空交付和关键错误，区分环境错误与交付失败。计分范围见[工程题索引](dev-upstreams.md)。

### 体检记录顺序

未指定编号时，`diff` 比较最近两份已完成的体检，`export-safe` 选择最近一份。自动编号先按开始时间排序。同一秒内用完成标志 `audit.json` 的修改时间排序，仍相同才按编号稳定排序。手动复制或恢复文件可能改变时间，不能据此确定先后时，用 `diff --old <旧编号> --new <新编号>` 或 `export-safe --id <编号>` 指定目标。分享前核对命令返回的编号。

`optimize`、`disable` 和 `export-safe` 的 `--scan` 是 `--id` 的别名。显式空值、冲突或找不到的编号会报错。目录链接和联接点不作为独立报告。跑分的 `--recent-audit` 只复用最近 300 秒内发布且仍有 `index.html` 的记录，按完成时间选择。`restore` 的 `--id` 指还原日志里的操作编号，可与 `--last`、`--all` 三选一。省略范围表示全部待还原项。

### 恢复与重试

在合成目录跑 `python -B -X utf8 -m unittest tests.test_architecture tests.test_resume tests.test_codex tests.test_agy tests.test_native tests.test_verifier tests.test_history`。确认已完成的作答保留，未作答输入须和 `preflight` 一致。当前记录需有对应客户端的核验字段、唯一会话及可核对的逐轮用量。

首次判分与缓存复用都核对 XML 检查项名称、唯一性和有效结果。首次判分还核对 pytest 退出码，读取缓存时再核对判分规则和判分器摘要。残留 XML 不能证明本次判分成功。`grade30` 先归档不完整的检查目录，再对交付副本判分。单独调用 `official.verify` 时使用新的输出目录。

显式重试按题加锁，整批输入核验成功后才移动原件。移动期间捕获异常或收到停止标记时，程序会按相反顺序尝试回退。两个 Codex 探针均通过且配置匹配后才逐份写入记录。单文件替换不能保证断电或强制退出后整批一致，遇到中断要保留运行目录和 `rejected/`。已发出的请求仍可能计费。

### 逐项复核

- 跑分完成及 `doctor.py status --id <编号>` 的 `check_changes` 按题目分差绝对值取最多 3 题。每题保留变化总数和前 3 项，`mean_contribution` 用本题未舍入分差除以整卷题数。开关两组共同跳过的检查不计分，单边跳过计入分母。报错需复核交付物和判分环境。没有明细不足以说明两份交付一致。
- 历史查询只读已有结果。缺少逐项记录或两组条件不一致时不推断，质量分和独立奖励也不按检查数解释。新报告仅从并行检索题的两项加速检查失败断言中提取显示倍率和门槛，保存在 `speed_checks`。不把原始异常、日志或命令写入明细，不根据舍入后的数字改判。

### 视频与实战题离线验收

- 视频题：`python -B -X utf8 method/audit_video.py`（需要已安装 `env.txt` 的 Python 及 FFmpeg/ffprobe）。
- 实战题：`python -B -X utf8 method/audit_field.py`；修改题面/素材/判分后运行 `python -B -X utf8 scripts/field_bundle.py` 更新摘要。
- 更新视频生成素材：仅在独立开发副本执行 `python -B -X utf8 method/video_bank.py --build`。

### 离线筛选表格题（维护者）

自行准备 [SpreadsheetBench 固定快照](https://huggingface.co/datasets/KAKA22/SpreadsheetBench/tree/ab0b742b0fc95b946f212d80ac7771b5531272e4) 后：

```bash
python -B -X utf8 method/audit_sheet_candidates.py path/to/spreadsheetbench_912_v0.1.tar.gz path/to/spreadsheetbench_verified_400.tar.gz --output screening.json
```

### 复核专业卷的选题

在安装了 NumPy 的独立副本运行。用冻结的候选池重算 30 题的选择，核对与 `frozen.json` 一致后写入 `report/selection.csv`。已有同名文件会被覆盖。此步骤不运行模型或重新判分。

```bash
python -B -X utf8 scripts/replay30.py . method/banks.json
```

### 回传包离线比较

使用经授权的两个回传包，核对判分版本再比较。在独立目录运行，避免覆盖已有的 `comparison.csv`。

```bash
python -B -X utf8 compare.py first-return.zip second-return.zip
```

## 统计约定

- 本机静态体检采用[四项评分标准 v0.5.1](static-scoring.md)。文件与引用占 35 分，整体清单覆盖占 30 分，近期清单覆盖占 20 分，名称区分占 15 分。近 30 天的同端读取与当日清单配对，反复读取只计一次。分项四舍五入到一位小数后相加，未评项目从可评满分移除，其余权重保持不变。目录状态、文档篇幅和 90 天记录覆盖仅作提醒。评分不会改变停用观察名单、配对跑分或原始体检数据。比较总分前先核对版本、范围和可评满分。
- Codex 的清单例外在扫描时根据当日来源、启用证据和显式调用策略判断。保留 `visibility_by_client` 的原始事实，`codex_catalog_exclusion` 仅影响未匹配的 Codex 整体与近期配对。混合来源或仅有远程缓存不能证明本地来源已被排除。已列出、未识别的原因和其他客户端照常核对。清单项全部排除时未评。历史报告不得借用今天的磁盘状态。异常数量独立于四舍五入，清单例外不进入待修复的未匹配名单。
- `doctor.py scan --agent agy` 指定 Antigravity，另支持 `claude`、`codex`、`gemini`。省略时自动识别当前客户端，无法确定时目录提醒显示“证据不足”。目录提醒只使用本端当日的超限和简介证据。目前仅 Codex 有预算实测。其他端缺失的字段保留未知，不能套用 Codex 数值，也不能用清单条数或读取次数推算预算。

- 停用与还原共用本地进程锁。每次移动前原子写入含目录标识的记录，再核对路径并在同一文件系统内重命名。进程中断后，预览根据原位和备份处的目录标识推断移动是否完成，保留无法确认的条目供人工核对。旧版记录没有目录标识，首次还原前仍应人工核对。不要丢弃损坏的记录或直接覆盖冲突目录。进程锁仅协调共用同一份记录的薯大师实例，不能阻止第三方软件改写目录或保证断电后的磁盘状态。

- `agent_metrics` 按读取端统计。entries 按适用的发现来源计算。配置启用、禁用和条件声明会重叠。listed 只认会话清单，缺快照为 null。recent 是近 30 个本地自然日内有证据的不同条目数，recent_reads 是事件数，recent_sessions 按端与会话去重。没有日志适配或无可用记录时使用 null。每行的 recent 仍为会话数，recent_reads_by_client 只保留按端计数。共享条目不能直接把各端数量相加。
- recent_external 是读取端明确读取其他来源文件的不同条目数，已包含在该端近期数内。recent_unmapped_reads 是成功回执指向主清单之外的读取次数，不进入主清单计数。Antigravity 的 surfaces 分开报告 CLI 与桌面，sources 中 catalog_rows 是原始快照路径数，matched_entries 是匹配到的条目数，顶层 catalog_rows 是归一后的匹配并集。catalog_chars 仅为清单块正文长度，不能推断预算。
- Codex 的 .jsonl.zst 和 .jsonl.zstd 使用 Python 3.14 标准库或已有的 backports.zstd 流式读取。当前解释器没有解码器且发现压缩日志时，仅在常见安装位置查找 Python，包括 Windows 用户及系统目录、macOS Framework 和 Homebrew、Linux 系统目录、uv 及 POSIX 的 pyenv。用隔离模式压缩并回读测试数据，成功后在本机分批解析未缓存的压缩文件。只通过管道传递文件名和提取的元数据，明文与报告仍由原进程处理。不会执行项目中的 Python、调用安装器或遍历任意 PATH。doctor.py env 的 codex_compression.mode 标明 current、helper 或 unavailable。辅助版本记入 history.codex_compression.compressed_python。未找到解码器或子进程失败时保留其余结果，compressed_unavailable 标出缺口。损坏或未知格式另记 compressed_unreadable。分页按 thread 和 history_base 区分，调用事件跨副本去重。JS 包装器同时校验请求路径与实际文档开头的摘要，内容变化或多目标无法消歧时保留线索。不要从日志路径打开文件或保存回执正文。
- Claude Desktop 的启用清单和 VS Code 的本地 chatSkills 只提供候选。VS Code 读取默认配置及匹配的单文件夹工作区显式开关，不能据此断言远程实例、自定义配置和多根工作区的生效状态。Cursor 仅残留空目录时列入 environment_traces。历史格式和目录布局可能随客户端版本改变。

- schema 2 的 resolved_files 按解析后的文件路径去重。entries 在此基础上只合并 Antigravity CLI 和桌面端内置目录中同名、同文档且无其他文件和已识别跨目录引用的镜像。大小写不同的 POSIX 路径须经文件系统确认指向同一文件才能匹配。unique_names 统计目录名或单文件名，unique_declared_names 优先声明名。共享来源不等于任一端已启用。多版本插件按配置和候选缓存发现，修改时间无法证明当前运行版本。
- listed 是至少一端清单匹配的条目数。visibility_by_client 保留各端状态。仅名称可能源于默认策略。overflow_confirmed 依据会话预算告警，只报告有证据的数量。没有客户端总用量时不计算百分比。token_savings.known 为 false 时 total 仅为兼容旧字段的占位数。
- entries = used + leads + no_trace + usage_unknown。recent 是 used 的子集，计最近 30 个本地自然日有成功证据的条目。行内 recent 按客户端和会话去重，reads 是成功读取、显式激活或注入的事件数。无时间证据不进入近期，未来时间只作线索。覆盖缺口见 history.coverage、unsupported、unresolved_events。无法判断是否真正遵循 Skill。
- 本地时区设置与解析版本进入缓存校验。扫描根、工作区、项目根列表 scope.project_roots、时区或统计版本变化时暂停增减对比。任一次目录发现有错误时，检查 history.discovery_errors，避免把漏扫当成删除。补录的旧使用记录单列为 newly_observed。分享版移除 scope 和会话 cwd。
- 旧版报告缺少证据时不沿用节省估算和操作命令。移动重复项前重新核对文件内容与启用状态，排除 Roo 模式专用目录。同名目标有歧义时不生成跑分参数。
- 90 天只是复核门槛。仅对单一 Codex 范围、有当日可见证据、日志观察跨度足够且近 90 天相邻观察间隔不超过 7 天、无错误和未归属事件的情形提供观察建议。7 天是保守的样本密度门槛，不能证明日志完整。共享、项目、系统和非独立目录不自动移出。文档一致不能证明依赖相同。
- 跑分按题等权，差值为开启减关闭。正式作答总量不含探针和失败重试。读取文件、激活和二者并集分别看，旧记录不强拆。兼容性验收以固定客户端版本的实际样本为准。
- `status` 和 `history` 共用完成条件。卷型标识须一致，各题有成对的作答且均分相符。旧报告未存选题时仍核对双组和题号唯一性，缺少逐题分数时允许只核对汇总。显式选题列表损坏时保留进行中线索，不累计无法归属的作答和用量。完成后优先读 `summary.with_grading`，缺少时读 `summary.wall`。并发作答时逐题耗时之和不能代表实际经过时间。
- Antigravity 旧库没有步骤编号时，独立的读取路径只算线索。无法解码的路径或清单单独记错，保留其余有效线索。旧版解析失败的整库记录没有写入缓存，无需为此清空历史缓存。
- 解析版本 7 会重新核对 Antigravity 中被改写的工具调用。目标被替换后，即使改回原路径也需要新的成功回执。升级后的首次体检重建缓存，旧缓存保留。不同解析版本的体检不推断条目增减。
