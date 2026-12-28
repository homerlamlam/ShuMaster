# 八领域专项题库 · 2026-12-21 整合版

[逐题索引（本地打开）](domains.html) · [专项进度](progress.csv) · [自动评分任务明细](integrated.csv) · [初版交接与历史口径](HANDOFF.md)

> 本文记录 `bank-*` 实验卷及其本地验收，统计数字对应 2026-12-21 整合版。实验卷依赖仓库外素材。仅有公开仓库时，请选[自带素材的核心卷](../README.zh-CN.md#按任务选择)，其中 `dev` 和 `domains-all` 与这里的 `bank-dev` 分开维护。各领域交接文档记录整合前的分工和环境。

## 先看覆盖，再选卷

共 68 个专项。64 项各有至少 3 道自动评分题，共 1007 道，含原有 42 道和新增 965 道。另 4 项各有 3 至 4 道需人工盲评的任务，共 13 道。两种评分分开保存。距每项 5 道自动评分题还差 88 道。早期的 coverage.csv、catalog.csv 和 index.html 是初版快照。

|领域与环境说明|自动评分专项|分项试测|全部自动题|另行盲评|卷号|
|---|---:|---:|---:|---:|---|
|[自然科学](domains/SCI/HANDOFF.md)|9/9|27|166|0|bank-sci|
|[媒体与内容制作](domains/MED/HANDOFF.md)|7/9|21|36|7|bank-med|
|[网络安全](domains/SEC/HANDOFF.md)|4/4|12|100|0|bank-sec|
|[工业与物理系统](domains/IND/HANDOFF.md)|9/9|27|32|0|bank-ind|
|[金融与经济](domains/FIN/HANDOFF.md)|8/8|24|566|0|bank-fin|
|[办公与白领工作](domains/OFF/HANDOFF.md)|10/12|30|47|6|bank-off|
|[软件工程](domains/DEV/HANDOFF.md)|10/10|30|34|0|bank-dev|
|[数学与运筹学](domains/MAT/HANDOFF.md)|7/7|21|26|0|bank-mat|

1. 下载后用浏览器打开 domains.html。按专项查看题号、来源、理由、考查能力与卷号。可导入本地历史报告，未测项留空。原有题和候选记录保留，其他候选、未授权或待修复题不计入自动题。OfficeQA 仍待授权。
2. 在仓库根目录运行 `python -B -X utf8 doctor.py papers --all` 查实验卷及依赖。离线体检页只生成提问，不能启动这些卷。已配置领域素材时，按[跑分确认流程](../AGENTS.md)核对卷号、用量与风险。分项试测按每专项清单顺序取前三题，先保留旧题。每题开、关各答一次，另有环境探测。八张试测卷合计 192 题，384 次作答。全量卷号追加 `-all`，金融全量卷单独就有 1132 次作答。试测与全量有重叠。
3. 查看每次运行目录中的 `report/index.html`、`report/topics.csv` 和 `report/results.json`。专项分为该专项已测题连续分的算术平均，开关分列。未用 Skill 不扣题分。验收只验证本地题面、输入与评分链路，尚未测量新题的跨模型区分度、耗时或成本。
4. 同源题仍保留。FIN-07 有 534 条，SCI-09 有 137 条，SEC-03 有 77 条，且有同一任务的不同规模。全卷逐题平均会受大题组影响。比较模型时应固定卷号、推理强度与环境，优先看分项成绩。两道供需冲击旧题仍依赖联网取数。各领域采用的改编、局部评分和原题差异见上表链接，不能直接换算原榜名次。

## 独立盲评

MED-04 长片改短片 3 道，MED-08 动态图形 4 道，OFF-04 演示文稿 3 道，OFF-12 职业报告 3 道。先用 list 查看运行编号。以下 PowerShell 示例在仓库根目录执行，要求已配置对应领域的本地素材。

```powershell
python -B -X utf8 method/blind_domains.py list
$id = 'off-ws-cn-26'
$dest = Join-Path $env:TEMP ("shu-" + [guid]::NewGuid())
python -B -X utf8 method/blind_domains.py prepare $id $dest
```

仅把 prompt.txt 与 answer 目录交给作答者。不同配置使用不同的新目录。交付后隐藏模型与开关信息，由独立评审查看实际作品。

```powershell
python -B -X utf8 method/blind_domains.py inspect $id $dest
# 评审对照 rubric.json，将 votes.json 中每个 null 填为 true 或 false
python -B -X utf8 method/blind_domains.py score $id $dest
```

blind-score.json 仅记录人工分。办公按原量表逐条等权，媒体按领域适配器的分组及权重计分。结构检查不评内容质量，媒体仍需人工检查能否播放或渲染。提交变化须重新评审。量表、评分与本地素材不上传。

## 本地复核与维护

公开仓库提供索引、适配器、试卷和校验值。完整运行还需依照各领域交接配置同级的「题库说明」「领域开发」、离线依赖和虚拟机。本次总验收使用 Windows 与 Python 3.13.8，启动体检时请使用具备对应依赖的解释器。缺素材时停止相关卷，保持普通体检可用。不要把参考答案、仓库、缓存或判分目录作为作答输入。

- 先运行 `python -B -X utf8 method/audit_domains.py --resume`。逐题准备、校验输入、执行领域自检并独立检查原样提交不能满分。工程题默认逐题核对隔离虚拟机的参考、错答、原项目、空交付记录，并重新准备输入。此次补跑了 5 道缺独立记录的工程题，另 21 道复用领域会话的四组记录。需要重跑工程题时用 `--only DEV --replay-dev --workers 1`，不要同时加 --resume。浏览器任务耗时较长。
- 用 `python -B -X utf8 method/blind_domains.py check` 复核 13 份输入和量表。未完成人工评审不产生真实成绩。
- 全部验收记录齐备后依次运行 `python -B -X utf8 method/domain_forms.py` 和 `python -B -X utf8 method/domain_page.py`。核对 Deferred、专项进度和实际题号后，按[开发指南](../docs/CONTRIBUTING.md#常规发布前检查)更新 manifest.json。检查每项题量、索引和试卷保持一致，运行 `python -B -X utf8 -m unittest discover -q`。更新清单后可运行 `python -B -X utf8 method/check_domain_pairs.py` 复验新增题的开关输入一致性，并按专项抽检原样交付的判分入口（工程题沿用虚拟机验收）。可追加 `--only FIN` 限定领域。本地验收回执在 runs/domains-acceptance，禁止将个人执行记录及未经许可的素材加入公开仓库。
