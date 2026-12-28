# 薯大师维护与开发指南

面向仓库维护者、题库开发者与贡献者。普通用户请看 [README.md](../README.md)，AI 执行流程请看 [AGENTS.md](../AGENTS.md)。

## 1. 跨平台与 Git 配置建议

- 全仓文本源码与配置已在 `.gitattributes` 统一为 LF（`* text=auto eol=lf`）。建议同时设置：
  ```bash
  git config core.quotepath false
  ```
  防止中文路径在终端中显示为八进制转义。
- 评测用隔离虚拟环境按 `env.txt` / `calculation.txt` 摘要缓存至仓库根目录 `.envs/`（已被 `.gitignore` 忽略）。

## 2. 架构与模块职责

> 注：`run30.py`、`pilot30.py`、`grade30.py`、`report30.py`、`advanced.py`、`bench.py`、`native.py`、`official.py` 等文件名为保持历史回传包与协议兼容而保留，实际职责以本表为准。

| 位置 | 职责 |
|---|---|
| `doctor.py` | 校验核心发布文件（支持稀疏克隆）、静态体检（`scan`）、环境自检（`env`）、量化瘦身与可逆停用还原（`optimize` / `disable` / `restore`）、对比（`diff`）、脱敏（`export-safe`）、`models`、`papers`、`history`、`status`、`stop` |
| `scripts/platform_utils.py` | 跨平台 CLI 二进制定位（含编辑器扩展内置 Codex）、共享 `.envs/` 路径、CJK 字体查找、UNC 路径判断 |
| `scripts/health_clients.py`、`scripts/health_desktop.py`、`scripts/agent_metrics.py` | 常见 Agent 目录、Claude Desktop 清单和 VS Code 扩展声明发现，按来源与读取端分别汇总 |
| `scripts/health_codex.py`、`scripts/codex_receipts.py`、`scripts/rollout_io.py`、`scripts/health_agy.py`、`scripts/agy_storage.py`、`scripts/health_sessions.py` | Codex、Antigravity、Claude Code 与 Gemini CLI 的本地会话适配，保留格式不支持、读取错误和无法归属的计数 |
| `scripts/scan_cache.py` | 按规范化路径、文件大小与 `mtime_ns` 驱动的增量扫描持久化缓存 |
| `scripts/local_profile.py`、`scripts/overlap.py` | 分批读取 Skill 元数据、启发式引用与质量诊断、精确 Jaccard 功能重叠归组 |
| `scripts/skill_match.py`、`scripts/optimize.py` | 零额度 Skill 题库适配度评估（高/中/低）、优化候选核对及严格可逆的移出/还原执行器 |
| `scripts/health.py` | Token 估算、可见性判断、预算账单、脱敏导出及两次体检历史对比 |
| `scripts/audit_share.py` | 生成分享页与分享 JSON 共用的字段子集。用同一份报告内的编号关联同名条目，保留来源与计数，不携带原始路径、文件摘要、备注、指令或告警原文 |
| `scripts/local_io.py` | 同目录原子替换、按条流式写入报告、跨进程互斥锁和 Windows 文件占用重试 |
| `scripts/dashboard.py`、`scripts/public_forms.py`、`assets/report.html` | 组装零外联离线体检页（`assets/report.js` 概览、`inventory.js` 清单、`runner.js` 只读选卷提问生成器） |
| `scripts/web_report.py`、`scripts/model_catalog.py`、`scripts/run_history.py` | 供 AI 读取的结构化 `CHAT_RESULT` 摘要、模型目录探测、进度/剩余时间估算、跨项目历史发现 |
| `run30.py`、`scripts/papers.py`、`scripts/skill_choice.py` | 原生配对跑分总控（校验、双探针、准备、并发作答、判分、导出及 `--retry-failed` 单题隔离续跑）；`papers.py` 管理全卷白名单、标题、估时与媒体/联网依赖契约 |
| `scripts/advanced.py`、`scripts/bench.py`、`scripts/skill_evidence.py` | **Codex CLI** 专用：通过 `app-server` 冻结插件清单、隔离运行与会话级读取证据核验 |
| `scripts/native.py` | **Claude Code & Gemini CLI** 原生隔离运行器与流式 JSON 事件证据提取 |
| `scripts/antigravity.py` | **Antigravity CLI (`agy`)** 原生隔离运行器（双探针自报清单 + `.agents/skills` 同名屏蔽 + 目录级 `read_file` 权限控制） |
| `scripts/pilot30.py`、`scripts/grade30.py`、`scripts/official.py`、`scripts/calc_sheets.py` | 任务输入快照准备、交付物隔离拷贝及本地 pytest / IronCalc / 外部领域适配器（`domain_bridge.py` / `local_trials.py`）判分 |
| `scripts/report30.py`、`scripts/results_page.py`、`scripts/report_values.py` | 校验 XML 与配对成绩、生成离线对比报告 HTML（含零触发/短卷波动/天花板诊断提示）与 CSV |
| `scripts/check_details.py` | 用两组已核对的检查 ID 和状态解释通过率变化。保留报错、跳过和正负抵消，不重新判分 |
| `scripts/review.py`、`scripts/share.py`、`compare.py` | 生成本机私有逐题对照页（不进回传包）、1080px 宽的一图流 `share.png` 及多回传包离线校验对比 |
| `method/domain_page.py`、`assets/library.*` | 生成离线可浏览的扩展题库索引页 |

## 3. 离线验收与题库维护

### 常规发布前检查

```bash
git status --short
git diff --cached --stat
python -B -X utf8 scripts/rebuild_manifest.py
git diff -- manifest.json
git add -- manifest.json
python -B -X utf8 -m unittest discover
python -B -X utf8 -S -m unittest tests.test_audit_contract tests.test_discovery tests.test_parsers tests.test_metrics tests.test_health tests.test_upgrade tests.test_agent_metrics tests.test_rollout_compression tests.test_desktop tests.test_agy_history tests.test_codex_receipts tests.test_rollout_runtime tests.test_undo tests.test_safe_export tests.test_check_details
git diff --cached --check
python -B -X utf8 -c "import doctor, run30; doctor.verify(); run30.verify_files(); print('VERIFY_OK')"
```

浏览器离线回归使用合成报告，覆盖窄屏至桌面布局、键盘操作、剪贴板受限、历史覆盖、预算告警、清单筛选和导入导出。CI 在 Ubuntu 和 Python 3.12 下用 Chrome 运行。本地安装 Playwright 后可指定已安装的 Chrome 或 Edge。

```bash
python -B -X utf8 method/audit_web.py --channel msedge
```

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

### 复算完整卷

```bash
python -B -X utf8 scripts/replay30.py . method/banks.json
```

### 回传包离线比较

```bash
python -B -X utf8 compare.py first-return.zip second-return.zip
```

## 统计约定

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
