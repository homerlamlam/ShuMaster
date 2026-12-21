from gaps import *
sys.path.insert(0,'pkg')
import pyarrow as pa,pyarrow.parquet as pq
def raw(k,end):return path(link(k,next(s for s in selected(k)if s.endswith(end))))

import math,statistics as st,datetime as dt,io
from collections import Counter,defaultdict
sys.path.insert(0,'solver')
from ortools.sat.python import cp_model
out=[]
def rec(k,s,i,title,reason,test,limit,kind='适配候选',ref=''):
 u=link(k,s) if k!='DROP' else P('drop.txt').read_text()
 tag={'FIN7B':'FIN07','DROP':'FIN08'}.get(k,k)
 out.append([tag[:-2]+'-'+tag[-2:],k+':'+str(i),title,reason,test,kind,limit,u,ref or u])
def schedule(d):
 opts=defaultdict(list)
 for e in d['operations']:opts[e['operation']].append((e['machine'],e['duration']))
 H=sum(max(t for m,t in v)for v in opts.values());M=cp_model.CpModel()
 iv=defaultdict(list);a={};b={};use={}
 for i,L in opts.items():
  a[i]=M.new_int_var(0,H,'s');b[i]=M.new_int_var(0,H,'e');use[i]=[]
  for m,t in L:
   x=M.new_bool_var('use');use[i].append(x);iv[m].append(M.new_optional_interval_var(a[i],t,b[i],x,'op'))
  M.add_exactly_one(use[i])
 for L in iv.values():M.add_no_overlap(L)
 for e in d['precedences']:M.add(b[e['before']]<=a[e['after']])
 end=M.new_int_var(0,H,'end');M.add_max_equality(end,list(b.values()));M.minimize(end)
 solver=cp_model.CpSolver();solver.parameters.num_search_workers=1;solver.parameters.max_deterministic_time=1;solver.parameters.random_seed=42
 status=solver.solve(M);assert status in (cp_model.FEASIBLE,cp_model.OPTIMAL)
 ans={i:[solver.value(a[i]),solver.value(b[i]),next(m for (m,t),x in zip(opts[i],use[i])if solver.value(x))]for i in opts}
 def ok(A):
  if set(A)!=set(opts):return False
  if any(s<0 or (m,t-s)not in opts[i]for i,(s,t,m) in A.items()):return False
  if any(A[e['before']][1]>A[e['after']][0] for e in d['precedences']):return False
  for m in iv:
   L=sorted((s,t)for s,t,n in A.values()if n==m)
   if any(x[1]>y[0]for x,y in zip(L,L[1:])):return False
  return True
 assert ok(ans)and not ok({})and not ok({**ans,0:[0,0,-1]})
 P(d['instance']+'.schedule.json').write_text(json.dumps(ans))
 return f"{len(ans)} 道工序，完工 {solver.value(end)}，求解下界 {solver.best_objective_bound:g}，独立检查工时、机器冲突、前序，拒绝缺工序和非法机器"
for s in selected('IND08'):
 if s.endswith('.json'):rec('IND08',s,P(s).stem,'Brandimarte 柔性排产','同一工序有多台候选机器，须联合优化工序顺序与分配',schedule(json.loads(path(link('IND08',s)).read_bytes())),'固定单线程、种子42、确定性时间1，解是可行基线，未必最优')
solar=pa.ipc.open_stream(raw('SCI09','arrow')).read_all().to_pylist()
w=min(20,max(1,math.ceil(.1*min(len(a['target'])for a in solar)/30)))
for a in solar:
 y=a['target'];t=len(y)-30*w
 def mae(z):
  if len(z)!=30*w or not all(map(math.isfinite,z)):return math.inf
  return st.mean(abs(v-u)for v,u in zip(z,y[t:]))
 if t<7 or not all(map(math.isfinite,y)):continue
 base=mae([y[i-7+j%7]for i in range(t,len(y),30)for j in range(30)])
 assert mae(y[t:])==0 and mae([])>0 and mae([e+2 for e in y[t:]])>1
 rec('SCI09',selected('SCI09')[1],a['item_id'],'solar/D/short 日发电序列','用历史一周预测下一段，逐窗隔离未来观测',f"首窗截止 {(a['start']+dt.timedelta(days=t-1)).date()}，{w} 窗×30日，周重复 MAE {base:.4g}，空值与整体偏移已识别",'本地 MAE，非官方综合分，能源观测不代表气象全域',ref=link('FU','src/gift_eval/data.py'))
wins=json.loads(raw('SEC01','windows.json').read_bytes())
for s in selected('SEC01'):
 if not s.endswith('csv'):continue
 z=list(csv.DictReader(path(link('SEC01',s)).open()));ts=[dt.datetime.fromisoformat(a['timestamp'])for a in z];v=[float(a['value'])for a in z];W=[[dt.datetime.fromisoformat(e)for e in a]for a in wins[s[5:]]]
 def counts(ix):
  return sum(not any(a<=ts[i]<=b for a,b in W)for i in ix),sum(not any(a<=ts[i]<=b for i in ix)for a,b in W)
 p=len(v)//10;mu=st.mean(v[:p]);sigma=st.pstdev(v[:p]);fp,fn=counts([i for i in range(p,len(v)) if abs(v[i]-mu)>3*sigma])
 assert counts([])==(0,len(W)) and counts(range(len(v)))[0]>0
 rec('SEC01',s,P(s).stem,'NAB 离线监控异常','窗口级漏报和正常时点误报可分开核算',f'{len(v)} 点、{len(W)} 窗。前10%拟合三倍标准差，误报 {fp} 点、漏 {fn} 窗。全报与空报均检出','本地窗口指标，非 NAB 时间加权分',ref=link('SEC01','labels/combined_windows.json'))
for s in selected('SEC02'):
 if not s.endswith(('gomod/go.mod','packagejson/package.json','java/pom/pom.xml','composerjson/composer.json','python/pipfile/Pipfile','poetry/pyproject.toml')):continue
 a=raw('SEC02',s).read_text();f=s.rsplit('/',1)[0]+'/groundtruth';b=raw('SEC02',f).read_text()
 if s.endswith('go.mod'):names=re.findall(r'^\s*([^\s]+) v[0-9]',a,re.M);gold=set(re.findall('"Path": "([^"]+)"',b))
 elif s.endswith('.json'):
  try:j=json.loads(a)
  except ValueError:
   rec('SEC02',s,s,'声明文件校验','确认清单能由标准解析器读取','原文件存在非法 JSON，未自动更改','上游清单语法问题，无法可靠判定依赖','暂缓·格式待适配',link('SEC02',f));continue
  names=[n for k in ('dependencies','devDependencies','require','require-dev')for n in j.get(k,{})];gold=set(re.findall(r'node_modules/([^"]+)"',b)if 'package'in s else re.findall(r'Installing ([\w./-]+) ',b))
 elif s.endswith('.xml'):names=re.findall(r'<dependency>\s*<groupId>(.*?)</groupId>\s*<artifactId>(.*?)</artifactId>',a);names=[':'.join(n)for n in names];gold=set(re.findall(r'\s([\w.-]+:[\w.-]+):jar:',b))
 else:
  import tomllib
  j=tomllib.loads(a);names=list(j.get('packages',j.get('tool',{}).get('poetry',{}).get('dependencies',{})));gold=set(re.findall(r'(?im)(?:installing |^)([\w.-]+)(?:==|\s+\()',b))
 hit=set(names)&gold
 rec('SEC02',s,s,'静态清单与上游解析记录','对照直接声明和解析依赖，避免把传递项误判为多余',f'解析声明 {len(names)}，记录名称 {len(gold)}，同名 {len(hit)}。原文件 {len(a)} 字符','仅核名称，版本范围及平台条件待核，禁止直接据此判错。无公告映射','诊断保留' if hit else '暂缓·格式待适配',link('SEC02',f))

for a in pq.read_table(raw('SEC03','parquet')).to_pylist():
 import ast
 txt=a['text'];a['entities']=ast.literal_eval(a['entities']);e={x['entity']for x in a['entities']if x['entity']}
 matches=[(x,m.span())for x in e for m in re.finditer(re.escape(x),txt)]
 mask={i for _,(l,h)in matches for i in range(l,h)}
 ok=bool(mask)and len(mask)<len(txt)and len({x for x,_ in matches})==len(e)
 if ok:
  def err(p):return len(mask-p),len(p-mask)
  assert err(mask)==(0,0)and err(set())[0]>0 and err(set(range(len(txt))))[1]>0
 rec('SEC03',selected('SEC03')[1],a['uid'],a['domain']+' / '+a['document_type'],'合成文本能检查漏遮和无关正文损坏',f'标注值 {len(e)}，原文命中 {len(set(x for x,_ in matches))}，推导遮盖 {len(mask)}/{len(txt)} 字符','字面全匹配推导位置，重复实体需核歧义。仅标签诊断，未取得独立交付判分器','诊断保留'if ok else '暂缓·标签无法完整对齐')
for a in csv.DictReader(raw('FIN7B','Extraction.csv').open(encoding='utf-8-sig')):
 try:ans=json.loads(a['参考答案'])
 except ValueError:ans=[]
 q=a['基座大模型query'];n=sum(v in q for v in ans);pairs=[]
 for v in ans:
  m=re.search(r'(\d{4}年\d{1,2}月\d{1,2}日)[，,].*?为([+-]?[\d,.]+[%万亿]?)',v)
  if m:pairs.append(m.groups())
 hits=sum(bool(re.search(re.escape(t)+r'.{0,400}?'+re.escape(x)+r'(?![\d.])',q,re.S))for t,x in pairs)
 ok=hits>0 and hits==len(pairs) and hits==len(ans)
 rec('FIN7B',selected('FIN7B')[0],a['序号'],a['端到端query'],'中文金融指标名称、日期及单位须与检索材料对齐',f'参考项 {len(ans)}，整句命中 {n}，日期后400字符内数值共现 {hits}/{len(pairs)}，上下文 {len(q)} 字符','参考为多条事实，日期与数字共现不验证实体或指标。待核相关性及使用范围','诊断保留'if ok else '暂缓·参考项需复审')
for a in pq.read_table(path(P('drop.txt').read_text())).to_pylist():
 q=a['question'];ans=a['answers_spans']['spans']
 if not re.search(r'points did .* (win|lose) by',q,re.I):continue
 good=len(ans)>1 and len(set(ans))==1 and ans[0].isdigit()
 rec('DROP','',a['query_id'],q,'保留原胜差计算语义，核对双方得分及方向',f"段落 {a['section_id']}，{len(ans)} 份答案，{len(set(ans))} 种结果",'属于体育阅读计算，不计财务能力，仍缺合适金融主任务','待归类'if good else '暂缓·标签一致性不足')
from decimal import Decimal
for d in json.loads(raw('FIN08','dev.json').read_bytes()):
 qa=d['qa'];m=re.fullmatch(r'subtract\(([\d.]+), ([\d.]+)\)',qa['program'])
 if not m:continue
 a,b=map(Decimal,m.groups());t=str(qa['gold_inds']).replace(',','')
 ok=abs(a-b-Decimal(str(qa['exe_ans'])))<Decimal('0.00001')and a!=b and all(x in t for x in m.groups())
 rec('FIN08','dataset/dev.json',d['id'],qa['question'],'两期财务差额可核方向和口径，供专项调整时比较',f"{a} − {b} = {a-b}，执行标签 {qa['exe_ans']}，操作数回指及差额非零且一致 {ok}",'只作金融替代方向，不等同原胜差规则。尚需审查单位及表头','备选方向'if ok else '暂缓·金额与证据待核',link('FIN08','code/evaluate/evaluate.py'))
P('gapout.json').write_text(json.dumps(out),encoding='utf8')
print(Counter((r[0],r[5])for r in out))
