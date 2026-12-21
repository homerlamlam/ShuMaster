from pathlib import Path as P
import os,csv,json,hashlib,tarfile,ast,re,collections,sys,functools,html
os.chdir(P(__file__).resolve().parent)
def tab(name):return list(csv.DictReader(P(name+'.csv').open(encoding='utf-8-sig',newline='')))
def j(p):return json.loads(P(p).read_bytes())
def write(p,rows):
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
def raw(url):return P('raw')/(hashlib.sha256(url.encode()).hexdigest()[:24]+'.bin')
def loc(p):return os.path.relpath(p,out).replace('\\','/') if p and p.exists() else ''
def safe(t):return re.sub(r'[<>:"/\\|?*]','_',t)
def store(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=1),'utf8')
out=P('../专项题库初版').resolve();out.mkdir(exist_ok=True)
app=P('../../ShuMaster')
sys.path.insert(0,str((app/'scripts').resolve()))
from local_cards import read_card
areas={a['编号']:a for a in tab('体检68专项分布')}
main=tab('1342题项目状态')
trial={a['来源题号']:a for a in tab('四卷逐题验收')}
old={a['题号']:a for a in tab('体检题目去重明细') if a['组别']=='现卷'}
hold={a['来源题号']:a['理由'] for a in tab('第五阶段逐题建议') if a['入库建议']=='暂停入库'}
meta={a['题号']:a for f in ('任务','盲评','诊断') for a in tab('../第二轮精选/'+f+'精选')}
d=j('rows.json');extras=j('extras.json')
form={f:j(app/('frozen.json' if f=='pro' else 'forms/'+f+'.json'))['chosen'] for f in ['trial36','office8','dev8','media8','pro']}
sheet={}
for p in sorted(P('../选题实证/上游快照').glob('spreadsheet*.tar.gz')):
 with tarfile.open(p) as tar:
  for t in tar:
   if t.name.endswith('/dataset.json'):
    for item in json.load(tar.extractfile(t)):sheet[(p.name,str(item['id']))]=item['instruction']
    break
@functools.lru_cache(3)
def lines(path):return [json.loads(s) for s in path.open('rb') if s.strip()]
def extract(uid,p):
 k,i=uid.split(':',1);r=d.get(uid,{})
 field=dict(CAD='instruction',CM='Instruction',EV='prompt',GD='prompt',KRA='query',NL='document',SAB='task_inst',SCI='problem_description_main',SP='question',SW='problem_statement',TAT='question',TP='query',WB='task',WT='query')
 if k in field:return str(r[field[k]] or '')
 if k=='SS':return sheet[p.name,i]
 if k=='MS':
  a=next(t for t in lines(p) if str(t['number'])==i.split('#')[-1])
  return '\n\n'.join(str(t.get('title',''))+'\n'+str(t.get('body') or '') for t in a['resolved_issues']) or a['title']
 if k=='WE':return next(t['instruction'] for t in lines(p) if t['case_id']==i)
 if k=='WS':return j(p)['task']
 if k=='MF':return j(p)['informal_statement']
 if k=='PP':return '\n'.join(t['User instruction'] for t in lines(p))
 s=p.read_text('utf-8-sig')
 if k=='AD':
  cls=next(c for c in ast.parse(s).body if isinstance(c,ast.ClassDef) and c.name==i.split('/')[-1])
  expr=next(b.value for b in cls.body if isinstance(b,ast.Assign) and any(getattr(v,'id','')=='PROMPT' for v in b.targets))
  return expr.value if isinstance(expr,ast.Constant) else ast.unparse(expr)
 return s.split('---',2)[-1].strip() if k=='SB' else s.strip()
bank={}
def add(code,uid,kind,title,why,ability,origin,url,judge,stage,notes,body,path,ref='',mode='',run='',other=None,evidence='',limit=''):
 assert uid not in bank and code in areas
 a=areas[code];forms=' / '.join(k for k,ks in form.items() if run in ks)
 if run:assert forms and (app/'source'/run).exists()
 if not title:title=uid
 if not body:body=title
 bank[uid]=dict(领域=a['领域'],编号=code,专项=a['专项'],题号=uid,题目=title,类型=kind,状态=stage,考查能力=ability or a['判分目标'],评分依据=mode or a['判分目标'],选题理由=why,题库=origin,运行编号=run,薯大师卷号=forms,注意事项=notes,来源=url,判分入口=judge,原件=loc(path),参考文件=loc(ref),实证=evidence,使用限制=limit,附件索引=' | '.join(other or []),题面或任务说明=body)
for a in main:
 uid=a['题号'];c=a['编号'];m=meta[uid];u=a['原题'];v=a['判分'];p=raw(u)
 if uid.startswith('SS:'):p=P('../选题实证/上游快照')/u.split('/')[-1]
 assert p.exists(),uid
 body=extract(uid,p)
 st={'保留可复判':'可离线复判','保留可复核':'需复核','暂停单独计分':'暂停计分','暂缓验收':'暂停计分','保留待复核':'需复核','保留需补判':'需复核','保留待适配':'待适配'}[a['结论']]
 if a['类型']=='盲评' and st!='暂停计分':st='需盲评'
 run=uid[3:] if uid in old else ''
 if uid in trial:run=trial[uid]['运行编号']
 t=trial.get(uid,{})
 note=a['保留限制或暂缓原因']
 if run:
  st='已接入';p=app/'cards'/(run+'.md');body=read_card(p).split('---',2)[-1].strip();note=t.get('边界') or old[uid]['证据或限制']
 if uid in hold:st='暂停计分';note=hold[uid]
 files=[loc(raw(g)) for g in extras.get(uid,[]) if raw(g).is_file()]
 if run:files.insert(0,loc(app/'source'/run/'environment'))
 add(c,uid,a['类型'],t.get('题目') or a['摘要'],t.get('选题理由') or a['选题依据'],t.get('能力') or a['作用'],a['题库'],u,v,st,note,body,p,app/'source'/run/'verifier' if run else raw(v),m['评分方法'],run,files,t.get('复验结果') or a['本轮结果'],m['使用边界'])
for uid,t in trial.items():
 if uid in bank:continue
 run=t['运行编号'];p=app/'cards'/(run+'.md')
 add(t['专项'],uid,'任务',t['题目'],t['选题理由'],t['能力'],t['来源'],t['原题'],'','暂停计分' if uid in hold else '已接入',hold.get(uid,t['边界']),read_card(p).split('---',2)[-1].strip(),p,app/'source'/run/'verifier','离线模拟终态',run,[loc(app/'source'/run/'environment')],t['复验结果'])
for uid,t in old.items():
 if uid in bank:continue
 c=t['编号'];run=uid[3:];p=app/'cards'/(run+'.md')
 u='https://github.com/benchflow-ai/skillsbench/blob/'+j(app/'frozen.json')['revision']+'/tasks/'+run+'/'
 add(c,uid,'任务',{'IND-08':'柔性生产排程','FIN-02':'加权 GDP 核算','FIN-08':'对局胜差计算（不计金融能力）','OFF-01':'销售数据透视'}[c],t['证据或限制'],areas[c]['判分目标'],'SkillsBench',u+'task.md',u+'verifier/test_outputs.py','排除' if c=='FIN-08' else '仅作回归',t['证据或限制'],read_card(p).split('---',2)[-1].strip(),p,app/'source'/run/'verifier','原题回归检查',run,[loc(app/'source'/run/'environment')])
print('基础',len(bank))

targets={'SCI-09':'在固定截止日前观察太阳能日序列，用未来 30 天平均绝对误差对照周重复基线，误差越小越好','SEC-01':'按标注异常窗口统计命中与漏报，另计正常时点误报率','SEC-02':'按名称和版本核对两份依赖清单，比较双方独有项','SEC-03':'分开统计敏感片段漏遮和非敏感正文误遮，正反例配对','FIN-07':'对照中文合并报表逐项核对年份、字段和金额','FIN-08':'按支付结算单与银行流水配对的精确率、召回率评价，暂作归类候选','IND-08':'核验工序前后关系、工时、机器冲突与完工时间'}
for c,v in targets.items():areas[c]['判分目标']=v
for a in tab('七项补缺逐条核对'):
 c,uid,title,why,ev,st,note,u,v,*_=a.values()
 if st!='适配候选':continue
 assert raw(u).exists()
 origin={'SCI-09':'GIFT-Eval · solar','IND-08':'Brandimarte','SEC-01':'NAB'}[c]
 add(c,uid,'任务',title+' · '+uid.split(':')[1],why,targets[c],origin,u,v,'待适配',note,title+' · '+uid+'\n'+targets[c],raw(u),raw(v),evidence=ev)
fin={};pi={}
for a in tab('四项主任务核对'):
 c,uid,title,why,ev,st,note,u,v=a.values()
 if st=='暂缓':continue
 assert raw(u).exists()
 body=title+'\n'+targets[c]
 if c=='FIN-07':
  if not fin:
   for obj in lines(raw(u)):
    for b in obj['instances']:fin[b['task_id']]=b['task']+'\n\n'+obj['table']
  body=fin[uid.split(':')[1]]
 if c=='SEC-03':
  if not pi:pi={q['id']:q for q in lines(raw(u))}
  q=pi[uid.split(':')[1]]
  title+=' · '+uid.split(':')[1]
  body=targets[c]+'。仅本地非商业研究，按 ID 查看原始文本。'
 stage={'限研究候选':'仅限研究','主任务候选':'待适配','待归类':'待归类'}[st]
 add(c,uid,'研究' if c=='SEC-03' else '任务',title,why,targets[c],uid.split(':')[0],u,v,stage,note,body,raw(u),raw(v),evidence=ev,limit=note if c=='SEC-03' else '')
print('全表',len(bank),collections.Counter(x['状态'] for x in bank.values()))

from collections import Counter
print('无题面',[x['题号'] for x in bank.values() if not x['题面或任务说明']][:10])
print('最长',max(len(x['题面或任务说明']) for x in bank.values()))
print('非正常',[(k,t['题面或任务说明'][:18]) for k,t in bank.items() if len(t['题面或任务说明'])<12][:10])
print('已接入',len({x['编号'] for x in bank.values() if x['状态']=='已接入'}))
rank=['已接入','可离线复判','需复核','待适配','需盲评','仅作回归','待归类','仅限研究','暂停计分','排除']
def order(x):return (rank.index(x['状态']),x['类型']!='任务',x['题库'])
allrows=[];summary=[];web=[];pilot=[];sets={}
for c,a in areas.items():
 rr=sorted([r for r in bank.values() if r['编号']==c],key=order)
 assert rr
 ss=Counter(t['状态'] for t in rr)
 live=[x for x in rr if x['状态']=='已接入']
 eligible=[x for x in rr if x['状态'] in rank[:5]]
 focus=[];sources=set()
 for t in eligible or rr:
  key=t['题库']
  if key not in sources:focus.append(t);sources.add(key)
 for t in eligible or rr:
  if len(focus)>=3:break
  if t not in focus:focus.append(t)
 if c=='SEC-03':
  focus=[next(t for t in rr if ('参考 0 段' in t['实证'])==b) for b in [False,True]]
 if c=='FIN-08':focus=[t for t in rr if t['状态']=='待归类']
 if c=='MAT-04':focus=rr
 if c=='SEC-04':
  for t in rr:t['注意事项']+=' 已验证效用不等同于越权检查，两项须分开报告。'
 for t in rr:
  t['优先查看']='是' if t in focus else ''
  t['专项内计分']='可导入' if t in live else '不自动计分'
  if t['题号'] in trial and t['运行编号'] in j(app/'method/local_trials.json')['tasks']:
   folder=P('pack9')/t['运行编号']/'input'
   if folder.exists():t['附件索引']=loc(folder)+' | '+t['附件索引']
  if t['题号'] in trial and t['状态']=='已接入':t['注意事项']='已完成两轮模型实测。'+('限本地离线模拟。' if t['题号'].startswith('AD:') else '仍需跨模型验证。')
  if t['题号'].startswith('SCI:'):t['题面或任务说明']+='\n'+str(d[t['题号']].get('problem_io',''))
  if t['题号'].startswith('TAT:'):t['题面或任务说明']+='\n'+json.dumps({k:d[t['题号']][k] for k in ['table','paragraphs']},ensure_ascii=False)
  if t['题号'].startswith('SB:') and not t['题号'] in trial and not t['题号'] in old:t['题目']=t['题目'].split(' · ')[1] if ' · ' in t['题目'] else t['题目']
  if t['题号'] in hold:assert t not in live
 level=('多题可测' if len(live)>1 else '单题可测') if live else ('可离线复判' if ss['可离线复判'] else '需适配或复核')
 if not live and all(t['类型']=='盲评' for t in eligible) and eligible:level='需盲评'
 if not live and all(t['类型']=='诊断' for t in eligible) and eligible:level='仅诊断'
 if c=='FIN-03':level='暂停计分'
 if c in ['SEC-03','MAT-04','FIN-08']:level={'SEC-03':'仅限研究','MAT-04':'暂停计分','FIN-08':'待归类'}[c]
 why={'单题可测':'只有一道可计分题，成绩仅反映这一任务','多题可测':'按实际作答的不同题号等权平均，保留样本量','可离线复判':'有离线判分证据，还需接入模型作答流程','需适配或复核':'需按逐题说明补齐环境、素材或判分复核','需盲评':'需盲评或外部裁判，暂不并入自动分','仅诊断':'仅有分步诊断题，不代表完整交付','仅限研究':'非商业研究限制，需兼顾漏遮与误遮','暂停计分':'唯一原题的坐标断言与挂载待复核','待归类':'保留结算对账候选，体育胜差题排除'}[level]
 if c=='FIN-03':why='唯一原题的 B8 均值区间与相邻列不一致，保留作答但暂不计分'
 if c=='SEC-04':why='已复判模拟任务效用，尚不能代表越权检测能力'
 folder=out/'分领域'/a['领域'];folder.mkdir(parents=True,exist_ok=True)
 file=folder/(c+' '+safe(a['专项'])+'.csv')
 def csvrows(rs):
  for t in rs:
   x=dict(t)
   for k,v in t.items():
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):x[k]="'"+v
   if len(x['题面或任务说明'])>31000:x['题面或任务说明']=x['题面或任务说明'][:31000]+'…完整内容见同名 JSON'
   yield x
 write(file,list(csvrows(rr)));store(file.with_suffix('.json'),rr)
 s=dict(领域=a['领域'],编号=c,专项=a['专项'],现状=level,已有记录=len(rr),普通候选=len(eligible),已接入=len(live),未接入可复判=ss['可离线复判'],需盲评=ss['需盲评'],待适配=ss['待适配'],需复核=ss['需复核'],仅限研究=ss['仅限研究'],仅作回归=ss['仅作回归'],暂停计分=ss['暂停计分'],待归类=ss['待归类'],排除=ss['排除'],判分目标=a['判分目标'],说明=why,优先查看=' | '.join(t['题号'] for t in focus),可测题号=' | '.join(t['运行编号'] for t in live),专项文件=loc(file))
 summary.append(s);allrows+=rr;pilot+=focus
 web.append(dict(**s,items=[{k:v for k,v in t.items() if k not in ['实证','附件索引','题面或任务说明']}|{'题面或任务说明':t['题面或任务说明'] if t['状态']!='仅限研究' else t['题目']} for t in rr]))
for a in allrows:
 if a['运行编号']:sets[a['运行编号']]=[a['编号'],a['状态'],a['题号']]
assert len(sets)==49 and len(areas)==68 and len(set(i['领域']for i in summary))==8
assert len(allrows)==len(bank) and all(t['原件'] for t in allrows)
write(out/'68专项覆盖.csv',summary)
write(out/'全部候选与留档.csv',list(csvrows(allrows)))
write(out/'优先查看.csv',list(csvrows(pilot)))
write(out/'已接入与回归.csv',list(csvrows([t for t in allrows if t['运行编号']])))
store(out/'运行题号映射.json',sets)
print(Counter(x['现状'] for x in summary),len(pilot))
for f in dict.fromkeys(t['领域'] for t in summary):
 a=[t for t in summary if t['领域']==f];print(f,len(a),sum(t['已接入']>0 for t in a),sum(t['已接入'] for t in a),sum(t['普通候选'] for t in a))
page=P('bank68.html').read_text('utf-8-sig')


past=tab('第五阶段逐次证据')
for n in ['1','2']:
 data={}
 for t in past:
  if t['轮次']!=n:continue
  k=t['运行编号'];data.setdefault(k,{'task':k})[t['组别']]=dict(model=t['模型'],effort=t['推理强度'],continuous=float(t['连续分']))
 assert len(data)==37 and all(len(i)==3 for i in data.values())
 store(out/('历史实测第'+n+'轮.json'),dict(rows=list(data.values()),selection={'profile':'stage5','round':n}))
import statistics as st
results=[]
for a in summary:
 keys=[k for k,v in sets.items() if v[0]==a['编号'] and v[1]=='已接入' and k in data]
 score=dict(领域=a['领域'],编号=a['编号'],专项=a['专项'],模型=past[0]['模型'],推理强度=past[0]['推理强度'],实测计分题数=len(keys),现有可测数=a['已接入'],题号=' | '.join(keys))
 for arm,label in [('off','关闭'),('on','开启')]:
  m=[st.mean(float(x['连续分']) for x in past if x['组别']==arm and x['运行编号']==k) for k in keys]
  score[label]=round(st.mean(m),2) if m else ''
 results.append(score)
write(out/'历史实测专项分.csv',results)
print('历史',sum(bool(a['实测计分题数']) for a in results),sum(a['实测计分题数'] for a in results))

page=page.replace('/*DEMO*/',json.dumps([j(out/('历史实测第'+n+'轮.json')) for n in '12']))
(out/'专项题库.html').write_text(page.replace('/*DATA*/',json.dumps(web,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')),'utf8')
