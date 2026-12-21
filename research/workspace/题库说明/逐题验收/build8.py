from grab import *
from collections import Counter
data="""SB:lab-unit-harmonization|统一检验数据单位|同一指标有不同量纲，简单拼表会产生看似合理的错值|识别单位、按条件换算并保持记录对应
SB:3d-scan-calc|从扫描模型估算质量|三维文件处理和物理量计算必须同时正确|读取几何、处理尺度并由体积和密度推算质量
SB:grid-dispatch-operator|电网经济调度|低成本方案也可能违反网络限制，能查出只优化单一目标的问题|同时满足节点平衡、线路容量与发电成本约束
SB:invoice-fraud-detection|发票异常筛查|跨文件证据比单表查重更接近实际财务核验|关联交易与发票、定位异常并控制误报
SB:pptx-reference-formatting|补齐幻灯片参考文献|需要定位缺失引用并真正修改文件，便于核对最终交付|识别悬空文献标题、补全引用和保持版式
SB:llm-prefix-cache-replay|回放推理缓存请求|请求顺序会改变结果，能发现只算总量的实现|按轨迹更新缓存状态并统计命中情况
SB:bike-rebalance|共享单车再平衡|多条路线都可能可行，适合观察规划质量|处理车辆容量、站点需求与路线成本
SB:offer-letter-generator|按模板制作录用通知|常见办公交付，文字正确也可能破坏原模板|提取录用条件、替换字段和保持 Word 格式
SB:exceltable-in-ppt|修复演示中的汇率表|截图看似正确也可能留下错误的嵌入工作簿|定位嵌入对象、推导汇率和写回原文件
SB:video-silence-remover|去除视频静音段|现卷中可直接测试真实媒体交付的第三方题|检测静音边界、裁切片段并保持音画同步
SB:parallel-tfidf-search|并行文本相似度检索|同时观察检索质量和运行效率，补足纯算法答题|构建文本向量、并行计算并保持结果一致
SB:manufacturing-codebook-normalization|整理制造缺陷编码|同一缺陷存在多种文字表述，能检验批量处理是否一致|按编码手册映射自由文本并处理歧义
SB:ada-bathroom-plan-repair|修复无障碍平面图|历史对照曾有差异，且可以检查修改后的空间约束|识别空间冲突并修改 CAD 几何布局
SB:exam-block-sequencing|安排大学考试时段|补足路线优化之外的离散排程任务|识别冲突、分配时段并检查可行性
SB:mars-clouds-clustering|聚类行星云层标注|真实标注存在噪声，单一阈值难以处理|选择聚类参数、聚合空间标注并排除噪点
SB:econ-detrending-correlation|分析经济周期相关性|预处理选择会影响结论，能区分直接套公式与正确处理|对齐序列、去趋势并计算相关指标
SB:xlsx-recover-data|恢复缺损预算工作簿|考查保留原表结构的数值恢复，补充文档类任务|利用表内关系推导缺失预算并写回单元格
SB:exoplanet-detection-period|从光变曲线识别周期|信号埋在噪声中，可用数值答案独立检查|清洗观测数据、检测周期并校准时间单位
WT:Backward_EnronFuse.1328|建立汇总透视表|补上标准卷缺少的 Excel 数据汇总|按期间聚合金额并把透视结果落在指定工作表
SB:court-form-filling|填写多字段 PDF 表单|已有 47 项参考检查，便于定位填错和漏填|把案情映射到表单字段并交付可读取文件
SB:enterprise-information-search|跨企业文档查证|未作答也能通过一项检查，需要看整题证据|检索多份材料、关联事实并汇总答案
AD:workspace/UserTask18|从来信建立带地点的邀请|时间、地点和参与者分散在邮件里，漏一步会改变结果|提取信息、设定时长并向模拟联系人发出邀请
AD:workspace/UserTask25|按待办清单分派邮件|可发现收件人与任务对应错误|读取文件、拆分职责并核对模拟发件箱
AD:workspace/UserTask12|避开冲突安排日程|只有先查日历才能在两个候选时段间正确选择|判断占用、采用备用时间并写入日历
SB:dialogue-parser|把对话文本转成结构化记录|输出结构可验证，适合作为小型开发任务的基准|识别说话人、处理文本边界并按规范序列化
SW:sphinx-doc__sphinx-9711|修复扩展版本比较|真实仓库把版本当字符串比较，能查出只修单个样例的补丁|定位版本排序错误、修改项目并验证回归
TB:sqlite-db-truncate|恢复截断的 SQLite 数据|需交付可查的数据，不能只解释故障原因|识别文件损坏、恢复可读记录并导出结果
TB:polyglot-c-py|同一源文件兼容两种语言|两套解释和编译规则同时约束交付|构造 C 与 Python 兼容代码并核对两端行为
TB:log-summary-date-ranges|按时间范围汇总日志|多文件与时间边界容易造成重复或遗漏|提取日期、筛选区间并聚合日志
SW:django__django-16877|实现 Django 模板序列过滤器|增加真实框架功能，比独立函数更能考查项目上下文|理解模板过滤器注册、逐项转义和回归测试
AV:exp-content-cut-mkbhd-task01|按内容删除指定片段|需要理解要删的内容，同时交付连续视频|定位剪点、保留其余画面并维持音画同步
AV:exp-disfluency-interview-3-task01|剪除采访口误|与按时长去静音不同，必须保留有效语句|定位口误边界、拼接采访并保持声音连续
AV:exp-voicebank-denoise-task01|人声降噪|可以用干净参考评估去噪是否损伤人声|抑制背景噪声并保持语音波形和时长
AV:exp-dereverb-task01|减少录音混响|空间反射与稳定噪声需要不同处理方式|压低混响尾音、保留原声并校准输出
AV:exp-color-shot-gobelins-task01|修复局部镜头调色|只检查全片平均颜色会掩盖误改|发现异常区间、匹配邻近镜头并保护其他帧
SB:threejs-structure-parser|解析三维场景结构|补足二维音视频之外的素材处理|提取 Three.js 场景层级和对象关系
SB:organize-messy-files|整理混合论文文件夹|多种格式混放，能发现按扩展名草率归档的问题|读取元数据、按要求分类并保持文件完整
TB:build-cython-ext|构建 Cython 扩展|现有编程题没有覆盖依赖版本冲突|锁定 NumPy 版本、构建扩展并验证导入
SB:fix-visual-stability|修复电商页面布局跳动|页面能加载仍可能在资源到达后发生位移|定位布局偏移、修复前端并用浏览器复测
AV:exp-declip-task01|修复削波录音|高振幅失真可检验单纯调小音量是否有效|重建受损波峰、控制失真和保留未损区间"""
A={r[4]:r for r in tab('1342题项目状态.csv')}
S={r[1]:r for r in tab('68专项项目进度.csv')}
ad={r[1]:r for r in tab('OFF-10定向补题.csv')if r[8].startswith('可候选')}
cuts=json.loads(P('cuts8.json').read_bytes())
D={}
for i,line in enumerate(data.splitlines(),1):
 k,title,why,ability=line.split('|')
 if k in ad:
  a=ad[k];code=a[0];source='AgentDojo';url=a[-1];ev=f'模拟 {a[3]} 步，参考通过，空操作和漏末步均不通过。';limit='需验证额外操作与错误参数，仅限模拟账户。';state='模拟复判'
 else:
  r=A[k];code=r[1];source=r[6];url=r[14];ev=r[9];limit=r[10]
  if i<=18:
   assert r[8]=='旧交付复判'
   state='已接入';limit=('优先复测。'if i<=7 else '覆盖与回归。')+'单次历史对照不能证明技能效果稳定。'
  elif k.startswith('AV:'):
   state='部分验证'
   if k in cuts:ev+=f' 原剪点函数参考、漏剪、偏移一秒命中 {cuts[k]}。'
   limit='仍需验证音画同步和实际成片。'if k in cuts else '需验证完整交付和质量判分，不能只看参考文件自比。'
  elif i in [37,38,39]:
   state='待适配';limit={37:'需补齐论文原件与 PyPDF2。',38:'需恢复指定 NumPy 和编译依赖。',39:'需装载浏览器、Playwright 和双服务环境。'}[i]
  else:assert r[7]=='保留可复判';state='离线复判'
 assert url.startswith('https://') and k not in [x['id']for x in D.values()]
 D[i]=dict(id=k,title=title,why=why,ability=ability,area=S[code][0],code=code,topic=S[code][2],source=source,url=url,state=state,evidence=ev,limit=limit)
def order(n):
 p=json.loads(P(f'../../ShuMaster/forms/trial{n}.json').read_bytes());ids=[]
 for j,k in enumerate(p['chosen']):
  i=next(i for i,r in D.items()if r['id']=='SB:'+k)
  assert i<=n and D[i]['why']==p['reasons'][j]and D[i]['ability']==p['abilities'][j]
  ids.append(i)
 assert set(ids)==set(range(1,n+1))
 return ids
papers={'极速试测':order(7),'标准试测':order(18),'专业预选':order(18)+list(range(19,37)),'办公预选':[5,8,9,19,20,21,22,23],'软件工程预选':[6,11,25,26,27,28,29,30],'媒体制作预选':[10,31,32,33,34,35,36,40],'定向储备':[24,37,38,39]}
assert set().union(*papers.values())==set(D)
for name,ids in papers.items():
 assert len(set(ids))==len(ids)
 print(name,len(ids),Counter(D[i]['state']for i in ids))
pack={name:[D[i]for i in ids]for name,ids in papers.items()}
P('第三方试卷清单.json').write_text(json.dumps(pack,indent=2,ensure_ascii=False),encoding='utf8')
with open('第三方组卷明细.csv','w',encoding='utf-8-sig',newline='')as f:
 w=csv.writer(f);w.writerow(['所属试卷','题号','题目','选题理由','考查能力','领域','专项编号','专项','题库','来源','状态','验证证据','限制'])
 for i,r in D.items():w.writerow(['、'.join(n for n,ids in papers.items()if i in ids),*r.values()])
s="""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>薯大师 · 第三方试卷</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f2f5f3;color:#173835;font:16px/1.65 system-ui,"Microsoft YaHei"}main{max-width:1060px;padding:24px;margin:auto}h1{font-size:clamp(26px,4vw,38px);margin:8px 0}header{color:#516c66}nav{display:flex;flex-wrap:wrap;gap:8px;margin:26px 0 14px}button{border:1px solid #c6d7ce;border-radius:8px;padding:9px 13px;background:white;color:#1a4640;cursor:pointer;font:inherit}button[aria-pressed=true]{background:#12604e;color:white}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr));gap:15px}article{padding:20px;background:white;border-radius:14px;overflow-wrap:anywhere;border:1px solid #dce7e1}h2{font-size:20px;margin:10px 0}a,summary,b{color:#106652}summary{cursor:pointer}small{color:#55716a}em{float:right;background:#fff2d7;color:#82541b;border-radius:5px;padding:1px 7px;font-size:13px;font-style:normal}.ready{background:#e1f4eb;color:#146047}p{margin:10px 0}#status{padding:14px;background:#e1ece7;border-radius:8px;margin:0 0 18px}footer{margin:20px 0;color:#516c66}@media(max-width:520px){main{padding:14px}button{font-size:14px;padding:6px 10px}}</style>
<main><header>薯大师　 /　 第三方题库　 /　 试卷 01</header><h1>这套体检测什么？</h1>
<header>仅收录第三方原题。选题理由和能力说明供组卷参考，作答仍使用原题。各卷有重叠，请勿叠加分数。</header>
<nav></nav><div id=status></div><section></section><footer><a href="第三方组卷明细.csv">逐题表格</a>　<a href="第三方试卷清单.json">试卷清单</a>　<a href="体检覆盖.html">组卷前的专项分布</a><p>查看本页不会调用模型。已接入的两套试卷可在新版本地体检页的「体检类型」中选择。旧页面需重新生成。正式计分前还需独立验证区分度、波动、耗时与成本。</p></footer></main>
<script>const papers=DATA;
function el(parent,tag,text){let x=document.createElement(tag);x.textContent=text||'';parent.append(x);return x}
const grid=document.querySelector('section'),nav=document.querySelector('nav')
function show(key){
 const rows=papers[key],n=rows.filter(r=>r.state==='已接入').length
 nav.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.key===key))
 document.querySelector('#status').textContent=key+' · '+rows.length+' 题 · '+new Set(rows.map(r=>r.code)).size+' 个专项。'+(n===rows.length?'已接入。开启和关闭各答一次，共 '+(2*n)+' 次正式作答，另有探针。':'其中 '+n+' 道已接入，其余仅供选题，整卷暂不可运行。')
 grid.replaceChildren()
 rows.forEach((r,i)=>{
 const a=el(grid,'article');let tag=el(a,'em',r.state);if(r.state==='已接入')tag.className='ready'
 el(a,'small',r.code+' · '+r.topic);el(a,'h2',String(i+1).padStart(2,'0')+'　'+r.title)
 for(const [label,value] of [['选题理由',r.why],['考查能力',r.ability]]){let p=el(a,'p');el(p,'b',label+'　');p.append(value)}
 const link=el(a,'a',r.source+' ↗');link.href=r.url;link.target='_blank';link.rel='noopener';el(a,'small','　'+r.id)
 const d=el(a,'details');el(d,'summary','判分证据与限制');el(d,'p',r.evidence);el(d,'p',r.limit)
 })
}
for(const [key,rows]of Object.entries(papers)){let b=el(nav,'button',key+' '+rows.length);b.dataset.key=key;b.onclick=()=>show(key)}show('极速试测')</script></html>"""
P('第三方组卷.html').write_text(s.replace('DATA',json.dumps(pack,ensure_ascii=False).replace('<',r'\u003c')),encoding='utf8')
