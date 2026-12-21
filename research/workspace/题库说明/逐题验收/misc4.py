from sk4 import *
import ast,bisect,warnings
sys.path[:0]=['pkg','vision4']
import cv2,numpy as np,h5py
from h54 import p as hfile
D=json.loads(P('rows.json').read_bytes())
def tat():
 scope={}
 for name,sha in [('tatqa_utils','a84bb2f960737cf0a53733637a674cc4b20ef030a2be6a4b21dc2c4356f415ec'),('tatqa_metric','2aeeac479f89f8c76300af1cc0e8d098eb86af84bc386b38b6ab4af484a6dea8')]:
  b=path(root('TAT')+name+'.py').read_bytes();assert hashlib.sha256(b).hexdigest()==sha
  t=ast.parse(b);t.body=[n for n in t.body if isinstance(n,(ast.Import,ast.ImportFrom,ast.Assign,ast.FunctionDef,ast.ClassDef))and getattr(n,'module','')!='tatqa_utils']
  exec(compile(t,name,'exec'),scope)
 return scope['TaTQAEmAndF1']
def compile_metric(src,fn):
 t=ast.parse(src);t.body=[n for n in t.body if isinstance(n,ast.FunctionDef)and n.name==fn]
 assert len(t.body)==1
 assert not any(isinstance(n,(ast.Import,ast.ImportFrom))or isinstance(n,ast.Attribute)and n.attr.startswith('_')for n in ast.walk(t))
 scope=dict(np=np,cv2=cv2,bisect_left=bisect.bisect_left)
 exec(compile(t,'metric','exec'),scope);return scope[fn]
def check(r):
 k=r[5];s,i=k.split(':',1);d=D.get(k);v=path(r[14])
 if s=='TAT':
  metric=tat()
  def em(p):
   m=metric();m(d,p,d['scale']);return m._total_em
  a,b,c=map(em,[d['answer'],[],['__wrong__']])
  return ['原判分核心',f'原 EM 参考 {a}、空答 {b}、替换 {c}','仅核评分逻辑，表格取数仍需独立核查',a==1 and not b and not c]
 if s=='SCI':
  total=hit=arrays=syntax=0;size=0;nm=[]
  for step in d['sub_steps']:
   for j,case in enumerate(step['test_cases'],1):
    total+=1
    try:compile(case,'test','exec');syntax+=1
    except SyntaxError:pass
    name=step['step_number']+'/test'+str(j)
    if name not in H:nm.append(name);continue
    nodes=[]
    H[name].visititems(lambda n,a:nodes.append(a) if isinstance(a,h5py.Dataset)else None)
    if not nodes:continue
    for a in nodes:
     assert not a.external and not a.is_virtual
     y=a[()];arrays+=1;size+=a.nbytes
    hit+=1
  return ['数值参考读取',f'逐步用例 {total}，可编译 {syntax}，有可读目标 {hit}，共 {arrays} 个数据集、{size} 字节','第三方镜像已核文件散列，不等于官方签名。未执行科学计算或生成答案，需逐步比对容差',hit==syntax==total]
 if s=='AV'and r[14].endswith('.py'):
  src=v.read_bytes();judge=ast.parse(src);names={n.name for n in judge.body if isinstance(n,ast.FunctionDef)}
  for fn in ['_metric_lis','_ssim_gray','_si_sdr','_clip01']:
   if fn not in names:continue
   f=compile_metric(src,fn)
   if fn=='_metric_lis':a,b=f(list('abcd'),list('abcd')),f(list('dcba'),list('abcd'))
   elif fn=='_ssim_gray':
    x=np.random.default_rng(0).integers(0,256,size=(96,96,3),dtype=np.uint8);a,b=f(x,x),f(x,255-x)
   elif fn=='_si_sdr':
    x=np.random.default_rng(34).normal(size=4000);a,b=f(x,x.copy()),f(x,np.roll(x,1))
   else:a,b=f(2.),f(-1.)
   return ['原指标探针',f'{fn} 正反输入 {a:.5g} / {b:.5g}','仅测指标函数，未核真实成片和媒体授权，不能算整题通过',bool(a>b)]
 if s=='TP':
  question=dict(d,local_constraint=ast.literal_eval(d['local_constraint']),days=int(d['days']))
  tr=question['local_constraint']['transportation']
  src=path(root('TP')+'evaluation/hard_constraint.py').read_bytes()
  fn=compile_metric(src,'is_valid_transportation')
  def checkmode(m):return fn(question,[{'transportation':m}]*question['days'])[0]
  a=checkmode('-');b=checkmode('Flight Number: AA'if tr=='no flight'else'Self-driving')
  lo=checkmode('self-driving'if tr=='no self-driving'else'flight')
  return ['原指标探针',f'小写冲突命中 {lo}，交通限制 {tr}，占位和冲突输入结果 {a} / {b}','只测交通分支。无限制时应返回不适用，尚未核费用及行程',a and not b and not lo if tr else a==b==None]
with h5py.File(hfile,'r')as H:
 for r in R:
  try:x=check(r)
  except Exception as e:x=['异常',type(e).__name__,str(e)[:140],False]
  if x:print(json.dumps([r[5],*x],default=str),flush=True)
