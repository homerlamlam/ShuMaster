---
name: shumaster
description: 本机 AI Skill 静态体检与配对效果跑分工具。用户提到“Skill 体检”“查装了哪些 Skill”“测 Skill 效果”或发来 ShuMaster 链接时使用。默认只做只读静态扫描；任何跑分前必须先说明配置和用量并获用户明确确认。
---

# ShuMaster（薯大师）

阅读仓库根目录的 [AGENTS.md](AGENTS.md) 并严格按其中流程执行。

## 核心规则

1. **首次只做静态体检（零模型额度）**：执行 `python -B -X utf8 doctor.py`（需要同时检查当前项目目录的 Skill 时加 `--workspace <项目路径>`；检查环境与多 Agent 兼容性用 `doctor.py env`；生成量化优化方案用 `doctor.py optimize`；强制全量重扫加 `--no-cache`）。扫描器优先用当前 Python 解压 Codex 历史。缺解码器时自动探测常见安装目录中已有的 Python，只委托压缩日志解析。`doctor.py env` 可检查选用的版本。若仍有 `compressed_unavailable`，须说明未读数量，不自动安装。
2. **用大白话在原对话解读并强制附带下一步引导**：先说 `headline` 中的最多 3 条优先发现与 `optimization_summary.value_summary`（区分观测与估计，未知收益不要填零或承诺回收），再说明总数、近期有记录数、仅线索、无匹配及历史未知数与局限。仅名称也属于可见，只有明确的预算告警才表示超限。不要把“暂无记录”说成“没用”，也不要自动停用或删除任何文件（可逆停用必须先 `doctor.py disable ...` 演练并获用户确认后再加 `--apply`，随时可 `doctor.py restore --apply` 还原）。**回复末尾必须自然地告知用户后续可选操作**：① 可以继续做开关 Skill 的详细配对跑分（先确认卷型与预计用量再开跑）；② 也可以只针对某一个具体 Skill 进行针对性跑分（`--skill <名称>`，先核对 `bench_match` 适配度）。
3. **跑分必须先确认**：只有用户在对话里明确同意客户端、具体模型、强度、卷型、预计用量以及本机代码执行风险后，才可使用 `run30.py run --confirmed ...`。
4. **跑分结束固定输出一图流**：配对跑分完成后，除文字总结外，**必须固定把生成的一图流分享图（`runs/<编号>/report/share.png`）输出/展示给用户**，并附上离线报告路径。
5. **隐私与脱敏**：外发体检报告前，使用 `python -B -X utf8 doctor.py export-safe` 生成脱敏版 `index-safe.html`。
