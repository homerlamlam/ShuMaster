# OFF 离线接入

基线 58304e3，独立分支 feature/bank-off。仅提交本目录。tasks.json 同时作为逐题明细和接入清单，UTF-8 数组，每题一行。按 status == ready 取 40 项，原 7 题沿用公共映射。coverage.csv 统计原 7 项与新增 40 项，10 个专项至少 3 项。OFF-04 和 OFF-12 各有 3 项 review，禁止当作自动分或零分。未运行模型、在线裁判、原生 Office、真实通信或付费测试。

## 运行

在主仓库或工作树根目录执行。Windows CPython 3.13 x64，使用本机现有的逐题验收/pkg、deps4 内 openpyxl、python-docx、python-pptx、lxml、Pillow、PyMuPDF。勿切换到其他 ABI 的虚拟环境。

```powershell
Push-Location research/domains/OFF
python -B -X utf8 -m unittest -v test_off
python -B -X utf8 -c "import adapter; print(adapter.selftest('off-wt-backward-enronfuse-700'))"
Pop-Location
```

总控请用独立 Python 子进程按绝对路径加载 adapter.py，不以提交目录作 Python 搜索路径。prepare(id, Path) 接受空目录，写入输入并返回原任务文本和本地交付约定。grade(id, Path) 从受信快照重读，返回 score 和 detail。selftest(id) 在领域开发/OFF 临时目录检查正反例，失败抛异常。只给作答方开放本题作答目录，隔离共享资料、判分源码及上游解答。不要执行作答文件。环境缺件、指纹变动和依赖错误需报运行失败。单题只接受指定产物及原输入，额外文件会失败。build.py 会重建本目录 tasks.json，仅供领域维护，集成测试无需运行。

默认以仓库父目录为资料根，SHU_OFF_BASE 可覆盖。完整执行依赖以下本机只读材料，公开仓库不含素材。

- 题库说明/专项题库初版/分领域/办公与白领工作 的 CSV 定位原题和 URL。题库说明/逐题验收 的 raw、extras.json、office5，选题实证/上游快照 的 WordEval 压缩包，以及首轮筛选/复核/证据 的 trees.json 提供原件、参考和语料索引。
- 领域开发/OFF 存放 WorkBench 固定版本 49c7dfd00c03d384ec59ea57374f50b766aa5613 的 data/processed 下 calendar_events.csv、emails.csv、analytics_data.csv。PDF 对账的 employees_backup.pdf 与 employees_current.xlsx 来自原题 Dockerfile 指向的 XuandongZhao/skillsbench-files/main/pdf-excel-diff。DocVQA 的 docvqa.json 与 doc0.jpg 至 doc9.jpg 来自 pixparse/docvqa-single-page-questions 的 default/train 前十行，按 question_id 选择 4 份不同扫描件。可变上游由输入和答案指纹锁定。仅限按各上游许可使用，未授权再分发。
- 领域开发/OFF/examples 保存六份独立参考文件。388 由快照自带的生成器在隔离路径生成，去掉无用 pandas 导入并调整输出位置。其余五份由本次按原材料及量表编制，均仅验证预检流程，不代表官方满分或人工审核。生成器不随作答素材发放。原始量表不交给作答方。

## 判分边界

逐题的 source_id、版本、素材计数和指纹、输出名、判分入口、结果见 tasks.json。原始题面和参考只通过 sources.bundle 在受信侧解析。除特别说明，自动检查为严格二值文件契约，非原榜单复现。原生 Office 渲染和跨模型稳定性尚未验证。高度等价的重排版、公式改写或 XML 重写可能被拒，应保留争议提交供复核。

- OFF-01 取已有复判证据的 WTM 700、1292、2574。对照参考工作簿的公式、目标区和非目标内容、样式、合并区域、工作表、条件格式及媒体。两道算术题按输入独立重算，有缓存时必须一致。无缓存时校验公式结构。忽略打印机配置。2574 须保留原图，直接另存丢图会失败。
- OFF-02 与 OFF-08 的 WordEval 核对可解析性、正文、排序、样式、书目 XML、关系与嵌入文件。7c183bdcd584 按引用体例与书目更新归入 OFF-08，避免重复。OFF-03 用 PPTC 会话全部指令和既有回放，移除新增页生成初始输入，固定 ZIP 时间。33 回放原表格覆盖正文，参考依题意改为右侧表格。检查标题、字号、样式、背景、位置、表格及对象。原有嵌入表题不重复登记。
- OFF-05 以固定哈希的 SkillsBench 官方表单脚本在独立临时目录计算当天参考。严格比较文字位置和渲染，跨午夜需重跑。对账报告核对增删改中原题要求的删除与修改项。OFF-06 票据逐行核文件名、日期、金额和表结构，公式以原文和纠错顺序比对，DocVQA 只接受原始备选文本。
- OFF-07 按 KramaBench 原答案检查并单独要求完整来源路径集合。来源清单不能证明推导过程。OFF-08 引用题采用原题官方测试的全部假标题，匿名题从原始规则逐页检查已知标识、作者字段、邮件链接、文本与低分辨率渲染保留。未覆盖未知身份线索，不能用作现实匿名保证。
- OFF-09 将原归 OFF-07 的 en/154 和 en/372 按实际移动与改名任务归到本专项。中英 154 保留近重复。文件路径和内容逐字节比对，另验报告配对和日志。原量表的说明文质量仍需人工复看。372 源文件状态与量表写法不同，题面明确映射。
- OFF-10、11 均为 WorkBench 离线工具任务。只接收 JSON 操作，不执行代码。依据第三方 outcome 匹配操作并在内存模拟更新、删除或计算绘图序列，核验最终状态。绘图考查工具参数与数据，不评美观或图片质量。
- OFF-04、12 用 prepare 出题。受信评审端调用 blind.inspect_delivery(id, path) 获取自动结构预检和 submission 指纹，以 blind.rubric(id) 原顺序匿名展示给评审，blind.record(id, path, submission, decisions) 接收逐项布尔值并核对指纹，人工命中项与自动检查分栏。grade 拒绝 review。121 个原始量表项均保留。WS:cn/276 的五份报告标称合计 607000 元，分项只有 475000 元，复核差额 132000 元，不应强求原分项凑足 100%。cn/29 的 29 元档保本量表近似 1728 件，严格向上取整为 1729 件。

## 暂停和复查

保留共享原题和历史证据，不修写公共登记。WT:Backward_EnronFuse.1328（enron-1328）透视参考有题外要求，AD:workspace/UserTask18（workspace-18）参考日期错误。另发现 WT:Backward_EnronFuse.1933 的参考标 A1000:A1002，A1003 仍有值。三题均未接入。既有 396 条候选继续保留，本轮没有按难易度、技能调用或历史分差删题。

离线验收以 validation 为准。missing 是空目录，unchanged 是仅原件，empty 是零字节，copy 是原件改名，wrong 是改错内容，wrong_target 是破坏公式或条件格式。目录型任务以空目录、原样目录及损坏单文件验证。盲评 lane 的 true 仅表示参考能进入评审，人工分为空。下一步由总控接入 ready 清单，人工评审另走独立队列。
