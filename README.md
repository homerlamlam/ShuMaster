<p align="right">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="./assets/readme/hero.gif" width="100%" alt="ShuMaster: zero-server, 100% local AI Skill static auditor and paired ON/OFF benchmark tool (static fallback: assets/readme/hero.png)">
</p>

Which Skills show signs of recent use? ShuMaster checks local records. To see how Skills affect your work, compare results on the same tasks with the same model, with Skills on and off.

## Run a local audit

Send this line to an agent that can run commands on your computer, such as Codex or Claude Code.

```text
https://github.com/homerlamlam/ShuMaster Please run a static Skill audit on my machine.
```

The scanner writes reports and cache files locally. It needs no API key, makes no model calls, uploads no sessions and leaves your Skills untouched. The default sparse clone is about 1–2 MB.

**Paired benchmarks consume model credits.** Before starting, your agent will ask you to confirm the model, reasoning effort, task suite, estimated usage and local execution risks.

<details>
<summary>Which clients are covered, and what counts as evidence of use?</summary>

**Coverage.** We check common locations for 16 ecosystems, plus Claude Desktop configurations and VS Code extension declarations. For compressed Codex logs, the scanner tries the current Python first, then checks installed interpreters for working Zstandard support. It never downloads a runtime. `doctor.py env` shows the selected version. Unreadable archives are reported. History adapters cover selected formats for Codex, Claude Code, Gemini CLI and Antigravity. Only Codex and Antigravity have catalog readers. Only Codex reports budget evidence. A discovered file may be disabled. The 30-day window uses local calendar days. Unsupported or missing history is distinct from a scanned history with no matches. Name-only entries still count as listed. Codex host usage, the shared allowance and hypothetical full-description estimates are separate quantities. Do not infer utilization or savings by combining them.

</details>

<p align="center">
  <img src="./assets/readme/section-proof.svg" width="100%" alt="01 Real Outputs · Audit Before Running (Offline HTML · Zero Server)">
</p>

<p align="center">
  <img src="./assets/readme/showcase.webp" width="100%" alt="ShuMaster offline output preview: static audit report on the left, paired ON/OFF benchmark report top right, and generated share card bottom right">
</p>

> Screens above are rendered by ShuMaster's built-in offline engines using **synthetic demo data** (report UI is currently in Simplified Chinese; zero real user paths or private runs).

| Capability | Token Cost | Platforms | What It Does |
|---|---:|---|---|
| **Static Audit** (`doctor.py`) | 0 | Windows / macOS / Linux | Inventories personal, project (`--workspace`), plugin, and built-in Skills across 16 agent ecosystems plus Claude Desktop configurations and VS Code extension declarations. Tracks 30-day usage traces (incl. Antigravity CLI & Desktop), catalog evidence, heuristic linting, overlaps, and incremental cache |
| **Optimize & Undo** (`doctor.py optimize / disable / restore`) | 0 | Windows / macOS / Linux | Prioritizes review candidates and describes measurement limits; `disable`/`restore` default to dry-run and move folders reversibly only with `--apply` (never deletes) |
| **Environment Check** (`doctor.py env`) | 0 | Windows / macOS / Linux | Checks OS, Python, detected agents, tools, and benchmark readiness |
| **Audit Diff** (`doctor.py diff`) | 0 | Windows / macOS / Linux | Compares two scans after cleanup or two weeks later: added/removed Skills, token delta, recovered descriptions, and whether watched items were used |
| **Redacted Share** (`doctor.py export-safe`) | 0 | Windows / macOS / Linux | Replaces paths with report-local entry numbers in `index-safe.html` and `audit-safe.json`. Omits descriptions, personal notes, raw warnings and local instructions |
| **Paired Benchmark** (`run30.py`) | Model usage | Native CLIs (Codex / Claude Code / Gemini CLI / Antigravity) | Runs the same model twice per task (Skills ON vs OFF) and compares objective deliverables, runtime, and tokens; includes scaled estimates for all core forms, Skill fitness matching, shared `.envs/` cache, and `--retry-failed` single-task isolated resume |

<p align="center">
  <img src="./assets/readme/section-start.svg" width="100%" alt="02 Three Steps to Start (One Prompt · 0 Credits)">
</p>

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="ShuMaster four-step workflow: 01 Prompt Local AI, 02 Static Audit, 03 Paired Benchmark, 04 Offline Report">
</p>

1. **Send the repo link to your local AI** (Codex, Claude Code, Gemini CLI, Antigravity, etc.):
   - Prompt: `https://github.com/homerlamlam/ShuMaster Please run a static Skill audit on my machine.`
   - For static audits only, the agent uses a lightweight sparse clone (~1–2 MB), skipping the 126 MB benchmark asset set.
2. **Review your offline report**:
   - The agent shares up to 3 top findings in chat first, then links the read-only local `health/<scan-id>/index.html` report.
   - To share safely with others, ask it to export a redacted report (`doctor.py export-safe`).
3. **(Optional) Measure real task impact**:
   - Say: *"I often work with spreadsheets / video / code. Suggest a benchmark suite and tell me the task count and estimated usage first—do not start running yet."*
   - Paired runs begin only after you confirm model, effort, task count, usage estimate, and local code execution risk.
   - Open the per-task results and search for a check or expand a row to compare passes, failures, errors and skips. Details appear for pass-rate scores with matching records from both arms. In the original installation, `doctor.py status --id <run-id>` can summarize changes from existing records without rerunning the suite.
   - On a two-task suite, a drop from 100 to 80 on one task and a tie on the other lower the mean by 10 points. The indexing speedup compares serial and parallel code within one arm. It cannot tell you how much a particular Skill changed performance.

<p align="center">
  <img src="./assets/readme/section-papers.svg" width="100%" alt="03 Core Suites & Safety Boundaries (Confirm First · Clear Risks)">
</p>

| Suite | CLI Flag | Tasks × Arms | Serial Est. Time | Median Total Tokens | FFmpeg Required |
|---|---|---:|---:|---:|---|
| Quick Screen | `screen` | 3 × 2 | 9 min | 1.06M | No |
| Quick Run | `quick` | 23 × 2 | 68 min | 8.22M | Yes (silence removal) |
| Full Reference | `pro` | 30 × 2 | 100 min | 11.72M | Yes (incl. 2 live-data tasks) |
| Public 8-Domain Suites | `sci` / `med` / `sec` / `ind` / `fin` / `off` / `dev` / `mat` / `domains-all` | 6–29 / 115 × 2 | ~19–357 min* | ~2.16M–41.4M* | `med` & `domains-all` only (`fin` & `domains-all` incl. 2 live-data tasks) |
| Deliverable Topic Suites | `sheets` / `office` / `code` / `finance` / `science` / `design` / `energy` / `operations` | 2–5 × 2 | ~6–16 min* | ~0.72M–1.80M* | No (`finance` incl. 2 live-data tasks) |
| Video Editing Tiers | `video-screen` / `video-quick` / `video-pro` / `video-all` | 3 / 10 / 20 / 35 × 2 | ~9–109 min* | ~1.08M–12.6M* | Yes |
| Legacy 64-Task Bank | `all` | 64 × 2 | ~198 min* | ~23.04M* | Yes (incl. 2 live-data tasks) |

> Empirical estimates (`screen`/`quick`/`pro`) come from four historical Astra rounds; values marked `*` are scaled from historical per-task medians (including cached tokens; excluding setup, dual probes, and grading). Suites with 2 live-data supply/demand tasks automatically include an offline-only comparison sub-score. Each suite is equal-weight scored (0–100) independently and never mixed across suites. Run `doctor.py papers` for the complete list.

### Privacy & Safety Commitments

- Static audits only read known Skill directories and session logs—they **never modify or delete** any Skill, and never execute commands found inside logs.
- Paired benchmarks execute model-generated Python code directly in local temporary directories **without container isolation**; do not run in environments containing sensitive secrets.
- Disable and restore default to a preview. Confirmed moves are recorded in `health/undo-log.json` before renaming the folder. After an interruption, keep this log and preview `doctor.py restore`. If a new installation occupies the original location, review both copies. ShuMaster skips the conflict.
- Regenerate old exports with the updated `doctor.py export-safe` before sharing. Review the Skill and plugin names, activity dates and counts that remain visible. This command covers static audits only. Keep the original reports and per-task benchmark reviews local.

### Documentation

*(Agent protocol, contributor docs, and research pages are currently in Chinese.)*

- Agent execution protocol: [AGENTS.md](AGENTS.md) · Standard Skill entry: [SKILL.md](SKILL.md)
- Maintenance, task verification & contributing: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)
- Eight-domain integration (experimental, expansion paused): [research/INTEGRATION.md](research/INTEGRATION.md) · [68-item coverage](research/progress.csv) · [offline browser](research/domains.html)

<p align="center">
  <a href="https://github.com/oil-oil/beautify-github-readme"><img src="./assets/readme/made-with-beautify.svg" width="300" alt="README made with beautify-github-readme"></a>
</p>

### Credits & License

Code is licensed under [Apache 2.0](LICENSE). Manifest parsing and selected templates follow [SkillBench License](docs/licenses/SkillBench-LICENSE). Aside from custom video tasks, benchmark tasks and grading assets come from [BenchFlow SkillsBench](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668) ([upstream license](docs/licenses/SkillsBench-LICENSE)). Scores are for local comparison only and are not an official leaderboard.

[Third-party benchmark sources and licenses](docs/licenses/THIRD_PARTY_LICENSES.md)
