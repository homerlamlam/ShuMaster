from rules import *
env=json.loads(read(T/'本机环境.json'))
labels={
'SCI':'信号周期提取|影像聚类|波形定位|环境归因|物理仿真|单位归一|论文复现|数值算法|序列预测',
'MED':'音画处理|镜头选取|时序还原|素材重组|语音转写|事件识别|三维转换|动画工程|图表重绘',
'SEC':'离线检测|清单核对|隐私保护|授权边界',
'IND':'几何测量|参数制图|运动仿真|约束调度|潮流计算|能耗控制|设备诊断|车间排程|批次控制',
'FIN':'披露取证|多表核算|工作簿恢复|发票核查|冲击分析|风险计算|金融文本|规则计算',
'OFF':'表格操作|文档编辑|演示编辑|资料归纳|文件校对|页面识别|检索查证|引文核对|文件管理|协作操作|业务分析|职业交付',
'DEV':'实现与解析|构建迁移|缺陷修复|前端渲染|查询与事务|性能优化|语言移植|计算复现|工具配置|技能对照',
'MAT':'优化建模|路线调配|离散分配|布局优化|证明检查|动作规划|行程安排'}
tags={f'{k}-{j:02d}':s for k,t in labels.items()for j,s in enumerate(t.split('|'),1)}
assert set(tags)==set(topic)
def records():
 for c,area,sub,i,state,z,ab,df,w,u,p in sbrows():
  yield ['SB',src['SB'][1],i,area,c,sub,'任务',sub+' · '+i,w,u,link('SB','tasks/'+i+'/task.md'),state+('，'+z if z else ''),p]
 yield from itertools.islice(csvrows(F/'全部逐题与样本.csv'),1,None)
def clean(t):return ' '.join(t.split()).strip('；。，')
def textcap(t,n=100):return t[:n].rstrip()+'…' if len(t)>n else t
def join(*a):return '。'.join(dict.fromkeys(clean(x.replace('；','，')) for x in a if x))+'。'
def relate(uid,x):
 dup=Z['dup'].get(uid,'');same=Z['same'].get(uid,'')
 near,sim=Z['near'].get(uid,('',''))
 r=[]
 if dup:r.append('同材料与答案重复，代表题 '+dup)
 elif same:r.append('同规范文本 '+same)
 if near:r.append('近似 '+near+'（'+str(sim)+'）')
 if x[1] and fam[x[1]]>1:r.append('关联组共 '+str(fam[x[1]])+' 条')
 if uid not in tested:r.append('未作近似文本比较')
 if not r:r=['在已比较范围无命中']
 return '，'.join(r),dup,same,near,sim
@lru_cache(None)
def probe(keys):
 return '、'.join(a+' '+env.get(a,'未核') for a in dict.fromkeys(keys.split())) or '无统一的本机可测项'
def title_tag(k,i,c,x,kind):
 a=x[8]
 if k=='SB':
  a='原题开关对照' if x[7] else '上游任务'
 elif k=='WE':a='组合操作' if a=='compositional' else '单项操作'
 elif k=='SS':a='区域级' if a.startswith('Cell') else '工作表级'
 elif k=='TAT':a={'arithmetic':'计算','count':'计数','span':'单段取值','multi-span':'多段取值'}.get(a,a)
 elif k=='SCI':a='分步编程'
 elif k=='CM':a=('按要求修改' if i.startswith('customized') else '原图复刻')+' / '+a
 elif k=='CAD':a='参数编辑' if kind=='任务' else ('模型生成' if i.startswith('Code/') else '几何问答')
 elif k=='SP':a='只读 SQL'
 elif k=='EV':a='函数断言'
 elif k=='WT':a='公式恢复'
 elif k=='FL':a=i.split('/')[0]
 elif k=='CF':a=i.split('/')[0]
 elif k=='FV':a=i.split('-')[1]
 return tags[c]+(' / '+textcap(a,65) if a else '')
demand=['E0 技术或素材样本','E1 有明确任务场景','E2 有真实材料或职业背景','E3 有外部问题记录']
values=[4,10,16,19]
diag={'SP':'有自然语言查询和参考 SQL，能单测语义正确性，不能覆盖完整数据库工作流','EV':'有函数说明与断言，可定位实现错误，未覆盖工程交付','NL':'有建模目标和约束标注，可核建模步骤，尚未验证完整求解链','TAT':'有表文与参考答案，能核取证或量纲，单问答不足以证明完整财报交付'}
atomic={'FL':'这是单句转写对照，未给出独立配音或多步交付，音频只核到分包','SO':'离线分组由目录重建，缺官方逐组对应及独立工作指令','OD':'页面标注可测识别精度，缺独立工作指令和成品验收','TA':'判例标注可核局部范围，尚缺独立、可分发的脱敏工作任务','DC':'原网页与截图是对照素材，缺独立操作指令，原站素材权利未核','CAD':'本轮仅有几何样本索引，未核原图和独立交付要求','CF':'这是子集中的单条基础样本，未验证独立工作交付'}
conf={'GIF':'只定义数据集或预测配置，未形成具有独立输入、目标和验收的任务','GR':'定义电网仿真环境，缺固定情景、动作目标与独立验收','BO':'建筑仿真配置未指定独立控制要求和验收边界'}
nc={'CF','FB','OR','DA','PR','OD'}
special={'WS':'同号中文与英文同组','CM':'同图的复刻和修改同组','SK':'同一技能多批次同组','TAT':'同一表文材料同组','WE':'同一输入文档同组','FL':'同一语句多语言同组','SS':'编号前缀仅供复查'}
queues=['优先复核','条件保留','评审另列','专项诊断','限用分流','材料或配置','指令缺失','证据不足','归类不符','对照不成立','确认重复']
def decide(a):
 k,name,i,area,c,sub,kind,title,why,use,url,pos,alt=a
 uid=k+':'+i;x=X[uid];fact,group,issue,hard,_,brief,entry,hist,extra,fp,mat,_,size,struct=x
 lic,lf,method,fp0,need,keys,lev,grade,rep,explain=cfg[k]
 tie,dup,same,near,sim=relate(uid,x)
 limited=k in nc or (k=='FV' and i.startswith(('reconstruct-footage-','reconstruct-visual-')))
 lp='限研究或非商业' if limited else ('条款待确认' if k in ('KRA','GD') else ('需核原项目或材料' if k in ('SW','MS','SK','WT','AV','PP','TA','TB','SO','NL','WB','AD','GR','BO','GIF','SB') else '有数据条款，附属权利另核'))
 if k=='FV' and limited:lic='本题第三方素材限非商业学术研究与评测'
 if k=='SAB' and i in {'3','32','46','53','54','84'}:
  lic=('matminer' if i=='3' else 'rasterio')+' 改编题沿用原许可，另核附件';lp='需核原项目或材料'
 if k=='EV' and i.startswith('MBPP/'):lf='hf-MB'
 if k=='CF' and kind=='样本':fp0='CFBenchmark-basic/src/CFBenchmark.py'
 if k=='CAD' and kind=='样本':
  method='问答标注比对' if i.startswith('QA/') else '原模型索引，未确证独立评分入口'
  fp0='QA/scoring/qa_score.py' if i.startswith('QA/') else ''
  grade,rep,explain=5,3,3
 if k=='SB':
  if hist:grade=13
  if '有差异' in fact:grade=10
  if '测试定义 0' in fact:issue=join(issue,'未检出普通测试函数，复核动态入口');grade=7
  if '输入树 0' in fact:issue=join(issue,'须确认输入由镜像构建或动态生成')
  if extra:keys+=' '+' '.join(t for t in extra.split(',') if t.isidentifier())
  if brief and not struct:title=title+' · '+brief
 if k=='SS':
  if '同字节，须' in issue or '偏离默认' in issue:grade=8
  elif '宏' in issue:grade=9
  elif '只有一组' in issue:grade=11
 if k=='WE' and extra=='atomic':rep=6
 if k=='MS' and 'f2p_tests' in issue:grade=7
 if k=='TAT' and extra in ['span','count']:rep=4
 if k=='CM' and i.startswith('direct'):rep=6
 if k=='CF' and kind=='样本':rep=3;grade=6;lev=0
 if kind=='评审':grade=min(grade,6)
 if struct:grade=min(grade,6);rep=min(rep,3);explain=min(explain,3)
 if hard and (struct or k=='SS'):grade=0;rep=0;explain=0;lev=0
 if hard and uid=='SB:financial-modeling-qa':lev=0;rep=0
 if near or (same and k!='CM'):rep=max(0,rep-1)
 if dup:rep=0
 d=values[lev] if not (hard and (struct or k=='SS')) else 0
 if not d:ev='无足够题面'
 else:ev=demand[lev]
 total=d+grade+rep+explain
 entry=entry or fp0
 sourceproof=link(k,lf)
 scorelink=link(k,entry)
 local=probe(keys)
 nextstep=join(issue,need)
 remark=title_tag(k,i,c,x,kind)
 if k=='AV' and entry.endswith('judge.py'):method='分题 judge.py，需区分脚本指标与模型评审'
 if struct:depth='结构或索引'
 elif hard and k=='SS':depth='字段已核，指令空'
 elif k=='CF' and i.startswith('信息安全合规'):depth='题目类别与评审字段'
 else:depth='题面或任务字段'
 if hard:
  queue='指令缺失' if k=='SS' else ('证据不足' if struct else ('归类不符' if i=='financial-modeling-qa' else '对照不成立'))
  rule=hard.replace('实测奇偶','要求计算奇偶')
  nextstep={'指令缺失':'仅等上游补齐原始指令，不自拟题面','证据不足':'保持隔离，仅在明确为纯离线防御后复核','归类不符':'保留历史记录，待重核专项归属','对照不成立':'保留原题出处，退出同条件开关对照'}[queue]
 elif dup:
  queue='确认重复';rule='与 '+dup+' 的题文、表格、段落、答案和尺度一致，仅保留该代表题';nextstep='关联代表题，不重复计权'
 elif kind in ('样本','配置') and k not in diag:
  queue='材料或配置';rule=(atomic if kind=='样本' else conf)[k]
  if limited:rule+='，且有研究用途限制'
  nextstep='保存原始索引供复查，等待上游有独立要求的任务'
 elif limited:
  queue='限用分流';rule=lic+'，本轮通用候选暂不纳入，保留研究索引';nextstep='若明确用途符合原条款或取得相应授权，可重新复核'
 elif k in diag:
  queue='专项诊断';rule=diag[k]
 elif kind=='评审':
  queue='评审另列';rule='成果需要量表或独立评审，单独保留，不与确定性判分混算'
 else:
  blockers=[]
  if grade<10:blockers.append('判分证据不足 10 分')
  if total<36:blockers.append('静态分低于 36')
  if k=='SB' and (issue or not hist):blockers.append('本机一致性待核')
  if k=='SS' and ('宏' in issue or '偏离默认' in issue or '同字节，须' in issue):blockers.append('特殊工作簿条件须单独核对')
  if k in ('MS','SW','SK','WT','AV','CM','KRA','GD','FV','SAB','TB','PP'):blockers.append('原项目、附件或隔离环境须先核实')
  if k=='AD':blockers.append('仅限模拟授权环境')
  if k=='WE' and extra=='atomic':blockers.append('单项编辑的覆盖有限')
  if near or (same and k!='CM'):blockers.append('先核近似题差异')
  queue='条件保留' if blockers else '优先复核'
  rule=('交付目标可辨，'+'，'.join(blockers)) if blockers else '有明确交付和可核的评分入口，达到优先线，先核判分一致性'
 keep='保留' if queue in queues[:4] else '淘汰'
 context=''
 if k in ('AD','WE','TAT','KRA','WS','WB','GD','AV','PP','MS','CAD','SS','NL','SP','SK','TP','SW') and keep=='保留':
  context='任务摘记「'+textcap(clean(title),70)+'」'
 if keep=='保留':
  reason=join(context,why,rule,fact,issue)
  if near or (same and k!='CM'):nextstep=join('复核相似项，按材料和交付去重',nextstep)
 elif hard or dup:reason=join(rule,fact)
 else:
  context='条目「'+textcap(clean(title),68)+'」'
  reason=join(context,why,rule,fact)
 return [uid,keep,queue,total,reason,area,c,sub,remark,name,k,i,kind,clean(title),why,use,ev,d,grade,rep,explain,depth,fact,lp,lic,sourceproof,method,entry,scorelink,need,local,group,fam[group] if group else '',tie,dup,same,near,sim,'已比对' if uid in tested else '未覆盖',nextstep,url,pos,alt,hist,fp,mat]
head='唯一编号|结论|去向|静态分（55）|逐题结论依据|一级领域|专项编号|二级专项|能力标签|第三方题库|来源代码|原题ID|原类型|题目摘记或样本特征|原选题理由|能够检验什么|需求证据|需求（25）|判分（15）|代表性（10）|解释（5）|核查深度|本题证据|使用边界|项目或数据声明|声明出处|评分方法或参照|入口或原命题|判分或参照出处|运行前提|本机静态检查|关联组|组内条数|重复与近似|代表题|同文本参照|最近相似题|余弦相似度|近似文本筛查|下一步|原题来源|原始定位|关联来源|历史参照不计分|规范文本指纹|材料或关联键指纹'.split('|')
def build():
 stats=collections.defaultdict(C);seen=set()
 web=[];shared=[];idx={};dup_rows=set()
 def ref(values):
  if values not in idx:
   idx[values]=len(shared);shared.append(values)
  return idx[values]
 with ExitStack()as ex:
  full=writer(ex,'全量逐题结论.csv',head)
  work=writer(ex,'工作任务与评审结论.csv',head)
  kept=writer(ex,'保留清单.csv',head)
  first=writer(ex,'优先复核.csv',head)
  pair=writer(ex,'重复与近似对照.csv',['题目甲','题目乙','命中依据','余弦相似度','处置'])
  for u,v in Z['dup'].items():
   pair([u,v,'题文及材料和答案相同','','淘汰甲，代表题为乙']);dup_rows.add(tuple(sorted((u,v))))
  for u,v in Z['same'].items():
   key=tuple(sorted((u,v)))
   if key not in dup_rows:
    pair([u,v,'规范文本一致','','待对照材料，不据此删除']);dup_rows.add(key)
  for u,v,s in Z['pairs']:pair([u,v,'题文近似',s,'人工复核差异，不据此删除'])
  for a in records():
   r=decide(a)
   u,b,q,t=r[:4];k=r[10];c=r[6];kind=r[12];x=X[u]
   assert len(r)==len(head) and u not in seen and u in X,u
   assert topic[c][0]==r[5] and topic[c][2]==r[7],(r[5:8],topic[c][:3])
   assert all(r[z] for z in [4,8,13,14,15,22,24,25,26,30,39,40]),(u,[(z,v)for z,v in enumerate(r) if not v])
   assert sum(r[17:21])==t and all(0<=v<=mx for v,mx in zip(r[17:21],(25,15,10,5)))
   seen.add(u);full(r)
   iswork=kind in ('任务','评审','待核')
   if iswork:work(r)
   if b=='保留':kept(r)
   if q=='优先复核':first(r)
   for key in (k,c,'*','领域'+r[5],kind,'工作' if iswork else '附属'):
    s=stats[key];s['总数']+=1;s[b]+=1;s[q]+=1;s['任务型保留']+=int(q in queues[:2]);s[r[21]]+=1;s[r[23]]+=1;s[r[16]]+=1;s['近似']+=int(u in Z['near']);s['同文']+=int(u in Z['same']);s['已比对']+=int(u in tested)
   # The same individual reasoning is retained in the offline reader. Share repeated evidence URLs and environments.
   sh=ref(tuple(r[j] for j in [23,24,25,26,27,28,29,30]))
   web.append([u,c,queues.index(q),t,kind,r[13],r[4],r[15],r[8],r[16],r[17:21],r[21],sh,r[31],r[33],r[39],r[40],r[41],r[43],r[35],r[36]])
  assert set(X)==seen
  assert not any(Z['dup'].get(v) for v in Z['dup'].values())
  metrics=['总数','保留','淘汰','任务型保留']+queues+['限研究或非商业','已比对','近似','同文']
  def vals(key):return [stats[key][z] for z in metrics]
  bysrc=writer(ex,'来源汇总.csv',['来源代码','第三方来源']+metrics+['证据范围','使用条款提要','声明出处','判分方式或参照','判分或参照链接（分题见明细）','运行条件','本机探测','上游主页','原目录数据版本','项目核查版本'])
  base_score=writer(ex,'复核/证据/各来源静态评分起点.csv',['来源代码','题库','需求证据档','需求','判分','代表性','解释','来源依据范围'])
  for k,row in src.items():
   lev,gd,rp,xp=cfg[k][-4:]
   if k!='OQ':base_score([k,row[1],demand[lev],values[lev],gd,rp,xp,row[8]])
   lic,lf,method,entry,need,keys=cfg[k][:6]
   if k=='FV':lic+='，其中 8 题第三方材料有研究用途限制'
   if k=='SAB':lic+='，特例见逐题明细'
   bysrc([k,row[1]]+vals(k)+[row[8],lic,link(k,lf),method,link(k,entry),need,probe(keys),row[10],row[11],dirs.get(k,[''])[0]])
  bytopic=writer(ex,'68专项汇总.csv',['一级领域','专项编号','专项名称']+metrics+['任务候选覆盖情况','专项目的','验收依据'])
  for c,row in topic.items():
   sm=stats[c]
   st='有优先复核题' if sm[queues[0]] else '有条件保留题' if sm[queues[1]] else '仅评审或诊断' if sm['保留'] else '本轮暂无保留'
   bytopic(row[:3]+vals(c)+[st,row[11],row[12]])
  byarea=writer(ex,'8领域汇总.csv',['领域']+metrics+['有任务候选的专项数','专项总数'])
  for ar in dict.fromkeys(t[0] for t in topic.values()):
   lst=[c for c,v in topic.items() if v[0]==ar]
   byarea([ar]+vals('领域'+ar)+[sum(stats[c]['任务型保留']>0 for c in lst),len(lst)])
 assert stats['*']['总数']==143752
 (T/'分流统计.json').write_text(json.dumps(stats,ensure_ascii=False,indent=1),'utf8')
 web.sort(key=lambda r:(r[2],-r[3],r[1],r[0]))
 meta=dict(topics={k:t[:3] for k,t in topic.items()},sources={k:v[1] for k,v in src.items()},queues=queues,counts=stats['*'])
 blob=gzip.compress(json.dumps([shared,web],ensure_ascii=False,separators=(',',':')).encode(),compresslevel=3,mtime=0)
 (T/'检索数据.gz').write_bytes(blob)
 (T/'检索配置.json').write_text(json.dumps(meta,ensure_ascii=False),'utf8')
 print('all',stats['*']);print('work',stats['工作']);print('aux',stats['附属']);print('bytes',len(blob))
 print('priority',[(k,stats[k][queues[0]]) for k in src if stats[k][queues[0]]])
 print('no task',[(k,stats[k]['保留']) for k in topic if not stats[k]['任务型保留']])
if __name__=='__main__':build()
