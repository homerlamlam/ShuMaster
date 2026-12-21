from grab import *
from collections import Counter
a=tab('748题逐题复验.csv');q=tab('判分问题复核.csv')
c=Counter(r[7]for r in a);m=Counter(r[8]for r in a)
good=c['保留可复判'];eng=m['工程对照'];waiting=c['保留待适配']
assert good==19+eng and len(q)==71
totals=f'748 题分布于 8 个领域的 46 个专项。{good} 题保留可复判（{eng} 道工程题、19 道视频答案题），47 题保留待复核，{waiting} 题保留待适配，19 题因占位证明暂停单独计分。'
issues='、'.join(r[4]for r in a if r[8]=='工程对照未通过')
domains=[]
for d in dict.fromkeys(r[0]for r in tab('68专项逐题复验.csv')):
 subset=[r for r in a if r[0]==d]
 domains.append('| '+d+' | '+str(len(subset))+' | '+' | '.join(str(sum(r[7]==x for r in subset))for x in ['保留可复判','保留待复核','保留待适配','暂停单独计分'])+' |')
report=f"""# 薯大师第三、四阶段复验 · 2026-12-21

[逐题浏览](本轮验证.html) · [本批明细](748题逐题复验.csv) · [专项汇总](68专项逐题复验.csv) · [判分问题](判分问题复核.csv) · [全量状态](1342题最新状态.csv)

{totals} 其余 22 个专项本批没有遗留题。全量仍为 1,342 题，原 13 题全部保留。未新增正式题、未调用真实模型、未推送或发布。

| 领域 | 本批 | 可复判 | 待复核 | 待适配 | 暂停计分 |
| --- | ---: | ---: | ---: | ---: | ---: |
{chr(10).join(domains)}

## 哪些结果可以复用

- 工程题在空工作区与参考解两种条件下执行原测试。以参考程序退出成功、断言全通过且未交付对照未全过作为本机可复判标准。视频题要求空交 0、原参考 1。两种证据均不代表模型效果或正式入库。核对原视频播放与授权仍是独立环节。
- 在 185 道工程题中，{eng} 题对照通过，{m['工程对照未通过']} 题对照未通过（{issues}），{m['测试发现']} 题仅发现测试，{m['入口受阻']} 题入口受阻。97 道项目题中，96 道核对了固定提交的目录，1 道仅提供镜像。目录核验没有签出全部项目。优先补足项目源文件、独立依赖和构建夹具。
- 本地采用 [QEMU](https://www.qemu.org/download/) 的 [Windows 构建](https://qemu.weilnetz.de/w64/) 和 [Alpine](https://dl-cdn.alpinelinux.org/alpine/v3.22/) 内存系统。下载包比对发布方 SHA512，APK 对照仓库索引摘要，未另做完整签名链验证。模拟 CPU，不挂载主机磁盘及共享目录，不配置外网，仅有 lo，来宾普通用户执行。按批次启动，各题有独立工作目录，同批共用来宾内核。路径映射、预装依赖、外层超时调整未改变测试断言。环境不等同于上游容器。异步任务原 5 秒限时失败，不放宽原断言。价格表下载在离线环境失败，不填模拟价格。
- 本机三个 Office COM 接口指向 WPS。392 份候选文件中，361 份直接打开，9 份先检查嵌套工作簿，12 份副本先移除外部模板，10 份含外链或嵌入对象的文件保持隔离。另有 18 份 PPTC 新建演示稿可重开，图片可能为占位，8 个编辑会话缺底稿。183 道办公交付题中 PDF 合计渲染 3,947 页，只核可读性，未替代内容评审。
- WordEval 的 35 对文档均重复导出参考 PDF。以灰度差至少 12 计算像素变化，尺寸或页数不一致按完全不同记录。34 对可区分，剩余 1 对核对图表首个数值轴的 minorGridlines。图表属性与渲染证据单列。Microsoft Office 原生复核尚缺。
- Lean 3.42.1 与项目指定 mathlib 在隔离系统中编译，4 道原证明无占位警告，19 道 sorry 不能当作证明。SciCode 仅查参考数组序列化往返、形状和数值扰动，未运行候选程序。44 道图表题使用预览对照，未做语义评分。
- [ScienceAgentBench](https://github.com/OSU-NLP-Group/ScienceAgentBench/tree/cc87b58cddf3954673c8ed29ac0d5a4a081b5d00) 已按项目说明取得正式材料包。8 道题按原表文件名定位，未切换到其他版本样本。6 个视觉判分器暂停，1 个数值判分对照用 NumPy 替代 Torch 类型转换，1 个 CSV 原判分器另加人员集合与表头检查。原工程判分链接保留作历史溯源，实际脚本和哈希见 sabfinal5.log 及 linux5/sab5.zip 内 benchmark/eval_programs。
- 12 道修复题实读锁定的音视频及参考数据，43 道组装和排序题对应两个数据集的匿名元数据请求均返回 401，仅保留脚本检查。另有媒体环境、模型裁判、行程价格、动作状态回放等限制详见逐题表。OfficeQA 仍待授权。
- 另查 71 题。2 道原回归清单为空的工程题补用同提交测试，7 道 SQL 用独立内存副本复验，6 道原表格题补查区域外改写和多余工作表。16 道交通限制、13 道空动作题回归通过，仍暂缓单独评分。19 道交付物缺失或受阻继续暂缓。8 道工作簿重算后经原判分器复判，参考和重算另存均得 1，空表与未修改文件均得 0。补查独立列示，未覆盖官方成绩。

## 本机复跑

在本目录使用 PowerShell。只从已落盘日志重建清单并验证离线界面，无需重跑模型。

```powershell
python -B -X utf8 report5.py
python -B -X utf8 check5.py
```

各题文件记录列列出证据位置。工程证据依次取 collection、realB 到 realH 的最后一次适用结果，视频取 media 后再取 retryMedia，初次失败日志也保留。早期调试日志不参与统计。复核 Linux 时使用对应的本地脚本与缓存，例如 batchH.py、leanB.py、av5.py、avretry5.py、pair5.py。来宾仅用于离线复核，部分宿主构建步骤可能检查缓存和下载依赖。文档检查脚本为 native5.py、safe5.py、render5.py、formats5.py、officePP5.py、ppfix5.py、round5.py、wt5.py，重跑会操作 WPS 及项目副本。问题复核脚本为 fix5.py、guard4.py、controls5.py、sabfinal5.py。日志和上游附件仅在本机使用。
"""
P('复验说明.md').write_text(report,encoding='utf8')
note=f"""## 2026-12-21 · 隔离运行与办公复验

[专项页面](../题库说明/逐题验收/本轮验证.html) · [结果和复跑](../题库说明/逐题验收/复验说明.md)

{totals} 另查 63 道旧问题和 8 道工作簿。QEMU 断网 Linux 已跑通，WPS 兼容验证与 Microsoft Office 分开。正式题库未变，原 13 题保留，零新增模型调用。下一步补工程项目级依赖、Microsoft Office 复核和素材权限。
"""
for file in ['STATUS','ITERATIONS']:
 p=P('../../ShuMaster-DevNotes')/(file+'.md');s=p.read_text(encoding='utf-8-sig')
 if note.splitlines()[0]not in s:
  if file=='STATUS':s=s.replace('\n','\n\n'+note,1)
  else:s=s.rstrip()+'\n\n'+note
  p.write_text(s,encoding='utf-8-sig')
print(totals)
