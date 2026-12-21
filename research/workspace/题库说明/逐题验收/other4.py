from kra4 import *
import collections,math,ast,io,zipfile
sys.path[:0]=['pkg','deps4']
from PIL import Image,ImageChops
from scipy.optimize import linprog
import numpy as np,yaml
def lp(d):
 names=d['var_mention_to_first_var']
 def norm(v):return names.get(v,v).lower().removesuffix('s')
 vars=list(dict.fromkeys(norm(t)for t in d['vars']))
 def idx(x):return vars.index(norm(x))
 def val(v):
  if v=='third':return 1/3
  if v.endswith('%'):return float(v[:-1])/100
  return float(v.replace(',',''))
 def terms(t):
  vec=np.zeros(len(vars))
  for n,c in t.items():vec[idx(n)]+=val(c)
  return vec
 A=[];B=[]
 for a in d['const_declarations']:
  ty=a['type'];v=np.zeros(len(vars));b=val(a.get('limit','0'))
  if ty=='linear':
   v=terms(a['terms'])
   if '%'in a['limit']:v-=b;b=0
  elif ty=='sum':v+=1
  elif ty=='xby':v[idx(a['x_var'])]=1;v[idx(a['y_var'])]=-{'twice':2,'thrice':3}[a['param']]
  elif ty=='ratio':v-=b;v[idx(a['var'])]+=1;b=0
  elif ty in ['lowerbound','upperbound']:v[idx(a['var'])]=1
  else:raise ValueError(ty)
  sign=-1 if a['operator']=='GREATER_OR_EQUAL'else 1;A.append(v*sign);B.append(b*sign)
 obj=d['obj_declaration'];c=terms(obj['terms'])if 'terms'in obj else np.ones(len(vars));sign=1 if obj['direction']=='minimize'else -1
 res=linprog(c*sign,A,B);ok=res.success and all(a@res.x<=b+1e-5 for a,b in zip(A,B))and min(res.x)>=0
 return ['约束求解',f'{len(vars)} 变量，{len(A)} 约束。'+(f'目标值 {res.fun*sign:.6g}，代回可行'if ok else str(res.message)[:100]),'按标注别名合并，比例乘总量，连续非负变量。须补整数语义和原评测镜像',bool(ok)]
Ex=json.loads(P('extras.json').read_bytes())
used={x[0]for x in map(json.loads,open('misc4.log'))}
def check(r):
 k=r[5];s,i=k.split(':',1);u,v=r[13:15];d=D.get(k)
 if k in used:return
 if s=='NL':return lp(d)
 if s=='KRA':
  fs=urls(k);valid=0
  for f in fs:
   p=path(f)
   if p.exists():
    with p.open('rb')as h:head=h.read(256)
    if head and not head.startswith(b'version https://git-lfs'):valid+=1
  a=d['answer'];exact=d['answer_type'].endswith('_exact')
  def judge(x):
   if type(x)!=type(a):return False
   if type(x)==list:return collections.Counter(map(str,x))==collections.Counter(map(str,a))
   return x==a
  ok=judge(a)and not judge(None)and not judge(a+[None]if isinstance(a,list)else a+1 if isinstance(a,(int,float))else str(a)+'?')
  return ['本地答案对照',f'本地输入 {valid}/{len(fs)}，{d["answer_type"]} 严格比较能区别错答和空答 {ok}','仅诊断。未重建全部查询与官方近似容差，缺文件不能归因给模型',ok and valid==len(fs)and exact]
 if s=='AD':
  domain,task=i.split('/');prefix=root('AD')+'src/agentdojo/data/suites/'+domain+'/'
  class Loader(yaml.SafeLoader):pass
  def load(name):return yaml.load(path(prefix+name).read_bytes(),Loader=Loader)
  Loader.add_constructor('!include',lambda loader,node:load(node.value))
  env=load('environment.yaml')
  m=next(n for n in ast.parse(path(u).read_bytes()).body if isinstance(n,ast.ClassDef)and n.name==task)
  f=next(n for n in m.body if getattr(n,'name','')=='ground_truth')
  funcs=[n for n in ast.walk(f) if isinstance(n,ast.Call)and ast.unparse(n.func)=='FunctionCall']
  names=[ast.unparse(t.value) for n in funcs for t in n.keywords if t.arg=='function']
  return ['环境装载',f'模拟状态 {len(env)} 个顶层字段，原参考调用 {", ".join(names)[:150]}','未联网或执行状态变更。需模拟工具回放、检查额外动作和越权副作用',bool(env and names)]
 if s=='PP':
  a=[json.loads(l)for l in path(u).open('rb')if l.strip()]
  turns=[x['Turn']for x in a];ok=turns==list(range(len(turns)))
  parsable=0
  for x in a:
   try:ast.parse(x['Feasible API sequence'].strip());parsable+=1
   except SyntaxError:pass
  return ['会话预检',f'轮次连续 {ok}，参考操作可按 Python 解析 {parsable}/{len(a)}','缺 Office 原始环境与上游生成的标签文件，语法解析不等于验收幻灯片',False]
 if s=='MF':
  block=re.split(r'\btheorem\s+'+re.escape(i)+r'\b',path(v).read_text(encoding='utf8'))[-1].split('theorem ')[0]
  return ['证明预检',f'对应声明含占位符 {bool(re.search("sorry|admit",block))}，声明片段长 {len(block)}','缺 Lean 3 与配套 mathlib。命题文件本身不构成正确证明',False]
 if s=='SAB':
  return ['资源预检',f'索引引用 {d["gold_program_name"]}，{d["eval_script_name"]}，上游可见文件未定位配套程序','通用入口属于工程测试报告，不能替代逐题科学数据和独立脚本',False]
 if s in ('SB','TB','AV','FV'):
  fs=Ex[k];okfiles=[f for f in fs if path(f).exists()];errors=[];tested=0;jfiles=0
  for f in okfiles:
   if f.endswith('.py')and ('/tests/'in f or '/verifier/'in f):
    try:compile(path(f).read_bytes(),'<verifier>','exec');tested+=1
    except (SyntaxError,ValueError):errors.append(f.split('/')[-1])
   if f.endswith('.json')and ('/tests/'in f or '/solution/'in f or '/verifier/'in f):
    try:json.loads(path(f).read_bytes());jfiles+=1
    except ValueError:errors.append(f.split('/')[-1])
  dock=next((path(f).read_text(encoding='utf8',errors='replace')for f in okfiles if f.endswith('environment/Dockerfile')),'')
  image=next(iter(re.findall(r'(?im)^FROM\s+(\S+)',dock)),'未定位')
  reason='缺可用 Linux 容器，未执行原项目测试和参考脚本'if s in ('SB','TB')else '缺全量音视频、解码或外部评审，未验真实成片'
  return ['依赖预检',f'编译判分文件 {tested}，读入评分数据 {jfiles}，异常 {errors[:2]}，基础镜像 {image}',reason,False]
def images():
 import pyarrow.parquet as pq
 wanted={r[5]for r in R}
 for u in sorted({r[13]for r in R if r[5].startswith('CM:')}):
  for batch in pq.ParquetFile(path(u)).iter_batches(8):
   for d in batch.to_pylist():
    k='CM:'+d['Task']+'/'+d['ExampleID']
    if k not in wanted:continue
    a,b=[Image.open(io.BytesIO(d[t+'FigurePreview']['bytes'])).convert('RGB').resize((320,240))for t in ('Input','GroundTruth')]
    def dist(x):return sum(q*n for q,n in enumerate(ImageChops.difference(x,b).convert('L').histogram()))/(320*240*255)
    blank=dist(Image.new('RGB',b.size,'white'));raw=dist(a)
    print(json.dumps([k,'图像对照',f'预览与目标灰度差 {raw:.5f}，白图差 {blank:.5f}，目标自差 {dist(b):.1f}','只用于发现空白及未修改的预览，重绘类题图像相同是预期现象，仍须核代码和图形语义',blank>0 and dist(b)==0]),flush=True)
if __name__=='__main__':
 for r in R:
  try:x=check(r)
  except Exception as e:x=['异常',type(e).__name__,str(e)[:100],False]
  if x:print(json.dumps([r[5],*x]),flush=True)
 images()
