<p align="right">
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <img src="./assets/readme/zh-CN/hero.gif" width="100%" alt="薯大师 · ShuMaster：零服务端、纯本机的 AI Skill 静态体检与配对效果跑分工具（静态回退见 assets/readme/zh-CN/hero.png）">
</p>

装了很多 Skill，最近哪些有使用记录？薯大师在本机查找证据。想知道它们对交付质量的影响，还可以用同一模型、同一组任务，比较开关 Skill 后的结果。

## 先做一次本机体检

把这句话发给能在本机执行命令的 AI 助手（如 Codex 或 Claude Code）。

```text
https://github.com/homerlamlam/ShuMaster 帮我做个 Skill 体检。
```

体检程序只在本机生成报告和缓存，不调用模型，不上传会话，也不会改动 Skill。默认轻量克隆约 1–2 MB。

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

| 能力 | 消耗额度 | 平台支持 | 说明 |
|---|---:|---|---|
| **静态体检**（`doctor.py`） | 0 | Windows / macOS / Linux | 盘点 16 种 Agent 生态的个人、项目（`--workspace`）、插件、内置 Skill，另查 Claude Desktop 配置和 VS Code 扩展声明。统计近 30 天记录（含 Antigravity CLI 与桌面端）、目录用量证据、格式与引用提示、功能重叠组与增量缓存加速 |
| **优化与可逆停用**（`doctor.py optimize / disable / restore`） | 0 | Windows / macOS / Linux | 列出需核对的项目和证据限制；`disable`/`restore` 默认只演练，确认后加 `--apply` 可逆移出/一键还原，绝不删除文件 |
| **环境自检**（`doctor.py env`） | 0 | Windows / macOS / Linux | 一键检查系统、Python、已装 Agent、依赖工具与跑分就绪状态 |
| **体检对比**（`doctor.py diff`） | 0 | Windows / macOS / Linux | 调整 Skill 或两周后对比两次体检：增删项、Token 占用变化、简介是否恢复、观察项是否被用到 |
| **脱敏分享**（`doctor.py export-safe`） | 0 | Windows / macOS / Linux | 使用条目编号代替路径，省去简介、备注、原始告警和本机操作指令。生成 `index-safe.html` 和 `audit-safe.json`，保留来源与使用统计 |
| **配对跑分**（`run30.py`） | 按模型用量 | 原生 CLI（Codex / Claude Code / Gemini CLI / Antigravity） | 同一模型对每题作答两遍（开/关 Skill），比较客观交付物、耗时和 Token；全卷提供参考估算、单 Skill 适配度提示、共享 `.envs/` 缓存与 `--retry-failed` 单题隔离续跑 |

<p align="center">
  <img src="./assets/readme/zh-CN/section-start.svg" width="100%" alt="02 三步开始 · 发一句话给本机 AI（1–2 MB 轻克隆 · 0 额度）">
</p>

<p align="center">
  <img src="./assets/readme/zh-CN/workflow.svg" width="100%" alt="薯大师四步流程：01 发一句话给 AI，02 静态体检扫描，03 按需配对跑分，04 离线报告与分享">
</p>

1. **发链接给本机 AI**（支持 Codex、Claude Code、Gemini CLI、Antigravity 等）：
   - 发送：`https://github.com/homerlamlam/ShuMaster 帮我做个 Skill 体检。`
   - 仅做静态体检时，AI 会使用轻量稀疏克隆（约 1–2 MB），无需下载 126 MB 跑分素材。
2. **查看本机离线报告**：
   - AI 会在原对话先说最多 3 条优先发现，再提供本机 `health/<扫描编号>/index.html` 只读报告。
   - 如需外发给别人，说「帮我导出脱敏版体检报告」。
3. **（可选）测实际效果**：
   - 说：「我常做表格 / 视频 / 写代码，帮我选一套卷，先告诉我题数和预计用量，别直接开跑。」
   - 确认模型、强度、题数、预计用量和本机代码执行风险后，AI 才会开始跑分。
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
| 公开八领域卷 | `sci` / `med` / `sec` / `ind` / `fin` / `off` / `dev` / `mat` / `domains-all` | 6–29 / 115 × 2 | 约 19–357 分钟* | 约 216 万–4,140 万* | 仅 `med` 与 `domains-all` 需要（`fin` 与 `domains-all` 含 2 道联网题） |
| 交付物专项卷 | `sheets` / `office` / `code` / `finance` / `science` / `design` / `energy` / `operations` | 2–5 × 2 | 约 6–16 分钟* | 约 72 万–180 万* | 否（`finance` 含 2 道联网题） |
| 视频剪辑四档 | `video-screen` / `video-quick` / `video-pro` / `video-all` | 3 / 10 / 20 / 35 × 2 | 约 9–109 分钟* | 约 108 万–1,260 万* | 是 |
| 综合+视频全库 | `all` | 64 × 2 | 约 198 分钟* | 约 2,304 万* | 是（另含 2 道联网供需题） |

> `screen`/`quick`/`pro` 来自四轮 Astra 实测记录，带 `*` 项按历史单题中位数等比推算（含缓存，不含安装、双探针与判分）。含 2 道联网供需题的卷型会在报告中自动附带纯离线对照分。不同卷型各自等权计分（0–100），不跨卷混排。完整卷型由 `doctor.py papers` 统一输出。

### 隐私与安全承诺

- 静态体检只读取已知 Skill 目录和会话记录，**不修改、不删除**任何 Skill，也不执行历史记录中的命令。
- 停用和还原默认只预览。确认执行时会先把操作写入 `health/undo-log.json`，再移动目录。若中断，请保留该文件，用 `doctor.py restore` 核对待还原项。原位置已有同名目录时会跳过，先确认两份内容再决定。
- 跑分会在本机临时目录直接执行模型生成的 Python 代码，**没有容器强隔离**；请勿在存放敏感机密文件的环境下运行。
- 分享前请用新版 `doctor.py export-safe` 重新导出体检报告，核对仍可见的 Skill 名、插件名、日期和次数。旧导出文件不会自动更新。此命令只处理静态体检，原始报告和跑分逐题明细请留在本机。

### 更多文档

- AI 执行协议：[AGENTS.md](AGENTS.md) · 标准 Skill 入口：[SKILL.md](SKILL.md)
- 维护、题库验收与开发：[docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)
- 八领域整合版（实验性，暂缓扩题）：[research/INTEGRATION.md](research/INTEGRATION.md) · [68 项覆盖进度](research/progress.csv) · [离线浏览](research/domains.html)

<p align="center">
  <a href="https://github.com/oil-oil/beautify-github-readme"><img src="./assets/readme/made-with-beautify.svg" width="300" alt="README made with beautify-github-readme"></a>
</p>

### 来源与许可

代码使用 [Apache 2.0](LICENSE)。清单解析与部分模板沿用 [SkillBench 许可](docs/licenses/SkillBench-LICENSE)；除自制视频题外，试题及判分资源来自 [BenchFlow SkillsBench](https://github.com/benchflow-ai/skillsbench/tree/55bfe693f2a19f6b2f29aca3f54fe98b9d994668)（[上游许可](docs/licenses/SkillsBench-LICENSE)）。成绩仅供本机对照，不属于官方排行榜。

[第三方题库来源与许可](docs/licenses/THIRD_PARTY_LICENSES.md)
