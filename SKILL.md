---
name: shumaster
description: 本机 AI Skill 静态体检与配对效果跑分工具。用户提到“Skill 体检”“查装了哪些 Skill”“测 Skill 效果”或发来 ShuMaster 链接时使用。默认只做只读静态扫描；任何跑分前必须先说明配置和用量并获用户明确确认。
---

# ShuMaster（薯大师）

阅读仓库根目录的 [AGENTS.md](AGENTS.md) 并严格按其中流程执行。

## 核心规则

1. **首次只做静态体检（零模型额度）**：执行 `python -B -X utf8 doctor.py`（需要同时检查当前项目目录的 Skill 时加 `--workspace <项目路径>`）。
2. **用大白话在原对话解读**：先说 `headline` 中的最多 3 条优先发现，再说明总数、近期有记录数、暂无记录数与局限。不要把“暂无记录”说成“没用”，也不要自动停用或删除任何文件。
3. **跑分必须先确认**：只有用户在对话里明确同意客户端、具体模型、强度、卷型、预计用量以及本机代码执行风险后，才可使用 `run30.py run --confirmed ...`。
4. **隐私与脱敏**：外发体检报告前，使用 `python -B -X utf8 doctor.py export-safe` 生成脱敏版 `index-safe.html`。
