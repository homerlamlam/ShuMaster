from base4 import *
import subprocess,tempfile,ast,enum,types
from types import SimpleNamespace as N
def extract(k,sha,names,scope):
 b=path(next(r[14]for r in R if r[5].startswith(k+':'))).read_bytes()
 assert hashlib.sha256(b).hexdigest()==sha
 n=ast.parse(b);n.body=[s for s in ast.walk(n)if isinstance(s,ast.FunctionDef) and s.name in names]
 assert len(n.body)==len(names)
 exec(compile(n,k,'exec'),scope);return N(**scope)
T=enum.Enum('ResolvedStatus','FULL PARTIAL NO')
sw=extract('SW','a095273010175001a6779e365b3b77abb8657c7ac2e4f80b4bc360faa6f09483',['compute_fail_to_pass','compute_pass_to_pass','get_resolution_status'],dict(ResolvedStatus=T,Any=object,FAIL_TO_PASS='f',PASS_TO_PASS='p'))
ms=extract('MS','5a025fd496d42c4b7377fc0702d64c6d0e356b117eaf2face47e73a52c29902f',['check'],dict(TestStatus=N(PASS='PASS',FAIL='FAIL',SKIP='SKIP',NONE='NONE'),Tuple=tuple))
def score(k,d):
 if k.startswith('SW:'):
  f,b=[json.loads(d[m])for m in ('FAIL_TO_PASS','PASS_TO_PASS')]
  def run(a,p):
   r=sw.get_resolution_status(dict(f=dict(success=f[a:],failure=f[:a]),p=dict(success=b[p:],failure=b[:p])))
   return T(r).name
  return ['构造状态',len(f),len(b),run(0,0),run(len(f),0),run(0,1)if b else '无回归项']
 f=d['f2p_tests'];b=d['p2p_tests']
 def run(mode):
  t={n:N(**v)for n,v in (f|b).items()}
  if mode==1:
   for n in f:t[n].fix='FAIL'
  if mode==2:t[next(iter(b))].fix='FAIL'
  obj=N(valid=None,fix_patch_result=N(all_count=len(t)),_tests=t,short_report=lambda:'',fixed_tests={},f2p_tests={},p2p_tests={},s2p_tests={},n2p_tests={})
  return 'FULL'if ms.check(obj)[0]else'NO'
 return ['上游转绿与回归子集',len(f),len(b),run(0),run(1),run(2)if b else '无回归项']
def work(item):
 k,files=item;d=data[k];out=[k,score(k,d),len(files)]
 def state():
  return {a.relative_to(p).as_posix():hashlib.sha256(a.read_bytes()).hexdigest()for a in p.rglob('*')if a.is_file()}
 with tempfile.TemporaryDirectory(dir='.')as tmp:
  p=P(tmp).resolve()
  for n,u in files.items():
   a=p/n;assert a.resolve().is_relative_to(p);a.parent.mkdir(parents=True,exist_ok=True);a.write_bytes(path(u).read_bytes())
  init=state()
  def apply(s,rev=False):
   a=subprocess.run(['git','-c','core.autocrlf=false','apply','--no-index','--whitespace=nowarn']+(['--reverse']if rev else [])+['-'],input=(s.rstrip('\n')+'\n').encode(),cwd=p,timeout=20,capture_output=True,env={**os.environ,'GIT_CEILING_DIRECTORIES':str(p.parent),'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull})
   return a.returncode==0,a.stderr.decode('utf8','replace')[:170]
  fix=d.get('patch',d.get('fix_patch'));test=d['test_patch']
  for tag,s,rev in [('测试',test,False),('修复',fix,False),('还原修复',fix,True),('还原测试',test,True)]:
   ok,err=apply(s,rev)
   if not ok:return out+[tag+'未通过',err]
   if tag=='测试':red=state()
   if tag=='修复':green=state()
  return out+['双补丁及还原通过'if state()==init and init!=red and red!=green else '文件变化异常','']
if __name__=='__main__':
 with cf.ThreadPoolExecutor(6) as pool:
  for r in pool.map(work,items()):print(json.dumps(r),flush=True)
