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
| `scripts/health_clients.py`、`scripts/health_codex.py`、`scripts/health_agy.py`、`scripts/health_common.py` | 16 种 Agent 目录发现（含 Codex/Claude/Antigravity 插件及 `--workspace` 项目级扫描）与四大客户端离线会话日志解析 |
| `scripts/scan_cache.py` | 按规范化路径、文件大小与 `mtime_ns` 驱动的增量扫描持久化缓存 |
| `scripts/local_profile.py`、`scripts/overlap.py` | 分批读取 Skill 元数据、零误报断链与质量诊断、精确 Jaccard 功能重叠归组 |
| `scripts/skill_match.py`、`scripts/optimize.py` | 零额度 Skill 题库适配度评估（高/中/低）、Token 节省量化方案及严格可逆的移出/还原执行器 |
| `scripts/health.py` | Token 估算、可见性判断、预算账单、脱敏导出及两次体检历史对比 |
| `scripts/local_io.py` | 同目录原子替换、按条流式写入报告、跨进程互斥锁和 Windows 文件占用重试 |
| `scripts/dashboard.py`、`scripts/public_forms.py`、`assets/report.html` | 组装零外联离线体检页（`assets/report.js` 概览、`inventory.js` 清单、`runner.js` 只读选卷提问生成器） |
| `scripts/web_report.py`、`scripts/model_catalog.py`、`scripts/run_history.py` | 供 AI 读取的结构化 `CHAT_RESULT` 摘要、模型目录探测、进度/剩余时间估算、跨项目历史发现 |
| `run30.py`、`scripts/papers.py`、`scripts/skill_choice.py` | 原生配对跑分总控（校验、双探针、准备、并发作答、判分、导出及 `--retry-failed` 单题隔离续跑）；`papers.py` 管理全卷白名单、标题、估时与媒体/联网依赖契约 |
| `scripts/advanced.py`、`scripts/bench.py`、`scripts/skill_evidence.py` | **Codex CLI** 专用：通过 `app-server` 冻结插件清单、隔离运行与会话级读取证据核验 |
| `scripts/native.py` | **Claude Code & Gemini CLI** 原生隔离运行器与流式 JSON 事件证据提取 |
| `scripts/antigravity.py` | **Antigravity CLI (`agy`)** 原生隔离运行器（双探针自报清单 + `.agents/skills` 同名屏蔽 + 目录级 `read_file` 权限控制） |
| `scripts/pilot30.py`、`scripts/grade30.py`、`scripts/official.py`、`scripts/calc_sheets.py` | 任务输入快照准备、交付物隔离拷贝及本地 pytest / IronCalc / 外部领域适配器（`domain_bridge.py` / `local_trials.py`）判分 |
| `scripts/report30.py`、`scripts/results_page.py`、`scripts/report_values.py` | 校验 XML 与配对成绩、生成离线对比报告 HTML（含零触发/短卷波动/天花板诊断提示）与 CSV |
| `scripts/review.py`、`scripts/share.py`、`compare.py` | 生成本机私有逐题对照页（不进回传包）、1080px 暖奶油一图流 `share.png` 及多回传包离线校验对比 |
| `method/domain_page.py`、`assets/library.*` | 生成离线可浏览的扩展题库索引页 |

## 3. 离线验收与题库维护

### 常规发布前检查

```bash
git status --short
python -B -X utf8 -m unittest discover
git diff --cached --stat
python -B -X utf8 scripts/rebuild_manifest.py
git add -- manifest.json
git diff --cached --check
python -B -X utf8 -c "import doctor, run30; doctor.verify(); run30.verify_files(); print('VERIFY_OK')"
```

可选浏览器离线回归使用合成报告，覆盖窄屏至桌面布局、键盘操作、剪贴板受限、清单筛选和导入导出。

```bash
python -B -X utf8 method/audit_web.py --channel msedge
```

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
