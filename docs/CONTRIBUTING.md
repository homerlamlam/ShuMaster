# 薯大师维护与开发指南

面向仓库维护者、题库开发者与贡献者。普通用户请看 [README.md](../README.md)，AI 执行流程请看 [AGENTS.md](../AGENTS.md)。

## 1. 跨平台与 Git 配置建议

- 建议设置：
  ```bash
  git config core.autocrlf false
  git config core.quotepath false
  ```
  防止 Git 自动转换 CRLF 导致 `manifest.json` 校验失败，以及防止中文路径在终端中显示为八进制转义。
- 虚拟环境按 `env.txt` / `calculation.txt` 摘要缓存至仓库根目录 `.envs/`（已被 `.gitignore` 忽略）。

## 2. 架构与模块职责

| 位置 | 职责 |
|---|---|
| `doctor.py` | 校验发布文件（支持稀疏克隆）、静态体检、`diff`、`export-safe`、`models`、`papers`、`history`、`status`、`stop` |
| `scripts/platform_utils.py` | 跨平台 venv 路径、共享环境缓存、CJK 字体查找、UNC 路径判断 |
| `scripts/health_clients.py` | Codex / Claude Code / Gemini CLI / Antigravity 目录发现与日志解析（含 `--workspace` 项目级扫描） |
| `scripts/local_profile.py`、`scripts/overlap.py` | 分批读取 Skill 元数据，按精确 Jaccard 相似度归组并保留共同词和最高分 |
| `scripts/health.py` | Token 估算、可见性判断、预算与整理建议、脱敏导出及历史对比 |
| `scripts/local_io.py` | 同目录原子替换、按条写入报告、跨进程互斥和 Windows 文件占用重试 |
| `scripts/dashboard.py`、`assets/report.html` | 按页组装自包含报告。`assets/report.js` 负责概览，`inventory.js` 负责清单，`runner.js` 只生成选卷提问 |
| `scripts/web_report.py`、`scripts/run_history.py` | 供 AI 读取的结构化摘要、进度/剩余时间估算、跨项目历史发现 |
| `run30.py` | 串联校验、双探针、准备、作答、判分、导出；支持 `--retry-failed` 隔离残缺单题续跑 |
| `scripts/native.py`、`antigravity.py`、`advanced.py`、`bench.py` | 各原生客户端隔离与证据收集 |
| `scripts/pilot30.py`、`grade30.py`、`official.py`、`calc_sheets.py` | 任务准备、交付复制与 pytest/IronCalc 判分 |
| `scripts/report30.py`、`review.py`、`share.py`、`compare.py` | 汇总成绩、生成本机逐题明细与分享图、校验回传包 |
| `scripts/report_values.py`、`scripts/results_page.py` | 统一校验 XML 与成绩，复用分差、读取记录和分项口径，生成成绩页 |
| `method/domain_page.py`、`assets/library.*` | 生成两份可离线浏览的题库。修改模板、样式或逻辑后运行 `python -B -X utf8 method/domain_page.py` |

## 3. 离线验收与题库维护

### 常规发布前检查

```bash
git status --short
python -B -X utf8 -m unittest discover
git diff --cached --stat
python -B -X utf8 scripts/rebuild_manifest.py
git add -- manifest.json
git -c core.whitespace=cr-at-eol diff --cached --check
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
