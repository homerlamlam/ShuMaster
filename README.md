<p align="right">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="./assets/readme/hero.gif" width="100%" alt="ShuMaster: zero-server, 100% local AI Skill static auditor and paired ON/OFF benchmark tool (static fallback: assets/readme/hero.png)">
</p>

Which Skills show signs of recent use? ShuMaster checks local files, catalogs and activity records. To see how Skills affect your work, compare deliverables, time and token use on the same tasks with the same model, with Skills on and off.

## Run a local audit

Send this line to an agent that can run commands on your computer, such as Codex or Claude Code.

```text
https://github.com/homerlamlam/ShuMaster Please run a static Skill audit on my machine.
```

The scanner writes reports and cache files locally. It needs no API key, makes no model calls, uploads no sessions and leaves your Skills untouched. It uses a sparse clone by default.

After the audit, reply ① to review cleanup suggestions, ② to choose benchmark tasks or ③ to stop. You can also describe what you need in your own words.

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

### Build a paper from your audit

In the same chat, name a Skill, pick a domain or describe the last task you had to redo. For example, ask your agent to find tests for cutting spoken takes to a script, correcting existing captions and mixing background audio. The local report can copy a request and opens a searchable offline question browser. Neither page starts a benchmark.

The [159 public tasks](method/questions.json) combine the 128 tasks in the original eight-domain suite with 31 additional video tasks. Media searches include 35 video tasks and five English transcription samples. Each entry includes a specialty, tags, a summary and a reference to the original source or ShuMaster task.

1. Review the suggested Skills, pick your own subset or include the whole available catalog. Choose a light, medium or full selection from relevant tasks only. Identical task lists appear together. Choosing the full paper leaves your Skill selection unchanged. Review numbered prompts, sources and selection reasons, then add, remove or replace tasks. The agent explains gaps in coverage.
2. Save the final paper locally to repeat the same ordered tasks with a different model or Skill set. Each run requires fresh confirmation of settings, usage and risks.
3. If you defer a one-time run, keep the checkout and draft ID. Use `doctor.py saved --id <draft-id>` in that checkout to review the paper again. These examples retrieve, preview or save tasks without making a benchmark model call.

```bash
python -B -X utf8 doctor.py questions --domain med --query "口播"
python -B -X utf8 doctor.py questions --tasks field-rough,field-captions --detail
python -B -X utf8 doctor.py compose --tasks field-rough,field-captions,video-silence-remover,field-mix,video-duck
python -B -X utf8 doctor.py compose --tasks field-rough,field-captions,field-mix --save --title "口播后期"
python -B -X utf8 doctor.py saved
```

`compose` previews three tiers. Use `--tier light`, `--tier medium` or `--tier full`. Omitting the tier keeps the exact ordered list. Use `--save` for a reusable paper or `--draft` for a one-off run and recovery. Keep the files in `runs/.papers/` alongside this release. Inspect a paper with `doctor.py saved --id <id>` and use its `profile` with `run30.py --form`. Papers contain no local Skill inventory, chat history or authorization.

### Choose a task

Run these scripts from the repository root with Python 3.11+ on Windows, macOS or Linux. For example, use `python -B -X utf8 doctor.py papers` to inspect suites. Zero means ShuMaster makes no model calls for that operation. The offline page prepares a prompt for your agent and cannot launch a benchmark.

| Goal | Entry point | Model use | What to check |
|---|---|---:|---|
| Find installed Skills and recent activity | `doctor.py scan`, optionally with `--workspace <dir>` | 0 | Open `health/<id>/index.html` to browse the full inventory. Expand history coverage to check for gaps by client. The raw data is in `audit.json` |
| Understand the [static score](docs/static-scoring.md) | Expand a score or reminder in the local report | 0 | Files and references carry 35 points, overall catalog coverage 30, recent catalog coverage 20 and distinct names 15. Directory status, document length and 90-day history coverage are informational. Missing records do not prove inactivity. A high score does not predict task success. The report flags issues even when a section rounds up to full points. Both copy buttons give the AI one line per issue type, listing each affected Skill once per type and omitting scores |
| Diagnose missing records | `doctor.py env` | 0 | Check detected clients, Python, decoder support, dependencies and unreadable log counts in the report |
| Review cleanup candidates | `doctor.py optimize --id <id>` | 0 | Reuse a scan. Preview moving or restoring personal Skill folders with `disable` or `restore`. Add `--apply` only after confirmation |
| Compare two audits | `doctor.py diff` | 0 | Defaults to the latest two. Set `--old <id> --new <id>` to choose the order. Check scope and discovery errors if the comparison is unavailable |
| Share an audit | `doctor.py export-safe --id <id>` | 0 | Inspect `index-safe.html` and `audit-safe.json`. Numbers replace paths. Entries with missing paths get separate numbers and no inferred links. Descriptions, notes, raw warnings and local instructions are omitted |
| Estimate a benchmark | `doctor.py papers` | 0 | Check task count, paired answers, estimates and dependencies. For example, `screen` has 3 tasks, 6 formal answers and 2 additional probes |
| Compare deliverables | Ask your agent to follow the [consent steps](AGENTS.md) for `run30.py` | Metered | Use one client, model and effort setting for both answers. The two groups use identical prompts. Inspect scores, evidence and cost in `runs/<id>/report/index.html` |
| Check progress or find a previous run | `doctor.py status --id <id>` or `doctor.py history` | 0 to query | Use `doctor.py stop --id <id>` to request a stop. In-flight requests may still incur charges. After failure, keep the run folder, resolve the cause and reconfirm before resuming |

**Check the scope before moving files.** An audit ID selects a report. Restoring uses the operation ID recorded when disabling a Skill. `doctor.py restore` previews all pending moves by default. Choose either `--id <operation-id>` or `--last` to narrow the scope. Automatic suggestions skip detected sibling dependencies. Check references yourself when targeting a name or path.

**Keep the original version for interrupted runs.** Resume requires the original manifest. The first audit after a parser version change rebuilds the cache. Audits across parser versions cannot be compared directly. Token totals in `status` cover completed formal answers. Probes and failed attempts may incur additional charges.

**A dash (`—`) in a legacy report means the value is unavailable.** History and progress queries withhold final scores if suite identifiers conflict, the task list is malformed, or an answer is missing from a pair. Keep the run folder and compare `frozen.json`, `config.json` and `report/results.json` before taking further action.

<p align="center">
  <img src="./assets/readme/section-start.svg" width="100%" alt="02 Three Steps to Start (One Prompt · 0 Credits)">
</p>

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="ShuMaster four-step workflow: 01 Prompt Local AI, 02 Static Audit, 03 Paired Benchmark, 04 Offline Report">
</p>

1. **Send the repo link to your local AI** (Codex, Claude Code, Gemini CLI, Antigravity, etc.):
   - Prompt: `https://github.com/homerlamlam/ShuMaster Please run a static Skill audit on my machine.`
   - A sparse clone can skip `source/` and `research/` for static audits. Benchmarks need the complete checkout. The diagram gives an example size. Actual downloads vary by version.
2. **Review your offline report**:
   - The agent shares up to 3 top findings in chat first, then links the read-only local `health/<scan-id>/index.html` report.
   - The scanner detects the current client automatically. To specify Antigravity, use `doctor.py scan --agent agy`. Other choices are `claude`, `codex` and `gemini`. Only Codex currently reports measured budget data. Missing directory evidence affects the reminder alone. Name-only listings count as listed.
   - [Version 0.5.1](docs/static-scoring.md) counts entries expected in today's automatic Codex catalog for both coverage scores. The report explains exclusions for local plugins omitted by the active catalog, explicit-only Skills and cached plugins with unconfirmed activation. Other expected entries missing from the catalog still reduce coverage. Recent coverage requires a confirmed read in the past 30 days and a comparable catalog from the same client today. If a scored item cannot be assessed, the report shows a subtotal and reduces the possible maximum by that item's weight. Other weights stay fixed.
   - To share safely with others, ask it to export a redacted report (`doctor.py export-safe`).
3. **(Optional) Measure real task impact**:
   - Say: *"I often work with spreadsheets / video / code. Suggest a benchmark suite and tell me the task count and estimated usage first—do not start running yet."*
   - Paired runs begin only after you confirm model, effort, task count, usage estimate, and local code execution risk.
   - With `--skill <name>`, OFF disables every Skill and ON enables only the selected one. Repeat the flag to restrict ON to a group, e.g. `--skill editor --skill captions`. Both arms get the same prompt. An inventory mismatch stops the run. Repeat the same flag when resuming. Without it, ON keeps the usual Skill catalog.
   - Check the report for evidence that the model read or activated the Skill. Availability alone does not establish use. Antigravity reports its inventory in the probes, and ShuMaster checks workspace masks and tool calls for each answer.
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
| Public 8-Domain Suites | `sci` / `med` / `sec` / `ind` / `fin` / `off` / `dev` / `mat` / `domains-all` | 6–29 / 128 × 2 | ~19–397 min* | ~2.16M–46.08M* | `med` & `domains-all` only (`fin` & `domains-all` incl. 2 live-data tasks) |
| Deliverable Topic Suites | `sheets` / `office` / `code` / `finance` / `science` / `design` / `energy` / `operations` | 2–6 × 2 | ~6–19 min* | ~0.72M–2.16M* | No (`finance` incl. 2 live-data tasks) |
| Video Editing Tiers | `video-screen` / `video-quick` / `video-pro` / `video-all` | 3 / 10 / 20 / 35 × 2 | ~9–108 min* | ~1.08M–12.6M* | Yes |
| Legacy 64-Task Bank | `all` | 64 × 2 | ~198 min* | ~23.04M* | Yes (incl. 2 live-data tasks) |

`all` combines general and video tasks. `domains-all` combines the eight public domains. They overlap, so adding their counts would double-count tasks. Use `doctor.py papers --all` for experimental suites. Those marked `requires_external_assets` need materials outside the repository.

The 20-task `dev` suite keeps the first seven tasks in order and adds 13 maintenance, refactoring and regression-test tasks. [Sources, versions and grading scope](docs/dev-upstreams.md).

> Empirical estimates (`screen`/`quick`/`pro`) come from four historical Astra rounds; values marked `*` are scaled from historical per-task medians (including cached tokens; excluding setup, dual probes, and grading). Suites with 2 live-data supply/demand tasks automatically include an offline-only comparison sub-score. Each suite is equal-weight scored (0–100) independently and never mixed across suites. Run `doctor.py papers` for the complete list.

### Privacy & Safety Commitments

- Static audits only read known Skill directories and session logs—they **never modify or delete** any Skill, and never execute commands found inside logs.
- Paired benchmarks send task prompts, tool output and visible Skill information to the selected model service. They execute model-generated Python code locally **without container isolation**. Keep sensitive material out of the environment.
- Disable and restore default to a preview. Confirmed moves are recorded in `health/undo-log.json` before renaming the folder. After an interruption, keep this log and preview `doctor.py restore`. If a new installation occupies the original location, review both copies. ShuMaster skips the conflict.
- Before sharing, run `doctor.py export-safe --id <scan-id>` again and verify the returned scan ID. Review the Skill and plugin names, activity dates and counts that remain visible. This command covers static audits only. Keep the original reports and per-task benchmark reviews local.

### Documentation

*(Agent protocol, contributor docs, and research pages are currently in Chinese.)*

- Agent execution protocol: [AGENTS.md](AGENTS.md) · Standard Skill entry: [SKILL.md](SKILL.md)
- [Code paths and architecture](docs/CODEMAP.md) · [Maintenance, verification and contributing](docs/CONTRIBUTING.md)
- Eight-domain research index (experimental suites requiring external assets): [research/INTEGRATION.md](research/INTEGRATION.md) · [68-item coverage](research/progress.csv) · [offline browser](research/domains.html)

<p align="center">
  <a href="https://github.com/oil-oil/beautify-github-readme"><img src="./assets/readme/made-with-beautify.svg" width="300" alt="README made with beautify-github-readme"></a>
</p>

### Credits & License

Code is licensed under [Apache 2.0](LICENSE). Manifest parsing and selected templates follow [SkillBench License](docs/licenses/SkillBench-LICENSE). Benchmark tasks and grading assets come from [BenchFlow SkillsBench](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668) ([upstream license](docs/licenses/SkillsBench-LICENSE)) and [other open-source benchmarks](docs/licenses/THIRD_PARTY_LICENSES.md). The legacy video suites also contain custom tasks. Scores are for local comparison only.
