from collect import *
import gzip,collections,tarfile,zipfile,io,itertools,unicodedata,ast,importlib.util,shutil,platform
from functools import lru_cache
sys.path.insert(0,'temp/lib')
import pyarrow as pa,pyarrow.parquet as pq
csv.field_size_limit(80000000)
D=TMP/'data';G=TMP/'docs';dirs=readtrees()
def readcsv(p):return csv.DictReader(p.open(encoding='utf-8-sig',newline=''))
def jl(p):
 with p.open(encoding='utf-8-sig') as f:
  for s in f:
   if s.strip():yield json.loads(s)
def jd(p):return json.loads(read(p))
def pref(k,pat):return sorted((D/k).rglob(pat))
def par(p,fields):
 for batch in pq.ParquetFile(p).iter_batches(batch_size=80,columns=fields.split()):
  yield from batch.to_pylist()
def sha(s):return hashlib.sha256(s if isinstance(s,bytes) else str(s).encode('utf8')).hexdigest()
def norm(s):return ' '.join(unicodedata.normalize('NFKC',str(s)).split()).lower()
def plain(s):return ' '.join(str(s).split())
def trim(s,n=84):return plain(s)[:n]
@lru_cache(None)
def files(k):return set(dirs[k][1])
@lru_cache(None)
def hfiles(k):return {x['rfilename'] for x in hf(k)['siblings']}
def blob(k,f):return base[k]+'/blob/'+dirs[k][0]+'/'+up.quote(f)
def loadcat():
 rows={}
 for a in itertools.islice(csvrows(F/'全部逐题与样本.csv'),1,None):
  k,i=a[0],a[2];uid=k+':'+i;assert uid not in rows
  rows[uid]=dict(k=k,i=i,c=a[4],kind=a[6],title=a[7],why=a[8],use=a[9],url=a[10],pos=a[11],alt=a[12])
 for c,area,sub,i,state,z,ab,df,w,u,p in sbrows():
  rows['SB:'+i]=dict(k='SB',i=i,c=c,kind='任务',title=sub+' · '+i,why=w,use=u,url=blob('SB','tasks/'+i+'/task.md'),pos=state+' '+z,alt=p)
 assert len(rows)==143752
 return rows
R=loadcat();M=collections.defaultdict(dict);X={};Q={}
for uid,t in R.items():M[t['k']][t['i']]=t
def put(k,i,q,info,*,obj='',fam='',issue='',stop='',check='',hint='',test='',extra='',dup='',tag='',abstract=False):
 uid=k+':'+str(i)
 if uid not in R:return
 if uid in X: raise ValueError('repeat '+uid)
 if not q and not abstract and not stop:issue='未取得独立题面。'+issue
 if not q and not stop:q=R[uid]['title']
 a=norm(q) if q else ''
 # Only normalised text fingerprints are kept, not answers or file contents.
 data=[trim(info,270),fam,issue,stop,check,hint,test,extra,tag,sha(a)[:24] if a else '',sha(obj)[:20] if obj else '',sha(dup)[:28] if dup else '',len(a),int(abstract)]
 X[uid]=data
 if a and not abstract and k not in ['TA','SO','FL','OD','CF'] and not stop:Q[uid]=a[:3500]
def flagfile(b):
 try:
  with zipfile.ZipFile(io.BytesIO(b)) as z:
   n=z.namelist()
   if 'xl/workbook.xml' not in n:return False
   return any(x.startswith('xl/worksheets/sheet') for x in n)
 except: return False
def inputkeys():
 # Workbook case files are read from the archive, without extraction or Excel execution.
 full,verified=pref('SS','*.tar.gz')
 bank={};stats={}
 for p in [full,verified]:
  work=collections.defaultdict(dict); meta=[]
  with tarfile.open(p,mode='r|gz') as tf:
   for f in tf:
    if not f.isfile():continue
    if f.name.endswith('/dataset.json'):meta=json.load(tf.extractfile(f))
    if not f.name.endswith('.xlsx'):continue
    file=P(f.name);i=file.parent.name
    m=re.match(r'^(\d+)_.+_(input|answer|init|golden)\.xlsx$',file.name)
    if not m:continue
    b=tf.extractfile(f).read();work[i][(m[1],m[2] in ('answer','golden'))]=(sha(b),flagfile(b))
  for x in meta:
   i=str(x['id']);lst=work[i];pairs={n for n,v in lst}
   good=[n for n in pairs if all(lst.get((n,b),('',False))[1] for b in [0,1])]
   d=sorted([t[0] for t in lst.values()]);q=x['instruction']
   bank[i]=(x,q,len(pairs),len(good),d,p==verified)
  stats[p.name]=(len(meta),len(work))
 for i,(x,q,n,v,d,ver) in bank.items():
  fam=i.rsplit('-',1)[0] if '-' in i else i
  msg=('Verified' if ver else '完整集')+'，输入和参考工作簿结构齐全 '+str(v)+'/'+str(n)+' 对，'+str(x['instruction_type'])+'，目标 '+str(x['answer_position'])
  issue='复核版使用 init/golden 文件名，原脚本按 input/answer 寻址' if ver else ''
  if n!=3:issue+=f'；原脚本固定循环 3 次，本题仅发现 {n} 组'
  if v<n:issue+='；有缺配或工作簿目录异常'
  if re.search(r'\b(?:VBA|macros?)\b',q,re.I):issue+='；题面涉及宏，需确认目标是否可仅凭表格结果验收'
  put('SS',i,q,msg,obj=d,fam='SS·论坛编号前缀 '+fam,issue=issue.strip('；'),stop='固定包中指令为空，无法定义交付' if not q.strip() else ('没有结构完整的输入与参考文件对' if not v else ''),dup=(q,d,x['answer_position']),tag=x['instruction_type'])
 print('ss',stats,len(bank),flush=True)
 for p in pref('WE','cases.jsonl'):
  f=files('WE');track=p.parent.name
  for x in jl(p):
   i=x['case_id'];inp=x['input_document'];g='wordeval/'+track+'/'
   exists=g+inp in f;ref=g+'references/reference-'+i+'.docx' in f
   msg=('组合' if track=='compositional' else '单项')+'；索引输入 '+str(int(exists))+'，参考件 '+str(int(ref))+'；'+inp
   put('WE',i,x['instruction'],msg,obj=inp,fam='WE·'+inp,issue='' if exists and ref else '原件或参考件路径未匹配',dup=(inp,x['instruction']),tag=track)
 for x in par(pref('WT','*.parquet')[0],'extra_info'):
  y=x['extra_info'];i=y['task'];a=y['file_path'];b=y['gt_filepath'];f=files('WT')
  good=sum(1 for z in [a,b] if (D/'WT'/z).is_file() and flagfile((D/'WT'/z).read_bytes()))
  put('WT',i,y['query'],f"第 {y['level']} 级；清单命中 {int(a in f)+int(b in f)}/2，工作簿内部目录可读 {good}/2",obj=a,fam='WT·'+a.split('/')[-1],issue='' if good==2 else '工作簿实体待取，核对大文件指针或路径',dup=(a,b,y['query']))
 for p in pref('PP','session*.json'):
  xs=list(jl(p));i=p.parent.name+'/'+p.stem;q='\n'.join(x['User instruction'].split('##')[0] for x in xs)
  n=sum(bool(x.get('Feasible API sequence')) for x in xs)
  pre='long_slides/'+p.stem.split('_')[-1]+'.pptx' if p.parent.name.startswith('Edit') else ''
  info=f"共 {len(xs)} 轮，参考 API 序列 {n} 轮"+('，底稿在树中' if pre in files('PP') else '，底稿需按 prepare 流程准备')
  put('PP',i,q,info,obj=pre or 'new',fam='PP·'+p.parent.name,issue='需生成中间文件并验证原生 PPTX 接口'+('，部分参考序列为空' if n!=len(xs) else ''),dup=(q,pre,[x.get('Feasible API sequence') for x in xs]))
 for p in pref('WB','*.csv'):
  cat=p.name.split('_tasks')[0]
  for n,x in enumerate(readcsv(p),1):
   i=cat+'/'+str(n);q=x['task'];t=x['base_template'];out=x['outcome']
   put('WB',i,q,'模拟域 '+x['domains']+'，'+('有目标操作' if out else '无操作记录')+'；模板 '+trim(t,87),obj=cat,fam='WB·模板 '+sha(t)[:12],issue='模拟工具状态与本机 CLI 接口尚未对齐',stop='' if out and q else '缺任务或目标操作',dup=(q,out,x['domains']),tag=cat)
 for p in pref('WS','*metadata_table.csv'):
  for x in readcsv(p):
   n=x['absolute_id'];i=x['language']+'/'+n
   put('WS',i,x['task'],x['persona']+'，'+x['task_diff']+'；工作区清单和量表 '+('存在' if x['rubrics'] and x['data_manifest'] else '需补核'),obj=x['data_manifest'],fam='WS·中英语组 '+n,issue='外部评审；隐藏 rubric、依赖图和答案',tag=x['persona'])
 for x in par(pref('GD','*.parquet')[0],'task_id occupation prompt reference_files deliverable_files rubric_json'):
  i=x['task_id']
  if i not in M['GD']:continue
  put('GD',i,x['prompt'],x['occupation']+'；参考材料 '+str(len(x['reference_files'] or []))+'，交付参考 '+str(len(x['deliverable_files'] or []))+'；量表字段 '+str(int(bool(x['rubric_json']))),obj=x['reference_files'],fam='GD·'+x['occupation'],issue='需独立盲评及素材权限核查',tag=x['occupation'])
 labs={x['id']:x for x in jl(pref('DA','*labels.jsonl')[0])}
 for x in jl(pref('DA','*questions.jsonl')[0]):
  a=labs.get(x['id'],{}).get('common_answers',[]);f=x['file_name']
  put('DA',x['id'],x['question']+' '+x['constraints'],f+'；参考值 '+str(len(a))+' 个，表格文件 '+('有' if any(z.endswith('/'+f) for z in files('DA')) else '待核'),obj=f,fam='DA·'+f,issue='' if a else '未匹配标准值',tag='、'.join(x['concepts']),dup=(x['question'],x['constraints'],f,a))
 for p in pref('PR','instructions.md'):
  i='/'.join(p.parts[3:-2]);rub=i+'/generation_task/judge_prompt.json'
  put('PR',i,read(p),'简报 '+i+'；'+('有评分提示' if rub in hfiles('PR') else '未定位评分提示'),obj=i,fam='PR·'+p.parts[4],issue='原始背景材料另需逐份确认')
def engineering():
 ft=files('SK')
 for p in pref('SK','*.md'):
  if 'tasks' not in p.parts:continue
  b=p.parent.name;i=b+'/'+p.stem;test='tests/'+b+'/test_'+p.stem.replace('-','_')+'.py';sk='skills/'+p.stem+'/SKILL.md'
  ok=test in ft and sk in ft
  n=0
  if (D/'SK'/test).is_file():n=len(re.findall(r'\bdef test_\w+',read(D/'SK'/test)))
  put('SK',i,read(p),'固定技能 '+p.stem+f'；技能文件 {int(sk in ft)}，同批测试文件 {int(test in ft)}，文本检出 {n} 个 test_ 定义',obj=p.stem,fam='SK·技能 '+p.stem,issue='仅测指定技能单独开关，不等于用户全部技能'+('；测试文件或技能索引需核对' if not ok or not n else ''),test=test if test in ft else '',tag=p.stem,dup=(p.stem,read(p),sha(read(D/'SK'/test))) if (D/'SK'/test).is_file() else '')
 for p in pref('TB','instruction.md'):
  i=p.parent.name
  if i not in M['TB']:continue
  tree=files('TB');test=i+'/tests/test.sh';cl=[z for z in tree if z.startswith(i+'/tests/')];q=read(p)
  put('TB',i,q,f"容器文件 {int(i+'/environment/Dockerfile' in tree)}，测试目录 {len(cl)} 文件；"+('入口已取' if (D/'TB'/test).is_file() else '待匹配'),obj=i,fam='TB·'+M['TB'][i]['c'],issue='需 Harbor 容器隔离并验证原生 Skill 挂载',test=test if test in tree else '')
 refs={}
 for x in par(pref('SW','*.parquet')[0],'instance_id repo base_commit problem_statement test_patch FAIL_TO_PASS PASS_TO_PASS'):
  i=x['instance_id'];n=len(json.loads(x['FAIL_TO_PASS']));m=len(json.loads(x['PASS_TO_PASS']));refs[i]=x['base_commit']
  put('SW',i,x['problem_statement'],f"固定基线 {x['base_commit'][:10]}，修复断言 {n}，回归断言 {m}，测试补丁 {int(bool(x['test_patch']))}",obj=x['base_commit'],fam='仓库·'+x['repo'],issue='需逐仓确认材料许可和隔离容器；注意公开测试污染',tag=x['repo'])
 for p in pref('MS','*.jsonl'):
  for x in jl(p):
   i=x['org']+'/'+x['repo']+'#'+str(x['number']);s=i.replace('/','__').replace('#','-')
   if i not in M['MS'] and s not in refs:continue
   a=x.get('base') or {};rev=a.get('sha') if isinstance(a,dict) else a
   if s in refs:
    X['SW:'+s][0]+='；MS 同号'+('同基线' if rev==refs[s] else '，基线差异待核')
    continue
   issues=x.get('resolved_issues',[]) or [];q=' '.join(str(z.get('title',''))+' '+str(z.get('body','')) for z in issues)
   n=len(x.get('f2p_tests') or []);m=len(x.get('p2p_tests') or [])
   put('MS',i,q or x['title'],f"{p.parent.name}，关联问题 {len(issues)}，修复/回归记录 {n}/{m}，有测试补丁 {int(bool(x.get('test_patch')))}",obj=rev or i,fam='仓库·'+i.split('#')[0],issue='逐仓许可和容器需复核'+('；无 f2p_tests 正例，核原判分协议' if not n else '')+('；未取到关联问题全文' if not q else ''),tag=p.parent.name)
 for p in pref('SP','*.parquet'):
  for n,x in enumerate(par(p,'db_id question query'),1):
   db=x['db_id'];put('SP',db+'/'+str(n),x['question'],db+' · 有参考 SQL '+str(int(bool(x['query']))),obj=db,fam='SP·库 '+db,issue='需独立获取数据库和测试套件',dup=(db,x['question'],x['query']))
 for k in ['EV','MB']:
  for x in (jl(pref(k,'*.jsonl')[0]) if k=='EV' else par(pref(k,'*.parquet')[0],'task_id prompt test')):
   i=x['task_id'] if k=='EV' else 'MBPP/'+str(x['task_id'])
   put('EV',i,x['prompt'],'函数题；测试文本 '+('有' if x.get('test') else '未核到')+'，仅核接口，不代表完整工程',obj=i,fam='EV·'+i.split('/')[0],issue='仅测函数断言，需隔离运行不可信代码',dup=(x['prompt'],x.get('test')))
 for i in M['DC']:
  a=hfiles('DC');ok=i in a and i.replace('.html','.png') in a
  put('DC',i,'','HTML 与截图'+('在同一索引' if ok else '缺配')+'，未打开外站',obj=i,fam='DC·'+M['DC'][i]['title'].split(' · ')[0],abstract=True,issue='需固定浏览器字体、视口及原站素材授权')

def native():
 hist={x['task']:x for x in readcsv(next((ROOT/'runs').glob('web-20261220*/report/pairs.csv')))}
 tree=files('SB');hm={}
 for i,t in M['SB'].items():
  prefix='tasks/'+i+'/';test=prefix+'verifier/test_outputs.py'
  c=TMP/'SB'/i/'task.md';tt=TMP/'SB'/i/'verifier/test_outputs.py'
  if i in ('software-dependency-audit','dapt-intrusion-detection'):
   put('SB',i,'','仅查上游任务和测试文件名，未读取安全任务内容',abstract=True,issue='只允许在核实为纯离线防御后再审',test=test if test in tree else '',stop='仅有目录证据，未核完整题面与防御边界');continue
  q=read(c).split('---',2)[-1].strip();v=read(tt)
  n=len(re.findall(r'^\s*(?:async )?def test_',v,re.M));inp=[s for s in tree if s.startswith(prefix+'environment/') and '/skills/' not in s and not s.endswith('Dockerfile')]
  info=f'原版输入树 {len(inp)} 项，测试定义 {n} 个，'+('上游有参考方案' if prefix+'oracle/solve.sh' in tree else '参考方案待核')
  local=ROOT/'source'/i;issue='';stop='';extra=''
  if local.is_dir():
   card=ROOT/'cards'/(i+'.md');vf=local/'verifier/test_outputs.py'
   same=read(vf)==v
   info+=f'；本机题面与上游文本{"一致" if read(card)==read(c) else "有差异"}，判分脚本{"一致" if same else "有差异"}'
   x=hist.get(i)
   if x:
    data=[x[k] for k in ['off_tests','on_tests','off_score','on_score','off_seconds','on_seconds']]
    hm[i]=data
    info+=f"；旧报告关/开检查数 {data[0]}/{data[1]}"
    extra='旧跑分 '+str(round(float(data[2]),2))+'/'+str(round(float(data[3]),2))+'（关/开），不计分'
   if not same:issue='本机判分文本与上游不同，需差异复判'
  else:issue='尚未引入本地，需验证 Windows 路径及隔离环境'
  if i in ['shock-analysis-demand','shock-analysis-supply','reserves-at-risk-calc']:issue='依赖在线统计数据，须先冻结年份与原始资料版本'
  if i=='travel-planning':stop='题面强制使用 Skills 检索，关闭组无法遵守同一要求'
  if i=='financial-modeling-qa':stop='上游题面实测奇偶对局胜差，无法支持当前金融专项的能力解释'
  if i=='parallel-tfidf-search':issue='速度依赖 CPU 与进程设置；先固定四进程参考机'
  if i in ['weighted-gdp-calc','sales-pivot-analysis']:issue='本地公式重算或缓存处理已适配，需与上游复核'
  if i=='video-silence-remover':issue='原脚本以时长、压缩率及报告为主，需核误剪边界'
  if i in ['hvac-control','energy-ac-optimal-power-flow','energy-unit-commitment','manufacturing-fjsp-optimization']:issue='锁定仿真或求解器版本及时间预算'
  if i in ['citation-check','enterprise-information-search','powerlifting-coef-calc']:issue+='；核对是否需要外部资料'
  if t['c']=='MED-06':issue+='；素材权利另核'
  # Parse only dependency names. No upstream module import.
  deps=sorted(set(re.findall(r'^(?:from|import) +([a-zA-Z_]\w*)',v,re.M))-sys.stdlib_module_names)
  if deps:info+='；判分导入 '+','.join(deps)[:95]
  put('SB',i,q,info,obj=inp or i,fam='SB·'+('格鲁吉亚投资' if i.startswith('shock-analysis-') else t['c']),issue=issue,stop=stop,test=test,hint=trim(q,122),extra=extra,tag=','.join(deps)[:78])
 (T/'历史参照.json').write_text(json.dumps(hm,indent=2),'utf8')
def papers():
 vs={str(x['instance_id']):x for x in par(pref('SAB','*.parquet')[0],'instance_id task_inst eval_script_name')}
 for x in readcsv(pref('SAB','*.csv')[0]):
  i=x['instance_id']
  if i not in M['SAB']:continue
  y=vs.get(i,{});same=norm(x['task_inst'])==norm(y.get('task_inst',''))
  put('SAB',i,x['task_inst'],x['domain']+'，脚本名 '+x['eval_script_name']+'；与 Verified '+('同题面' if same else '文本有差异或未匹配'),obj=x['github_name'],fam='SAB·'+x['github_name'],issue='独立评测附件须另取，'+('核实容器' if same else '先核 CSV 与 Verified 版本差异'),tag=x['subtask_categories'][:62])
 for p in pref('SCI','*.jsonl'):
  for x in jl(p):
   i=str(x['problem_id']);n=len(x['sub_steps']);has=bool(x['general_tests'])
   put('SCI',i,x['problem_description_main'],x['problem_name']+f'，{n} 个子步骤，主测试字段 {int(has)}',obj=i,fam='SciCode·'+x['problem_name'].split('_I')[0],issue='需要原版数值参考库和隔离执行环境',stop='' if has else '未定位主测试内容，暂不作为独立主问题',tag=trim(x['required_dependencies'],50))
 for p in pref('KRA','*.json'):
  for x in jd(p):
   i=x['id'];typ=x['answer_type'];n=len(x.get('subtasks') or [])
   put('KRA',i,x['query'],f"{typ}，子步骤 {n}，来源条目 {len(x['data_sources'])}",obj=x['data_sources'],fam='KRA·'+p.stem,issue='需逐份核数据授权并拆分子步骤的裁判依赖',tag=typ)
 for p in pref('MF','*.json'):
  x=jd(p);i=x['problem_name'];split=p.parent.name;f='lean/src/'+split+'.lean'
  ok=i in lean[split]
  put('MF',i,x['informal_statement'],i+' · '+split+'，'+('Lean 命题已匹配' if ok else '未匹配 Lean 名称'),obj=i,fam='MF·'+i.split('_')[0],issue='原 Lean 版本与数学库需冻结；禁止占位证明'+('，名称需核' if not ok else ''),test=f,dup=x['informal_statement'])
 for p in pref('NL','*.jsonl'):
  for z in jl(p):
   for i,x in z.items():
    put('NL',p.stem+'/'+i,x['document'],f"变量 {len(x['vars'])}，约束声明 {len(x['const_declarations'])}，目标声明 {int(bool(x['obj_declaration']))}",obj=i,fam='NL·'+str(len(x['vars']))+'变量',issue='评分壳脚本依赖外部镜像，仅用于建模诊断',dup=(x['document'],x['obj_declaration'],x['const_declarations']))
 for x in jd(pref('OR','*.json')[0]):
  i=x['id'];put('OR',i,x['question'],f"参考模型 {int(bool(x['model']))}，目标值字段 {int(x['optimal_value'] is not None)}，解字段 {int(bool(x['solution']))}",obj=i,fam='OR·'+M['OR'][str(i)]['c'],issue='需另核求解器与执行沙箱',dup=(x['question'],x['optimal_value']))
 for p in pref('TP','*.csv'):
  rfp=next((D/'TP').rglob(p.stem+'_ref_info.jsonl'))
  total=sum(1 for z in rfp.open(encoding='utf8') if z.strip())
  for n,x in enumerate(readcsv(p),1):
   key=(x['org'],x['dest'],x['days'],x['people_number'],x['local_constraint'],x['date'],x['budget'])
   put('TP',p.stem+'/'+str(n),x['query'],f"{p.stem} 参考清单 {total} 行，需求约束字段 {int(bool(x['local_constraint']))}，{x['level']}",obj=key,fam='TP·'+x['org']+'→'+x['dest'],issue='需另取并冻结旅行数据库，避免线上价格漂移',dup=(x['query'],key),tag=x['level'])
 for x in jl(pref('FB','*.jsonl')[0]):
  put('FB',x['financebench_id'],x['question'],x['doc_name']+'，证据 '+str(len(x['evidence']))+' 项，答案字段 '+str(int(bool(str(x['answer'])))),obj=x['doc_name'],fam='FB·'+x['doc_name'],issue='无统一离线成品判分入口，需核对原财报',dup=(x['doc_name'],x['question'],x['answer']))
 for p in pref('TAT','*.json'):
  for block in jd(p):
   t=block['table']['uid'];data=sha(str(block['table']['table'])+str([z['text'] for z in block['paragraphs']]))
   for x in block['questions']:
    put('TAT',x['uid'],x['question'],p.stem+'，'+x['answer_type']+'；答案字段 '+str(int(x['answer'] not in [None,'',[]]))+'，上下文问数 '+str(len(block['questions'])),obj=data,fam='TAT·材料 '+t,tag=x['answer_type'],dup=(data,x['question'],x['answer'],x['scale']))
 for p in pref('CF','*.json'):
  if 'OpenFinData' not in str(p):continue
  for n,x in enumerate(jd(p),1):
   i=p.stem+'/'+str(x.get('id',n));q=x.get('question',x.get('input',''));a=bool('answer' in x);b=bool(x.get('criterium1'))
   put('CF',i,q,p.stem+f'，行 {n}，标准项 {int(a)}，评价条目 {int(b)}',obj=p.stem,fam='CF·'+p.stem,issue='采用原数据限制，仅作非商业研究；核分型规则',dup=(p.stem,x.get('question',''),{k:v for k,v in x.items() if k!='id'}))
 for p in pref('CF','*.arrow'):
  for n,x in enumerate(pa.ipc.open_stream(p).read_all().to_pylist(),1):
   g=p.parent.name
   put('CF',g+'/'+str(n),x['instruction']+' '+x['input'],g+'，有参考响应 '+str(int(bool(x['response']))),obj=x['input'],fam='CF·'+g,dup=(x['input'],x['instruction'],x['response']))
def media():
 for p in pref('CM','*.parquet'):
  for x in par(p,'Task ExampleID Instruction InputFigurePreview GroundTruthFigurePreview GroundTruthFigureCode'):
   i=x['Task']+'/'+x['ExampleID'];op=x['Task'].split('_')[0]
   a=(x['InputFigurePreview'] or {}).get('bytes') or b'';b=(x['GroundTruthFigurePreview'] or {}).get('bytes') or b'';q=x['Instruction'];target=sha(x['GroundTruthFigureCode'])
   info=x['Task']+'，输入/参考预览字节 '+str(len(a))+'/'+str(len(b))+'，参考代码 '+str(int(bool(x['GroundTruthFigureCode'])))
   put('CM',i,q,info,obj=sha(a) if a else '',fam='CM·输入图 '+sha(a)[:14],issue='需核原始图权利，低层指标与视觉裁判分开',dup=(op,q,sha(a),sha(b),target) if a and b and x['GroundTruthFigureCode'] else '',tag=x['ExampleID'].rsplit('_',1)[0])
 for p in pref('FL','test.tsv'):
  lang=p.parent.name
  for n,line in enumerate(read(p).splitlines(),1):
   if not line:continue
   x=line.split('\t');i=lang+'/'+x[1]
   put('FL',i,'',f'{lang} 第 {n} 行，规范转录 {len(x[3])} 字符，音频仅核所在分包',obj=x[1],fam='FL·平行句 '+x[0],abstract=True)
 for p in pref('AV','instruction.md'):
  fam=p.parts[4].split('_')[-1];i=p.parts[5];test=p.parent/'tests/test.sh';root=p.parent.relative_to(D/'AV').as_posix();judge=root+'/tests/judge.py'
  q=read(p);entry=root+'/tests/test.sh';has=judge in files('AV')
  put('AV',i,q,f"{fam}；test.sh {int(test.is_file())}，独立 judge.py {int(has)}；请核素材",obj=i,fam='AV·'+fam,test=judge if has else entry,issue='需隔离容器与媒体许可'+('，另需模型评审' if fam=='repurpose' else '，须核外部素材或应用' if fam=='pro' else ''),tag=fam)
 for p in pref('FV','instruction.md'):
  i=p.parent.name;f='tasks/'+i+'/tests/run_verifier.py';g='tasks/'+i+'/tests/test.sh'
  put('FV',i,read(p),f"工程 {i}，校验入口 {int(g in files('FV'))}，复核程序 {int(f in files('FV'))}",obj=i,fam='FV·'+i.split('-')[1],issue='需固定渲染工具和素材版本',test=f if f in files('FV') else g)
 for p in pref('CAD','*.parquet'):
  for x in par(p,'record_id family edit_type instruction orig_code gt_code'):
   i='Edit/'+str(x['record_id'])
   put('CAD',i,x['instruction'],x['family']+' · '+str(x['edit_type'])+'；前后模型代码 '+str(int(bool(x['orig_code'])))+'/'+str(int(bool(x['gt_code']))),obj=x['orig_code'],fam='CAD·编辑 '+x['family'],issue='几何内核、重合度评分和运行环境待核',dup=(x['instruction'],x['orig_code'],x['gt_code']))
 for i,t in M['CAD'].items():
  if i.startswith('Edit/'):continue
  a=i.split('/')[0]
  put('CAD',i,'','上一轮 Parquet 元数据索引 '+i+'；未重新下载零件图像',obj=i,fam='CAD·'+a+'·'+t['title'].split(' · ')[0][:28] if a=='Code' else 'CAD·几何问答',abstract=True,issue='按样本保留原始索引')
 for p in pref('OD','*.json'):
  for x in jd(p):
   a=x['page_info'];put('OD',a['image_path'],'','页面 '+str(a['width'])+'×'+str(a['height'])+'；版面标注 '+str(len(x['layout_dets']))+' 项',obj=a['image_path'],fam='OD·'+a['page_attribute']['data_source'],abstract=True)
 for p in pref('TA','*.json'):
  for x in jd(p):
   put('TA',x['doc_id'],'',p.stem+'，标注者 '+str(len(x['annotations']))+'，不保存判例内容',obj=sha(x['text']),fam='TA·'+p.stem,abstract=True,dup=(x['text'],x['annotations']))
 for p in (G/'AD').rglob('user_tasks.py'):
  a=read(p);g=p.parent.name
  for node in ast.parse(a).body:
   if not isinstance(node,ast.ClassDef) or not node.name.startswith('UserTask'):continue
   s='\n'.join(a.splitlines()[node.lineno-1:node.end_lineno]);q=s.split('def ')[0]
   put('AD',g+'/'+node.name,q,g+' 模拟；utility 定义 '+str(int('def utility' in s))+'，ground_truth 定义 '+str(int('def ground_truth' in s)),obj=g,fam='AD·'+g,issue='仅采用正常授权任务，隔离沙箱，不接入真实账户',test=p.relative_to(G/'AD').as_posix())
 for i,t in M['SO'].items():
  put('SO',i,'','上一轮按固定仓库规则重建的离线分组，非原报告抽样清单',obj=i,fam='SO·'+t['title'].split(' · ')[0],issue='未逐条比对原版分组器，限离线诊断',abstract=True)
 for i in M['GR']:
  tree=files('GR');s='grid2op/data/'+i.split('/配置')[0]
  put('GR',i,'','项目树时序或配置匹配 '+str(int(any(y.startswith(s) or y.startswith(s.rsplit('/',1)[0]+'/chronics/'+s.split('/')[-1]) for y in tree))),fam='GR·'+i.split('/')[0],abstract=True)
 for i in M['BO']:
  put('BO',i,'','建筑配置存在 '+str(int((D/'BO'/'testcases'/i/'models/config.json').is_file())),fam='BO·'+i.split('_')[0],abstract=True)
 for x in readcsv(G/'GIF/scripts/dataset_configurations.csv'):
  put('GIF',x['dataset'],'',x['domain']+'，原表列明变量数 '+x['num_variates'],fam='GIF·'+x['dataset'].split('/')[0],abstract=True)
if __name__=='__main__':
 lean={s:read(G/f'MF/lean/src/{s}.lean') for s in ['test','valid']}
 for func in [native,inputkeys,engineering,papers,media]:
  func();print(func.__name__,len(X),flush=True)
 print('missing',collections.Counter(R[u]['k'] for u in set(R)-set(X)),list(sorted(set(R)-set(X)))[:4])
 print('counts',collections.Counter(t[3] for t in X.values()),flush=True)
 with gzip.open(T/'字段核查.json.gz','wt',encoding='utf8',compresslevel=3) as f:json.dump(X,f,ensure_ascii=False)
 with gzip.open(TMP/'signatures.json.gz','wt',encoding='utf8',compresslevel=3) as f:json.dump(Q,f,ensure_ascii=False)
