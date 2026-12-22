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
| `scripts/health.py` | Token 估算（CJK 感知）、可见性与停用建议、预算账单、功能重叠组、只读 `cleanup_plan`、脱敏导出与历史对比 |
| `scripts/dashboard.py`、`assets/report.html` | 生成零网络、无弹窗、`default-src 'none'` CSP 的只读离线报告 |
| `scripts/web_report.py`、`scripts/run_history.py` | 供 AI 读取的结构化摘要、进度/剩余时间估算、跨项目历史发现 |
| `run30.py` | 串联校验、双探针、准备、作答、判分、导出；支持 `--retry-failed` 隔离残缺单题续跑 |
| `scripts/native.py`、`antigravity.py`、`advanced.py`、`bench.py` | 各原生客户端隔离与证据收集 |
| `scripts/pilot30.py`、`grade30.py`、`official.py`、`calc_sheets.py` | 任务准备、交付复制与 pytest/IronCalc 判分 |
| `scripts/report30.py`、`review.py`、`share.py`、`compare.py` | 跑分报告、逐题明细、跨平台一图流分享图、回传包校验比较 |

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

可选浏览器离线回归（无网络访问，双视口 390px / 1260px）：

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
