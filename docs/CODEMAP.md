# 薯大师代码地图

从用户的一句话找入口、改动边界和回归测试。[产品说明](../README.zh-CN.md#按任务选择) · [执行权限](../AGENTS.md) · [环境和验收](CONTRIBUTING.md#常规发布前检查) · [统计约定](CONTRIBUTING.md#统计约定)

在仓库根目录运行 `python -B -X utf8 -m unittest`，后接表格最后一列中的模块名，多个名字用空格隔开。例如检查分享版路径泄露，先跑 `python -B -X utf8 -m unittest tests.test_safe_export`。命令行入口列用于**定位代码**，实际扫描、移动文件或启动模型需匹配用户授权。

## 两个入口

箭头表示调用、读取或写出。静态体检和跑分共用卷型定义，但只有跑分路径会向模型提交任务。`doctor.py` 与 `run30.py` 返回的 `CHAT_RESULT` 供本机 AI 解读。离线体检页只生成提问文本。正式跑分或恢复前，`run30.py` 会做本机体检或按参数复用近期报告。

```mermaid
flowchart LR
    subgraph Local["本机"]
        D["doctor.py"] -->|停用与还原| O["optimize.py"]
        D -->|扫描与导出| H["health.py"]
        D -->|选取与对比| S["scan_history.py"]
        S -->|读取完成标志| A["health/"]
        H -->|发现目录| I["health_clients.py"]
        I -->|目录和清单过滤| J["skill_locations.py"]
        H -->|归纳证据| U["audit_rows.py"]
        H -->|生成建议| O
        O -->|条目与文案| Q["optimization_actions.py"]
        O -->|确认后移动| K["个人 Skill 目录"]
        H -->|读取| K
        H -->|读取| L["本地会话记录"]
        H -->|读写报告| A
        D -->|估算| P["papers.py"]
        R["run30.py"] -->|校验卷型| P
        R -->|核对和恢复| F["run_recovery.py"]
        R -->|作答| C["客户端适配器"]
        F -->|核对原始输入| W["trial_work.py"]
        C -->|重试前核对| W
        F -->|核对作答| T["trial_records.py"]
        R -->|判分| G["grade30.py"]
        R -->|汇总| B["report30.py"]
        G -->|复用与写入| X["grade_records.py"]
        B -->|核对成绩| X
        B -->|核对清单与用量| T
        B -->|渲染详情| E["results_page.py"]
        R -->|导出分享图| Z["share.py"]
        E -->|读取与激活统计| Y["report_values.py"]
        Z -->|读取与激活统计| Y
        G -->|写入检查结果| V["runs/"]
        B -->|读取成绩、写入报告| V
    end
    C -->|确认后请求| M["所选模型服务"]
```

- **发布边界**。[doctor.py](../doctor.py) 的 `verify` 通过 `_manifest_groups` 检查路径，`_release_files` 核对目录和文件。稀疏副本允许缺少 `source/` 和 `research/` 下的文件，已有文件仍检查摘要。[run30.py](../run30.py) 的 `verify_files` 要求完整清单并调用 `papers.validate`。两者都在进入实际任务前校验。
- **兼容边界**。`run30.py`、`pilot30.py`、`grade30.py`、`report30.py`、`advanced.py`、`bench.py`、`native.py` 和 `official.py` 延续历史协议与回传包的命名。不要据此判断题数。
- **文件和平台**。[local_io.py](../scripts/local_io.py) 通过 `atomic_csv` 统一比较结果、选题和配对表的临时写入与原子替换，还负责流式写报告、进程锁、长路径和只读 SQLite URI。[platform_utils.py](../scripts/platform_utils.py) 负责客户端定位、共享环境和字体。改导入关系时用 [test_architecture.py](../tests/test_architecture.py) 检查静态循环依赖和入口校验顺序。

## 体检与分享

| 用户问题 | 从入口到实现 | 数据和约束 | 专项测试 |
|---|---|---|---|
| 有 Skill 没被发现，或被重复计算 | `scan` → [health.py](../scripts/health.py) 的 `Audit.run` → [health_clients.py](../scripts/health_clients.py) 的 `discover` → [skill_locations.py](../scripts/skill_locations.py) 的 `personal_folders`、`manifest_files` 和 [health_desktop.py](../scripts/health_desktop.py) 的 `discover_desktop` | 相邻共享目录读取一次，保留各端来源。清单筛选无效时报错并隔离该条目。桌面声明不能证明当前启用 | `tests.test_discovery tests.test_desktop` |
| 日志存在，近期使用数却为空 | `Audit.run` 按 `codex → discover → other → summarize` 执行。事件归属见 [audit_metrics.py](../scripts/audit_metrics.py) 的 `attribute`，按读取端汇总见 [agent_metrics.py](../scripts/agent_metrics.py) 的 `client_metrics` | 读取事件、会话、不同条目分别计数。覆盖未知不填零 | `tests.test_agent_metrics tests.test_metrics tests.test_parsers` |
| 目录提醒显示哪个客户端，为什么证据不足 | `doctor.py scan --agent agy` → `report_agent` → [audit_score.py](../scripts/audit_score.py) 的 `_directory_info` 和 `_budget` | 也可选 `claude`、`codex`、`gemini`。省略时自动识别，无法确定则用中性标题并提示证据不足。只有 Codex 有预算实测 | `tests.test_audit_score tests.test_web` |
| 预算或重复项建议可疑 | [local_profile.py](../scripts/local_profile.py) 的 `profile` 和 `referenced_skills` → `Audit.summarize` → [audit_rows.py](../scripts/audit_rows.py) 的 `label_row`、`build_budget` → [optimize.py](../scripts/optimize.py) 的 `build_optimization_plan` 排序，[optimization_actions.py](../scripts/optimization_actions.py) 负责预览、文案和示例条数 | [overlap.py](../scripts/overlap.py) 的 `find_overlap_groups` 只提供线索。停用候选另查引用、文件状态和证据覆盖，估值不能当实际节省 | `tests.test_audit_contract tests.test_health tests.test_undo` |
| 报告缺条目，或界面发起了请求 | `scan_report` → [dashboard.py](../scripts/dashboard.py) 的 `build` → [report.html](../assets/report.html)。[report.js](../assets/report.js) 的 `headline` 提供“浏览全部清单”，`diagnostics` 绑定“历史覆盖”的展开与收起。清单和选卷分别见 `inventory.js`、`runner.js` | 先写离线页，最后发布 `health/<编号>/audit.json` 作为完成标志。页面不执行命令 | `tests.test_web tests.test_chat` |
| Codex 未列出的入口是否参与计分 | `Audit._inventory` → [codex_catalog.py](../scripts/codex_catalog.py) 的 `annotate_codex_catalog` → `audit_score._catalog_sections` | 仅扫描时读取同日清单来源、启用证据和 `agents/openai.yaml`。原始可见状态保留，`codex_catalog_exclusion` 只移除对应 Codex 配对。报告中 `scope_note` 解释范围，`problem_count` 独立显示实际问题数，`codex_catalog_note` 用于单条解释和复制建议 | `tests.test_discovery tests.test_audit_score tests.test_web tests.test_safe_export` |
| 静态体检分数、横幅和复制建议 | `dashboard.report_data` → [audit_score.py](../scripts/audit_score.py) 的 `score_audit` → [score.js](../assets/score.js) 和 [banner.html](../assets/banner.html) | 压缩行数据前按[评分标准 v0.5.1](static-scoring.md)算分。`sections` 中四项参与计分，`reminders` 中三项仅作提醒。两组均可展开查看结果、依据、建议和证据。两个复制入口共用 [inventory.js](../assets/inventory.js) 的 `optimizationPrompt`，每类问题一行，同一 Skill 在同类中去重、跨类保留，不含分数。横幅默认手绘划线，加 `?banner=1` 至 `?banner=5` 预览。选卷入口与侧栏由 `assets/report.html` 的 `data-benchmark` 统一控制，本机报告默认 `on`，分享版生成时设为 `off` | `tests.test_audit_score tests.test_architecture`、`method/audit_web.py` |
| 体检回复没有显示三项选择 | `doctor.py scan` → [web_report.py](../scripts/web_report.py) 的 `summary` → `CHAT_RESULT.closing_menu` | [Agent 协议](../AGENTS.md)第 1 节给出原文，第 1.5 节处理编号和自然语言。选择效果跑分只进入选题 | `tests.test_chat.ChatTests.test_conversation_scan` |
| 新旧体检颠倒或误报移除 | `diff` → [web_report.py](../scripts/web_report.py) 的 `diff` → [scan_history.py](../scripts/scan_history.py) 的 `compare_scans` 和 `diff_audits` | `resolve_scan` 按编号选取。自动对比和导出用 `completed_scans`，跑分复用用 `recent_report`。见[体检顺序](CONTRIBUTING.md#体检记录顺序) | `tests.test_health tests.test_chat tests.test_audit_contract tests.test_resume` |
| 分享版残留路径 | `export-safe` → `health.export_sanitized` → `sanitize_audit` → [audit_share.py](../scripts/audit_share.py) 的 `share_view` 与 `_ShareLabels` | 条目和同名引用共用编号，缺少路径时不建立关联。同一份脱敏数据交给 `local_io.write_records` 和 `dashboard.build`。同时检查 `audit-safe.json` 和 `index-safe.html` 的内嵌数据，原始报告不变 | `tests.test_safe_export tests.test_chat` |
| 停用中断，或还原会覆盖新安装 | `disable` / `restore` → `optimize.plan_disable` / `plan_restore` → 确认执行后才进入 `_apply` | 移动前写 `health/undo-log.json`，复核目录标识和目标冲突。中断后保留日志、原目录和备份，先预览 | `tests.test_undo tests.test_upgrade` |

**找具体客户端的漏读位置**

- Codex 从 [rollout_io.py](../scripts/rollout_io.py) 的 `iter_records` 进入 [health_codex.py](../scripts/health_codex.py) 和 [codex_receipts.py](../scripts/codex_receipts.py)。压缩日志的解释器探测和解码结果结构校验见 [rollout_runtime.py](../scripts/rollout_runtime.py)。核对 `tests.test_codex_receipts tests.test_rollout_compression tests.test_rollout_runtime`。
- Claude Code 与 Gemini CLI 见 [health_sessions.py](../scripts/health_sessions.py) 的 `collect_json_sessions`。Gemini 的 `gemini_session` 先处理替换、修订和撤回，再提取工具记录。Antigravity 的 CLI、桌面记录和数据库配对见 [health_agy.py](../scripts/health_agy.py) 的 `_TranscriptCalls`、`collect_antigravity` 与 [agy_storage.py](../scripts/agy_storage.py) 的 `_read_steps`、`_system_catalog`。核对 `tests.test_parsers tests.test_agy_history`。
- [scan_cache.py](../scripts/scan_cache.py) 在用户缓存目录保存解析结果。路径、大小、修改时间、文件身份和本地日期规则都会影响复用。变更解析语义时评估 `CACHE_VERSION` 和历史对比范围，跑 `tests.test_upgrade tests.test_agent_metrics`。

## 选卷、作答与判分

| 用户问题 | 从入口到实现 | 数据和约束 | 专项测试 |
|---|---|---|---|
| 按需求选题、来源与复测 | [题卡索引](../method/questions.json) → [question_bank.py](../scripts/question_bank.py) → `doctor._library` 的 `questions / compose / saved`。[web_report.paper_review](../scripts/web_report.py) 提供逐题编号、各领域总数和去重后的档位，核对题单时保留原顺序。[question_page.py](../scripts/question_page.py) 生成离线题库，[runner.js](../assets/runner.js) 复制选题偏好 | 自选卷使用 `saved-…` 或 `draft-…` 标识，`papers.read` 以公开题号和素材摘要复核快照。CLI 重复 `--skill`，经 `skill_choice` 解析、各端隔离，`trial_records.check_skill_arm` 核对名单。确认后才进入原有执行、恢复、报告链路 | `tests.test_question_bank tests.test_native tests.test_resume tests.test_web` |
| 页面和命令行的题数或费用不同 | `papers` → `web_report.papers_info`，页面从 [public_forms.py](../scripts/public_forms.py) 的 `selector` 取子集。二者共用 [papers.py](../scripts/papers.py) 的 `details` | 专业卷读 `frozen.json`，其他卷读 `forms/`。题数、预估、媒体和联网需求共用一次读取。`validate` 校验列长度、分档关系和合集。公开卷 `domains-all` 的题号与标签须和各领域依次拼接的结果一致 | `tests.test_papers tests.test_chat tests.test_upgrade` |
| 选中的 Skill 或模型不对 | `models` → [model_catalog.py](../scripts/model_catalog.py)。适配建议见 [skill_match.py](../scripts/skill_match.py)。`run30.probes` 和 `check_skill_arm` 用 [skill_choice.py](../scripts/skill_choice.py) 的 `resolve` 核对目标 | 预设不代表可用。定向任务关闭组为空、开启组只含目标，歧义或清单漂移须中止 | `tests.test_chat tests.test_resume` |
| 两组输入不一致或无法恢复 | [run30.py](../run30.py) 的 `prepare`、`stage_task` → [pilot30.py](../scripts/pilot30.py) 的 `setup` → [trial_work.py](../scripts/trial_work.py) 的 `prepare_work`、`input_snapshot` | `preflight/` 固定题面与输入。`check_inputs` 只检查未作答目录和重试输入，已完成的交付允许不同。恢复见下图 | `tests.test_resume tests.test_codex tests.test_dev_upstreams` |
| 读取、注入和客户端证据不符 | `run30.execute` → `trial` → 适配器 → [trial_records.py](../scripts/trial_records.py) 的 `checked_session`、`inventory_matches`、`inventory_verified`、`token_metrics` | 在 `runs/<编号>/` 内交叉核对 `runs/`、`evidence/`、`trace/` 和原配置。清单可见不等于发生读取 | `tests.test_codex tests.test_native tests.test_agy tests.test_resume` |
| 判分失败，或旧分数被错误复用 | [grade30.py](../scripts/grade30.py) 的 `grade` → `_grade` → [official.py](../scripts/official.py) 的 `verify`。[grade_records.py](../scripts/grade_records.py) 的 `case_results` 统一解析新旧 XML，`cached_grade` 和 `verified_cases` 再核对成绩和判分器 | 在交付副本上跑 pytest。表格见 `calc_sheets.py`。`domain_bridge.py` 与 `local_trials.py` 共用 `save_delivery`，区分整份交付和分项得分 | `tests.test_verifier tests.test_field tests.test_local_cards tests.test_domains` |
| 分差、通过率或耗时解释不对 | `run30.export_report` → [report30.py](../scripts/report30.py) 的 `build`、`_collect_pair`、`normalize`、`_summary` → [results_page.py](../scripts/results_page.py) 的 `render` | [report_values.py](../scripts/report_values.py) 校验成对题号与等权均分，`on_evidence` 按题合并 Skill 的别名、读取和激活。[check_details.py](../scripts/check_details.py) 解释变化，保留报错、跳过和正负抵消，不重判 | `tests.test_field tests.test_check_details tests.test_compare tests.test_web` |
| 进度不变、要求停止或找不到历史结果 | `status` / `stop` → `web_report.progress`，`history` → [run_history.py](../scripts/run_history.py) 的 `projects`、`scan`、`entry`。用 `answer_progress` 算进行中状态，用 `finished_progress` 读完整报告 | 两条路径都经 `entry` 核对选题、卷型和成绩。仅未完成任务会写入停止请求 `runs/.stop-<编号>` | `tests.test_chat tests.test_history` |
| 导出包内容或分享图不对 | `export_report` 调用 [share.py](../scripts/share.py) 的 `draw`，由 `_layout` 计算尺寸，`_Card` 绘图，打包后 `report30.local_review` 调用 [review.py](../scripts/review.py) | 本机逐题对照页不进回传包。[compare.py](../compare.py) 离线校验回传包。跑分报告与体检脱敏导出分开 | `tests.test_review_book tests.test_compare tests.test_web` |

**定位作答适配器**。Codex 的 `app-server` 清单见 [bench.py](../scripts/bench.py)，冻结与执行见 [advanced.py](../scripts/advanced.py)，会话核验见 [skill_evidence.py](../scripts/skill_evidence.py)。Claude Code、Gemini CLI 和 Antigravity 共用 [native.py](../scripts/native.py) 的 `Native._environment`、`_invoke` 和 `_run_info`。Claude 和 Gemini 的 `_ToolLog` 先按请求 ID 匹配后续回执，`tools` 再分别计入激活与读取。Claude 定向任务的初始化应答不写入日志，Gemini 调用前后都要核对清单。Antigravity 在 [antigravity.py](../scripts/antigravity.py) 分别核对探针自报、同名屏蔽与读取权限。

**定位题源**。公开软件工程题从 [上游索引](dev-upstreams.md) 查 `cards/`、`source/` 和 `scripts/dev_checks.py`。实验题索引由 [domain_page.py](../method/domain_page.py) 和 `assets/library.*` 生成，见[研究卷说明](../research/INTEGRATION.md)。两套题库单独验收。

## 中断恢复的检查顺序

箭头表示调用顺序和返回条件。下图用于定位代码。开发时以 `tests.test_resume` 的合成目录演练，不调用真实客户端。

```mermaid
sequenceDiagram
    participant U as 本机 AI
    participant R as run30.py
    participant F as run_recovery.py
    participant S as 原运行目录
    participant C as 模型客户端
    U->>R: 用户重新确认后按原参数请求恢复
    R->>S: 核对清单版本、配置与停止标记
    R->>F: check_resume
    F->>S: 核对试卷、预检快照、已完成作答和判分缓存
    alt 不兼容、已停止或普通恢复遇到残缺记录
        R-->>U: 拒绝恢复，保留现场，不进入探针
    else 初检通过
        R->>R: 核对客户端版本与运行环境
        opt 明确指定 retry-failed
            R->>F: isolate_failed_trials
            F->>S: 锁定待重试项，准备并校验整批输入
            F->>S: 归档原件并安装新输入，失败时逆序回退
            R->>F: 再次严格检查
        end
        R->>C: 每次探针前检查停止标记，核对两组清单
        alt 模型、配置或清单不一致
            R-->>U: 中止，不继续作答
        else 核对通过
            R->>S: 复用合格结果
            R->>C: 只对仍需作答的项发起请求
            R->>S: 判分并在配对完整后生成报告
        end
    end
```

普通恢复从 `_run → _resume_config` 进入 [run_recovery.py](../scripts/run_recovery.py) 的 `check_resume`，再执行 `probes → execute`。显式重试在进入探针前多执行 `isolate_failed_trials → check_resume`。用户停止时保留停止标记。发布清单摘要参与恢复校验，旧任务需匹配原项目版本，不能改写记录来强行续跑。
