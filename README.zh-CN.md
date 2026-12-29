<p align="right">
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <img src="./assets/readme/zh-CN/hero.gif" width="100%" alt="薯大师 · ShuMaster：零服务端、纯本机的 AI Skill 静态体检与配对效果跑分工具（静态回退见 assets/readme/zh-CN/hero.png）">
</p>

装了很多 Skill，最近哪些有使用记录？薯大师在本机核对文件、清单和读取证据。想知道它们对交付质量的影响，还可以用同一模型、同一组任务，比较开关 Skill 后的成绩、耗时和用量。

## 先做一次本机体检

把这句话发给能在本机执行命令的 AI 助手（如 Codex 或 Claude Code）。

```text
https://github.com/homerlamlam/ShuMaster 帮我做个 Skill 体检。
```

体检程序只在本机生成报告和缓存，无需 API 密钥，不调用模型，不上传会话，也不会改动 Skill。默认采用轻量克隆。

体检后，回复 ① 优化整理、② 效果跑分、③ 暂时结束，或直接说你的需求。选 ② 先挑题。

**配对跑分会消耗模型额度。** 开始前，助手会请你确认模型、推理强度、卷型、预计用量和本机执行风险。

<details>
<summary>支持哪些客户端？如何判断 Skill 是否用过？</summary>

**统计范围**　覆盖 16 个生态的常见路径，另查 Claude Desktop 配置和 VS Code 扩展声明。Codex 压缩日志优先用当前 Python 读取，缺解码器时自动探测本机已有的兼容 Python，不联网安装。`doctor.py env` 可查看选用版本，报告会提示未读数量。Codex、Claude Code、Gemini CLI、Antigravity 有部分历史适配，只有 Codex 和 Antigravity 尝试恢复清单，只有 Codex 报告目录预算。识别路径不代表已启用。近 30 天按本地自然日计算，未支持、未获得和查过无匹配分开呈现。仅显示名称也算已列出。Codex 本机用量和多来源共享预算分列，完整简介的模拟值不能用于计算占用率或实际节省量。详见[统计约定](docs/CONTRIBUTING.md#统计约定)。

</details>

<p align="center">
  <img src="./assets/readme/zh-CN/section-proof.svg" width="100%" alt="01 真实产出 · 先看体检再决定（离线 HTML · 零服务端）">
</p>

<p align="center">
  <img src="./assets/readme/zh-CN/showcase.webp" width="100%" alt="薯大师离线产出预览：左侧为静态体检离线报告，右上为开关 Skill 配对报告，右下为自动合成的一图流分享卡">
</p>

> 以上界面由仓库内置渲染引擎基于**合成示例数据**生成，不含任何真实用户路径或私有跑分记录。

### 从体检到一套自己的试卷

直接在原对话说「我平时按定稿剪口播、修字幕和配乐，帮我挑题，先看题面和来源」。也可以指定某个 Skill 或一个领域。体检报告的「选卷跑分」能复制同类请求，旁边的题库链接可查看、搜索和勾选原题。页面只生成指令。

[159 道公开题](method/questions.json)按题号去重，包含八领域固定卷的 128 题和另外 31 道视频题。媒体领域能查到 40 题，其中有 5 道英文听写题。每题列出领域、专项、能力标签、简介与出处。查阅原题时注意本地适配和上游评测的区别。

1. Agent 结合实际需要推荐 Skill，用户可以勾选、只测一项或选择全量。在匹配题目中按覆盖范围选择轻量、中等、完全版，允许增删和换题。完全版包含本次匹配的所有题目，开启哪些 Skill 由你单独选择。相同题单合并展示。按编号查看原题、来源与入选理由，缺少合适题目时会指出缺口。
2. 选好题后可在本机保存。下次说「复测我保存的口播后期」，核对原卷再选择模型和 Skill。任务与顺序固定，每次开跑都要单独确认配置、用量和风险。
3. 查看、组卷、保存不启动模型评测。如果选了「仅本次使用」又暂缓开跑，保留原仓库和一次性卷编号，之后可用 `doctor.py saved --id <draft-编号>` 找回题单。下面是可由 Agent 执行的例子。

```bash
python -B -X utf8 doctor.py questions --domain med --query "口播"
python -B -X utf8 doctor.py questions --tasks field-rough,field-captions --detail
python -B -X utf8 doctor.py compose --tasks field-rough,field-captions,video-silence-remover,field-mix,video-duck
python -B -X utf8 doctor.py compose --tasks field-rough,field-captions,field-mix --save --title "口播后期"
python -B -X utf8 doctor.py saved
```

`compose` 默认预览三档。用 `--tier light`、`--tier medium` 或 `--tier full` 取其中一档，省略时保留指定顺序的全部题目。`--save` 收藏，`--draft` 固定本次卷供执行和恢复。两种文件均在 `runs/.papers/` 内。用 `doctor.py saved --id <编号>` 核对，返回的 `profile` 可用于 `run30.py` 的 `--form`。存卷不包含个人清单、提示词对话或授权。请保留原版本和本地文件。

### 按任务选择

在仓库根目录使用 Python 3.11+，例如 `python -B -X utf8 doctor.py papers`。静态功能支持 Windows、macOS 和 Linux。表中的 0 表示薯大师自身不发起模型请求。离线页面只生成给 AI 的提问，不能直接启动跑分。

| 想解决的问题 | 入口 | 模型用量 | 结果和下一步 |
|---|---|---:|---|
| 我装了什么，哪些有记录 | `doctor.py scan`，项目另加 `--workspace <目录>` | 0 | 打开 `health/<编号>/index.html`，点“浏览全部清单”查看条目。展开“历史覆盖”核对各客户端的记录缺口。原始数据保存在 `audit.json` |
| [静态体检分数](docs/static-scoring.md)怎么算 | 在本机报告中展开分项或提醒 | 0 | 文件与引用 35 分、整体清单覆盖 30 分、近期清单覆盖 20 分、名称区分 15 分。目录状态、文档篇幅和 90 天记录覆盖仅作提醒。缺少记录不能认定闲置。高分不保证任务成功，分项即使四舍五入到满分也会标出异常数。横幅下方和“优先处理”可复制同一份清单给 AI，每类问题一行，同一 Skill 在同类中只列一次，涉及其他问题时分别保留，不含分数 |
| 为什么查不到记录 | `doctor.py env` | 0 | 查看已识别客户端、Python、解码器和依赖。核对未读数量后再决定是否补齐环境 |
| 哪些值得整理 | `doctor.py optimize --id <编号>` | 0 | 复用已有体检生成候选。用 `disable` 或 `restore` 预览个人 Skill 的移出或还原，确认后才加 `--apply` |
| 调整后有什么变化 | `doctor.py diff` | 0 | 比较最近两次体检。用 `--old <旧编号> --new <新编号>` 指定顺序。范围不一致或目录有读取错误时先核对原因 |
| 如何分享体检 | `doctor.py export-safe --id <编号>` | 0 | 生成 `index-safe.html` 和 `audit-safe.json`。路径改为编号。缺少路径的条目各自编号，不推断关联。去除简介、备注、原始告警和本机操作指令。外发前仍须核对内容 |
| 选哪套题，预计花多少 | `doctor.py papers` | 0 | 查题数、两组作答量、估算和依赖。例如 `screen` 有 3 题、6 次正式作答，另有 2 次探针 |
| 开启后交付有改善吗 | 由本机 AI 按[确认流程](AGENTS.md)调用 `run30.py` | 按实际用量 | 选定一个客户端，保持模型和推理强度一致，对同一题开关 Skill 各答一次。看 `runs/<编号>/report/index.html` 中的逐题分差、读取证据和成本 |
| 任务中断或想找旧结果 | `doctor.py status --id <编号>` 或 `doctor.py history` | 查询为 0 | 查询不重跑。停止用 `doctor.py stop --id <编号>`，在途请求仍可能计费。故障后保留原目录，排除原因并重新确认再恢复 |

**整理前先看范围。** 体检编号用于选报告，还原使用停用时生成的操作编号。`doctor.py restore` 默认预览全部待还原项。只还原一次操作用 `--id <操作编号>`，只看最近一项用 `--last`，范围不能混用。自动建议会避开已识别的同级 Skill 引用，按名称或路径手动指定时仍须检查依赖。

**升级后保留旧版本。** 日志解析规则变化后，首次体检会重建缓存。跨解析版本的体检无法直接比较增减。恢复中断的跑分要用原清单版本。`status` 的 Token 统计只覆盖已完成的正式作答，探针和失败尝试也可能产生费用。

**读旧报告时，`—` 表示未记录。** 若卷型冲突、选题损坏或两组作答不齐，历史和进度查询不会给出完整成绩。请保留原目录，核对 `frozen.json`、`config.json` 和 `report/results.json`，不要手动补零或更改卷名。

<p align="center">
  <img src="./assets/readme/zh-CN/section-start.svg" width="100%" alt="02 三步开始 · 发一句话给本机 AI（轻量克隆 · 0 额度）">
</p>

<p align="center">
  <img src="./assets/readme/zh-CN/workflow.svg" width="100%" alt="薯大师四步流程：01 发一句话给 AI，02 静态体检扫描，03 按需配对跑分，04 离线报告与分享">
</p>

1. **发链接给本机 AI**（支持 Codex、Claude Code、Gemini CLI、Antigravity 等）：
   - 发送：`https://github.com/homerlamlam/ShuMaster 帮我做个 Skill 体检。`
   - 仅做静态体检时，稀疏克隆可跳过 `source/` 和 `research/`。正式跑分需要补齐仓库素材。流程图中的下载量仅为示例，实际大小随版本变化。
2. **查看本机离线报告**：
   - AI 会在原对话先说最多 3 条优先发现，再提供本机 `health/<扫描编号>/index.html` 只读报告。
   - 报告会自动识别当前客户端。也可用 `doctor.py scan --agent agy` 指定 Antigravity，或将 `agy` 换成 `claude`、`codex`、`gemini`。目前只有 Codex 能提供预算实测。缺少本端目录证据时，提醒显示“证据不足”。只列名称也算列出。
   - [v0.5.1](docs/static-scoring.md) 按 Codex 当日应自动列出的入口计算整体和近期覆盖。报告会解释哪些本地插件在当前会话未加载、哪些 Skill 需显式调用，以及哪些缓存条目的启用状态待核实。这些入口不参与两项清单评分。其他应列出却未匹配的入口仍扣分。没有可配对的近 30 天同端读取记录时，近期清单覆盖未评。只有计分项未评才显示“已评小计”和相应的可评满分，未评分值不转给其他项。
   - 如需外发给别人，说「帮我导出脱敏版体检报告」。
3. **（可选）测实际效果**：
   - 说：「我常做表格 / 视频 / 写代码，帮我选一套卷，先告诉我题数和预计用量，别直接开跑。」
   - 确认模型、强度、题数、预计用量和本机代码执行风险后，AI 才会开始跑分。
   - 用 `--skill <名称>` 定向跑分时，关闭组禁用全部 Skill，开启组只启用指定项。多项可重复传参，例如 `--skill editor --skill captions`，模型在所选范围内按需使用。两组题面相同。若清单不符，跑分会停止。恢复时沿用相同参数。不指定时，开启组仍由模型在原有清单中自主选择。
   - 只启用一个 Skill 不能保证模型实际使用了它。请查看报告中的读取或激活记录。Antigravity 的清单依据探针自报，逐题另检查屏蔽文件与工具调用。
   - 在「逐题成绩」里搜索检查名，或展开题目下的检查列表，对照两组的通过、未通过、报错和跳过。仅按通过率计分且两组记录可核对的题目提供这份明细。旧报告可在原项目用 `doctor.py status --id <编号>` 查询已有的检查差异，无需重跑。
   - 例如，两题卷中一题从 100 降到 80，另一题持平，均分就下降 10 分。建索引加速倍率比较的是同组内串行与并行的用时，不能用它推算开关 Skill 的速度差，也不能把分差归因于某个 Skill。

<p align="center">
  <img src="./assets/readme/zh-CN/section-papers.svg" width="100%" alt="03 核心卷型与安全边界（先确认用量 · 风险透明）">
</p>

| 卷型 | 命令行卷名 | 题数 × 两组 | 串行估时 | 总 Token 中位数 | 是否需要 FFmpeg |
|---|---|---:|---:|---:|---|
| 极速体检 | `screen` | 3 × 2 | 9 分钟 | 106 万 | 否 |
| 快速跑分 | `quick` | 23 × 2 | 68 分钟 | 822 万 | 是（含去静音题） |
| 专业测评 | `pro` | 30 × 2 | 100 分钟 | 1,172 万 | 是（另含 2 道联网供需题） |
| 公开八领域卷 | `sci` / `med` / `sec` / `ind` / `fin` / `off` / `dev` / `mat` / `domains-all` | 6–29 / 128 × 2 | 约 19–397 分钟* | 约 216 万–4,608 万* | 仅 `med` 与 `domains-all` 需要（`fin` 与 `domains-all` 含 2 道联网题） |
| 交付物专项卷 | `sheets` / `office` / `code` / `finance` / `science` / `design` / `energy` / `operations` | 2–6 × 2 | 约 6–19 分钟* | 约 72 万–216 万* | 否（`finance` 含 2 道联网题） |
| 视频剪辑四档 | `video-screen` / `video-quick` / `video-pro` / `video-all` | 3 / 10 / 20 / 35 × 2 | 约 9–108 分钟* | 约 108 万–1,260 万* | 是 |
| 综合与视频合集 | `all` | 64 × 2 | 约 198 分钟* | 约 2,304 万* | 是（另含 2 道联网供需题） |

`all` 收录综合与视频题，`domains-all` 汇总公开八领域题。两个合集有重叠，不能把题数相加。实验卷见 `doctor.py papers --all`，其中 `requires_external_assets` 为真的卷还需要仓库外素材。

现有软件工程卷 `dev` 共 20 题，覆盖算法实现、维护、重构与回归测试。保留原来 7 题的顺序。[13 道新增题的上游来源、版本与判分范围](docs/dev-upstreams.md)。

> `screen`/`quick`/`pro` 来自四轮 Astra 实测记录，带 `*` 项按历史单题中位数等比推算（含缓存，不含安装、双探针与判分）。含 2 道联网供需题的卷型会在报告中自动附带纯离线对照分。不同卷型各自等权计分（0–100），不跨卷混排。完整卷型由 `doctor.py papers` 统一输出。

### 隐私与安全承诺

- 静态体检只读取已知 Skill 目录和会话记录，**不修改、不删除**任何 Skill，也不执行历史记录中的命令。
- 停用和还原默认只预览。确认执行时会先把操作写入 `health/undo-log.json`，再移动目录。若中断，请保留该文件，用 `doctor.py restore` 核对待还原项。原位置已有同名目录时会跳过，先确认两份内容再决定。
- 跑分会向所选模型服务发送题面、工具输出和可见 Skill 信息，并在本机临时目录执行模型生成的 Python 代码，**没有容器强隔离**。请勿在存放敏感机密文件的环境下运行。
- 分享前用 `doctor.py export-safe --id <扫描编号>` 重新导出，核对返回的编号以及仍可见的 Skill 名、插件名、日期和次数。旧导出文件不会自动更新。此命令只处理静态体检，原始报告和跑分逐题明细请留在本机。

### 更多文档

- AI 执行协议：[AGENTS.md](AGENTS.md) · 标准 Skill 入口：[SKILL.md](SKILL.md)
- [按问题查代码与架构图](docs/CODEMAP.md) · [维护、题库验收与开发](docs/CONTRIBUTING.md)
- 八领域研究索引（实验卷，需仓库外素材）：[research/INTEGRATION.md](research/INTEGRATION.md) · [68 项覆盖进度](research/progress.csv) · [离线浏览](research/domains.html)

<p align="center">
  <a href="https://github.com/oil-oil/beautify-github-readme"><img src="./assets/readme/made-with-beautify.svg" width="300" alt="README made with beautify-github-readme"></a>
</p>

### 来源与许可

代码使用 [Apache 2.0](LICENSE)。清单解析与部分模板沿用 [SkillBench 许可](docs/licenses/SkillBench-LICENSE)。试题及判分资源来自 [BenchFlow SkillsBench](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668)（[上游许可](docs/licenses/SkillsBench-LICENSE)）及[其他开源基准](docs/licenses/THIRD_PARTY_LICENSES.md)。旧视频卷另含自制题。成绩仅供本机对照。
