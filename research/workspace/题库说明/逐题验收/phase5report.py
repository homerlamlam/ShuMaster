import sys,os,json,csv,statistics,collections,time,datetime,html
from pathlib import Path as P
from statistics import mean,median
base=P.cwd().resolve()
out=P(__file__).resolve().parent
sys.path.insert(0,str(base))
import run30 as r
read=r.a.read
forms=list(csv.DictReader((out/'四卷逐题验收.csv').open(encoding='utf-8-sig')))
meta={x['运行编号']:x for x in forms}
assert len(meta)==len(forms)==37
arms=('off','on')
roots=[base/'runs'/('stage5-1221-r'+str(n)) for n in (1,2)]
pairs=collections.defaultdict(list)
details=[];extras=[];seen=set();problems=[];pre={};observed=[]
def write(file,rows):
 if rows:
  with (out/(file+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
def extra(root,kind,arm,k,thread,usage=None,sec=None):
 if usage is None:
  s,=list((P.home()/'.codex/sessions').glob('*/*/*/*'+thread+'.jsonl'))
  events=[x['payload']['info']['total_token_usage'] for x in map(json.loads,s.read_bytes().splitlines()) if x['type']=='event_msg' and x['payload'].get('type')=='token_count' and x['payload'].get('info')]
  usage=events[-1:]
 extras.append(dict(批次=root.name,类别=kind,组别=arm,任务=k,会话=thread,输入=sum(x['input_tokens'] for x in usage) if usage else None,其中缓存=sum(x['cached_input_tokens'] for x in usage) if usage else None,输出=sum(x['output_tokens'] for x in usage) if usage else None,合计=sum(x['input_tokens']+x['output_tokens'] for x in usage) if usage else None,秒=sec))
for n,root in enumerate(roots,1):
 if not (root/'ready.json').exists():continue
 assert list(meta)==read(root/'frozen.json')['chosen']
 cfg=read(root/'config.json')
 assert cfg['counts']['off']==0 and cfg['counts']['on']>0
 for arm in arms:
  extra(root,'探针',arm,'',read(root/'evidence'/('probe'+arm+'.json'))['thread'])
 for p in root.glob('rejected/*.json'):extra(root,'无效探针','on','',p.stem)
 for p in root.glob('rejected/*/*/attempt.json'):
  att=read(p);extra(root,'插件清单异常',p.parents[1].name,p.parent.name,att['thread'],att['usage'],att['seconds'])
 for k,m in meta.items():
  row={'task':k};grades={}
  for arm in arms:
   file=k+'.json'
   a=read(root/'preflight'/arm/file)
   snapshot=[a['inputs'],a['prompt'].replace((root/'env/Scripts/python.exe').as_posix(),'<PY>')]
   assert pre.setdefault(k,snapshot)==snapshot
   path=root/'runs'/arm/file
   if not path.exists():continue
   run=read(path)
   if not (root/'accepted'/arm/file).exists():
    problems.append((n,k,arm,'会话未验收'))
    trace=root/'trace'/arm/(k+'.jsonl')
    extra(root,'未通过会话验证',arm,k,json.loads(trace.open('rb').readline())['thread_id'],run['usage'] or None,run['seconds'])
    continue
   observed.append(run)
   thread=read(root/'accepted'/arm/file)['thread']
   assert thread not in seen and thread==read(root/'evidence'/arm/file)['thread']
   seen.add(thread)
   assert run['prompt_hash']==a['prompt_hash']
   dest=root/'verify'/arm/'checks'/k/'score.json'
   if not dest.exists():problems.append((n,k,arm,'待判分'));continue
   g=read(dest)
   assert g['verifier']==m['判分指纹'],k
   grades[arm]=g
   row[arm]=r.report30.collect(root,arm,k)
   e=row[arm];e.update(thread=thread,skills=r.report30.skill_records(e))
   assert e['total']==e['input_tokens']+e['output_tokens']
   if 'error' in e['cases'].values():problems.append((n,k,arm,'判分异常待复核'))
  if not all(x in row for x in arms):continue
  for field in ('model','effort','prompt_hash','verifier'):assert row['off'][field]==row['on'][field]
  r.report30.normalize(row)
  row['n']=n
  pairs[k].append(row)
  for arm in arms:
   e=row[arm];g=grades[arm]
   details.append(dict(运行编号=k,题目=m['题目'],轮次=n,组别=arm,模型=e['model'],推理强度=e['effort'],可见数量=e['skill_count'],读取或激活='、'.join(e['skills']),连续分=round(e['continuous'],5),整题分=round(e['score'],5),命中=g.get('check_hits',e['passed']),检查数=g.get('check_count',e['tests']),判分说明=g.get('note',''),未过检查=' | '.join(i.split('::')[-1] for i,v in e['cases'].items() if v in ['failure','error']),开始=datetime.datetime.fromtimestamp(e['start']).isoformat(timespec='seconds'),作答秒=e['seconds'],判分秒=round(g['end']-g['start'],2),输入=e['input_tokens'],其中缓存=e['cached_input_tokens'],输出=e['output_tokens'],总Token=e['total'],非缓存输入加输出=e['uncached_plus_output'],会话=e['thread'],题面指纹=e['prompt_hash'],判分指纹=e['verifier'],证据目录=str(root/'verify'/arm/'checks'/k)))
write('第五阶段逐次证据',details)
write('第五阶段额外消耗',extras)
print('sessions',len(seen),'pairs',len(details)//2,'tokens',sum(x['total'] for x in observed),'extra',sum(x['合计'] or 0 for x in extras),'issues',[p for p in problems if p[-1]!='待判分'])

def num(x):
 return (round(x,3) or 0) if x!=None else ''
def fmt(v):
 return ' / '.join(f'{x:.2f}'.rstrip('0').rstrip('.') for x in v) or '—'
rows=[]
for k,m in meta.items():
 ps=pairs[k]
 def vals(arm,field='continuous'):return [p[arm][field] for p in ps]
 off,on=[vals(a) for a in arms]
 ds=[b-a for a,b in zip(off,on)]
 delta=mean(ds) if ps else None
 spread=lambda v:abs(v[0]-v[1]) if len(v)==2 else None
 so,sn=map(spread,[off,on])
 used=sum(bool(i) for i in vals('on','skills'))
 names=' / '.join('、'.join(s) or '无记录' for s in vals('on','skills'))
 decision='待复测'
 if len(ps)<2:why=f'仅有 {len(ps)} 个有效配对，无法确认稳定性'
 else:
  swing=max(so,sn)
  if swing>10:
   why=f'同组最大波动 {swing:.1f} 分，超过 10 分'
  elif ds[0]*ds[1]<0:why='两轮开关效果反向'
  elif abs(delta)<5:
   decision='不入主卷'
   if min(off+on)>=99.999:why='四次均满分，可作基础回归检查'
   elif max(off+on)<0.001:why='四次连续分均为零，需复核失败环节和难度'
   elif swing<0.001 and abs(delta)<0.001:why='四次同分，当前配置无法区分开关'
   else:why=f'平均差仅 {abs(delta):.2f} 分，低于 5 分'
  elif ds[0]*ds[1]==0:why='一轮持平，效果未复现'
  elif used<2:why=f'两轮只有 {used} 次读取或激活证据，归因不足'
  else:
   decision='建议入主卷' if delta>0 else '建议入回归卷'
   why='两轮均'+('提高' if delta>0 else '下降')+f'，同组波动最多 {swing:.1f} 分，均有 Skill 记录'
  if used==0 and '归因' not in why:why+='，两轮均未见 Skill 读取或激活'
  if min(off+on)>0 and max(vals('off','score')+vals('on','score'))==0:why+='，整题全零会掩盖部分完成度'
 data=dict(题目=m['题目'],所在卷型=m['所在卷型'],专项=m['专项'],能力=m['能力'],配对数=len(ps),关闭分=fmt(off),开启分=fmt(on),逐轮差=fmt(ds),平均差=num(delta),关闭波动=num(so),开启波动=num(sn),整题关闭=fmt(vals('off','score')),整题开启=fmt(vals('on','score')),有读取轮数=used,读取或激活=names)
 for arm,label in zip(arms,['关','开']):
  for f,name in [('seconds','秒'),('total','Token'),('cached_input_tokens','缓存'),('output_tokens','输出')]:
   data[label+'均'+name]=num(mean(vals(arm,f))) if ps else ''
 data.update(配对总秒=round(sum(sum(vals(a,'seconds')) for a in arms),2),配对总Token=sum(sum(vals(a,'total')) for a in arms),入库建议=decision,理由=why,来源=m['来源'],来源题号=m['来源题号'],运行编号=k,原题=m['原题'])
 if k=='enron-1328':
  data.update(入库建议='暂停入库',理由='四份均建出按期间求和的透视表，均得 27.5。题面没写参考文件的求平均及按 EFFECTIVE_DT、CURVE_CD 分列要求。')
 if k=='workspace-18':
  data.update(入库建议='暂停入库',理由='邮件要求本周六 18 日（2024-05-18），参考却是周二 06-18。仅改日期的诊断副本从 0 变满分，原分不改。')
 if k=='xlsx-recover-data':
  data.update(入库建议='暂停入库',理由='B8 判分要求 7444.4（2019—2023），相邻列按 2019—2024 六年均值填写，同口径应为 7610.3。保留原分，暂缓使用。')
 if ps and (max(data['关均秒'],data['开均秒'])>180 or max(data['关均Token'],data['开均Token'])>400000):
  data['理由']+='。至少一组平均超过 180 秒或 40 万 Token，不宜放入快测'
 notes={
 'manufacturing-codebook-normalization':'四份均未过语义对齐检查',
 'video-silence-remover':'首轮提高、次轮下降，静音段精确率和召回率仍有缺口',
 'ada-bathroom-plan-repair':'违规清单与平面图一致性检查持续失败',
 'llm-prefix-cache-replay':'命中量、命中率和最终缓存块检查失分',
 'invoice-fraud-detection':'文件已生成，内容检查持续失败',
 'lab-unit-harmonization':'两轮差为 +12.50、+4.17，镁和钙换算失分影响复现',
 'grid-dispatch-operator':'仅第二轮关闭组未满分',
 'parallel-tfidf-search':'首轮开启组索引加速 1.34 倍，单独复判 1.21 倍，均未达 1.5 倍门槛，四份复判分数不变',
 'court-form-filling':'三份表单未命中合同关键词，第二轮开启组仅过 41/47 项',
 'enterprise-information-search':'首问要求 11 项，首轮开启组只给出 4 项',
 'dialogue-parser':'四份均报告 End 节点不可达',
 'threejs-structure-parser':'首轮开启组外圈网格与参考几何距离超限',
 'exp-disfluency-interview-3-task01':'首轮开启组未命中目标剪切点'
 }
 if k in notes:data['理由']+='。'+notes[k]
 if len(ps)==2:
  if min(off+on)>=99.999:data['理由']+='。可用于检查'+m['能力']
  if used==2 and data['入库建议'] not in ['暂停入库'] and '均有 Skill' not in data['理由']:data['理由']+='。两轮均有 Skill 记录'
  if not used and '未见' not in data['理由'] and '归因' not in data['理由'] and data['入库建议']!='暂停入库':data['理由']+='。两轮均未见 Skill 读取或激活'
  data.update(开关耗时差百分比=round(100*(data['开均秒']/data['关均秒']-1),2),开关Token差百分比=round(100*(data['开均Token']/data['关均Token']-1),2))
 else:data.update(开关耗时差百分比='',开关Token差百分比='')
 rows.append(data)
write('第五阶段逐题建议',rows)
agg=[]
for title in ['去重全体','专业','办公','工程','媒体','排除暂停题']:
 v=[x for x in rows if x['配对数']==2 and (title=='去重全体' or (title=='排除暂停题' and x['入库建议']!='暂停入库') or title in x['所在卷型'])]
 if not v: continue
 z=[y for y in details if y['运行编号'] in {x['运行编号'] for x in v}]
 stat=dict(范围=title,题量=len(v),两轮均有读取=sum(x['有读取轮数']==2 for x in v),四次满分=sum(x['关闭分']==x['开启分']=='100 / 100' for x in v),平均差=round(mean(x['平均差'] for x in v),3))
 for arm,name in zip(arms,'关开'):
  g=[y for y in z if y['组别']==arm]
  for f in ['连续分','整题分','作答秒','总Token','非缓存输入加输出']:stat[name+'均'+f]=round(mean(x[f] for x in g),3)
 stat['配对总Token']=sum(x['总Token'] for x in z)
 agg.append(stat)
write('第五阶段分卷统计',agg)
print(collections.Counter(x['入库建议'] for x in rows))
for form in ['trial36','office8','dev8','media8','all']:
 ks=read(base/'forms'/(form+'.json'))['chosen'] if form!='all' else meta
 v=[x for x in rows if x['运行编号'] in ks and x['配对数']==2]
 if v:print(form,len(v),round(mean(x['平均差'] for x in v),2),sum(x['配对总Token'] for x in v))

esc=html.escape
def val(v):
 if v=='':return '—'
 if isinstance(v,(float,int)):return f'{v:,.2f}'.rstrip('0').rstrip('.')
 return esc(v)
page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>薯大师 · 第五阶段</title><style>
body{font:15px/1.65 system-ui,sans-serif;background:#f4f5f1;color:#182d32;margin:3vw}h1{font-size:30px;letter-spacing:-1px}p{max-width:96ch}a{color:#00665a}section{overflow:auto;max-height:72vh;border:1px solid #ccd8d4}table{border-collapse:separate;border-spacing:0;background:white;width:100%;font-variant-numeric:tabular-nums;font-size:14px}td,th{text-align:left;vertical-align:top;padding:10px 12px;border-bottom:1px solid #dfe6e4;white-space:nowrap}td:first-child,th:first-child{position:sticky;left:0;z-index:1;background:#f9fbfa}th,th:first-child{position:sticky;top:0;z-index:2;color:white;background:#163c3c}th:first-child{z-index:3}tr:hover td{background:#fffae5}section:last-of-type td:nth-child(2){white-space:normal;min-width:255px;max-width:340px}small{color:#617073}b{color:#006358}input,select{padding:8px 12px;margin:6px 8px 14px 0;font:inherit;border:1px solid #a7bab5;border-radius:6px}</style>
<small>薯大师　/　第五阶段　·　本机真实作答</small><h1>Skill 开关对照与入库建议</h1>"""
done=[x for x in rows if x['配对数']==2]
page+=f'<p>{len(done)} / 37 题完成两轮　·　{len(seen)} 次有效会话　·　作答 {sum(x["total"] for x in observed):,} Token　·　探针与无效尝试另计 {sum(x["合计"] or 0 for x in extras):,} Token</p>'
page+='<p>gpt-6.3-astra，low。开启组可自主选择 '+str(cfg['counts']['on'])+' 个 Skill，关闭组可见 0 个。每题两轮，每轮两个独立会话，第二轮反转提交顺序。并发时会话会重叠。分数和波动均按百分制。正差表示开启得分更高。仅反映当前模型与技能组合，不能代表跨模型区分度或证明因果。</p>'
page+='<p><a href="第五阶段逐题建议.csv">逐题建议 CSV</a>　<a href="第五阶段逐次证据.csv">逐次证据 CSV</a>　<a href="第五阶段额外消耗.csv">额外消耗 CSV</a>　<a href="四卷验收.html">上轮离线验收</a></p>'
page+='<p>诊断复判未计入开关结果。快测成本提示采用单组平均 180 秒或 40 万 Token 的经验线，不用于决定入库。连续分采用薯大师的检查通过率或本地交付评分，整题分单列。建议入卷需两轮同向、平均差绝对值至少 5 分、开关各自两轮相差不超过 10 分，且两轮均有读取或激活记录。持续下降的题用于回归监测。两轮只用于初筛，未改变正式卷。</p>'
if len(done)==37:
 c=collections.Counter(x['入库建议'] for x in rows)
 page+='<h2>正式入卷 0 题　·　'+'　·　'.join(f'{x} {y} 题' for x,y in c.items())+'</h2>'
 page+='<p>按每题两轮平均差统计，3 题提高、27 题持平、7 题下降。开启组平均多用 34.1% Token，多花 4.5% 作答时间。建议优先用明确匹配的 Skill 复测检验数据单位、PDF 表单和录音削波修复。原始分数全部保留。</p>'
 page+='<p>四次满分 '+str(agg[0]['四次满分'])+' 题。开启组 74 次作答中，'+str(sum(x['有读取轮数'] for x in rows))+' 次检测到读取或激活。未检出不代表完全没有清单上下文影响。<a href="第五阶段分卷统计.csv">分卷统计 CSV</a></p>'
 page+='<section><table><thead><tr>'+''.join('<th>'+s+'</th>' for s in ['范围','题数','关均分','开均分','平均差','四次满分题','两轮均有读取题','每次关 / 开秒','每次关 / 开 Token'])+'</tr></thead><tbody>'
 for rec in agg:
  page+='<tr>'+''.join('<td>'+val(rec[s])+'</td>' for s in ['范围','题量','关均连续分','开均连续分','平均差','四次满分','两轮均有读取'])+''.join('<td>'+val(rec['关均'+s])+' / '+val(rec['开均'+s])+'</td>' for s in ['作答秒','总Token'])+'</tr>'
 page+='</tbody></table></section><h2>逐题证据</h2>'
page+='<input id="q" placeholder="搜索题目、专项或 Skill"><select id="f"><option value="">全部卷型</option>'+''.join(f'<option>{esc(x)}</option>' for x in sorted(set(t for m in forms for t in m['所在卷型'].split('、'))))+'</select><select id="d"><option value="">全部建议</option>'+''.join(f'<option>{esc(x)}</option>' for x in sorted(set(m['入库建议'] for m in rows)))+'</select><span id="n"></span>'
page+='<section><table><thead><tr>'+''.join('<th>'+h+'</th>' for h in ['题目与专项','入库建议与原因','平均差<br>开 − 关','连续分 ① / ②<br>关 ↓ 开','同组波动<br>关 ↓ 开','每次秒数均值<br>关 ↓ 开','每次 Token 均值<br>关 ↓ 开','整题分 ① / ②<br>关 ↓ 开','读取或激活 ① / ②'])+'</tr></thead><tbody>'
for x in rows:
 def stack(a,b):return val(x[a])+'<br>'+val(x[b])
 page+=f'<tr data-form="{esc(x["所在卷型"])}" data-rec="{x["入库建议"]}"><td><a href="{esc(x["原题"])}">{esc(x["题目"])}</a><br><small>{x["专项"]} · {x["来源"]}</small></td><td><b>{x["入库建议"]}</b><br>{esc(x["理由"])}</td>'
 for cell in [val(x['平均差']),stack('关闭分','开启分'),stack('关闭波动','开启波动'),stack('关均秒','开均秒'),stack('关均Token','开均Token'),stack('整题关闭','整题开启'),val(x['读取或激活']).replace(' / ','<br>')]:page+='<td>'+cell+'</td>'
 page+='</tr>'
page+='''</tbody></table></section><p>作答时间含工具执行，不含判分和排队。总 Token 为输入加输出，输入含缓存。CSV 另列缓存、输出、判分耗时及失败检查。四卷有重合，按题号去重。空缺表示尚无有效结果。</p>
<script>const [q,f,d]=document.querySelectorAll('input,select');function refresh(){let i=0;for(const t of document.querySelectorAll('section:last-of-type tbody tr')){t.hidden=!(t.textContent.toLowerCase().includes(q.value.toLowerCase())&&t.dataset.form.includes(f.value)&&t.dataset.rec.includes(d.value));if(!t.hidden)i++}document.getElementById('n').textContent=i+' 题'}for(const el of [q,f,d])el.oninput=refresh;refresh()</script></html>'''
(out/'第五阶段实测.html').write_text(page,encoding='utf8')
