import json,subprocess,os,sys,shutil,pytest,io,contextlib,signal,resource,re
from pathlib import Path as P
def setup(n):
 base=P('/work')/n
 for d in ('app','tests','oracle'):
  dst=P('/work')/d
  if dst.is_symlink():dst.unlink()
  src=base/d;src.mkdir(exist_ok=True)
  dst.symlink_to(src)
 os.chdir('/app')
def test(n,collect):
 class Stats:
  count=0;ok=0
  def pytest_collection_finish(self,session):self.count=len(session.items)
  def pytest_runtest_logreport(self,report):
   if report.when=='call'and report.passed:self.ok+=1
 st=Stats();b=io.StringIO()
 def alarm(*a):raise TimeoutError()
 resource.setrlimit(resource.RLIMIT_AS,(950000000,950000000));resource.setrlimit(resource.RLIMIT_CORE,(0,0))
 signal.signal(signal.SIGALRM,alarm);signal.alarm(360)
 try:
  with contextlib.redirect_stdout(b),contextlib.redirect_stderr(b):
   rc=pytest.main(['-q','--disable-warnings','--noconftest','-p','no:cacheprovider','--rootdir=/tests','/tests/test_outputs.py']+(['--collect-only']if collect else []),plugins=[st])
  msg=next((s[2:].strip()for s in b.getvalue().splitlines()if s.startswith('E ')),b.getvalue()[-140:]if rc else '')
  return [int(rc),st.count,st.ok,msg[:155]]
 except BaseException as e:return [-1,0,0,type(e).__name__+str(e)[:110]]
def check(n,key,mode):
 sys.stdout.flush();pid=os.fork()
 if pid==0:
  sys.path[:0]=['/app','/tests','/']
  print('RESULT '+json.dumps([key,mode,*test(n,mode=='collect')]),flush=True);os._exit(0)
 _,st=os.waitpid(pid,0)
 if st:print('RESULT '+json.dumps([key,mode,-2,0,0,str(st)]),flush=True)
def command(key,cmd):
 try:
  v=subprocess.run(cmd,timeout=110,capture_output=True);print('SOLVE '+json.dumps([key,v.returncode,v.stderr.decode(errors='replace')[-200:]]),flush=True)
 except Exception as e:print('SOLVE '+json.dumps([key,-1,str(e)[:95]]),flush=True)
os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONPATH='/app:/tests:/')
import base64,zipfile
def export(group,folder,paths):
 buf=io.BytesIO()
 with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED)as z:
  for p in paths:
   if p.is_file():z.write(p,p.relative_to(folder))
 for line in base64.encodebytes(buf.getvalue()).splitlines():print('PAY',group,line.decode())
def submission(base,group):
 src=P('/work/delivery')/group
 if not src.exists():return
 for p in src.rglob('*'):
  if p.is_file():
   q=base/p.relative_to(src);q.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(p,q)
for n,(k,mode,outputs)in json.loads(P('/work/keys').read_bytes()).items():
 print('BEGIN',k,flush=True);setup(n)
 base=P('/app')
 if 'log-summary' in k:
  command(k,['python3','/app/log_generator_deterministic.py'])
  if mode=='gold':export('logs',base,(base/'logs').glob('*'))
 (base/'output').mkdir(exist_ok=True)
 if 'threejs' in k:command(k,['node','/app/gen_ground_truth.mjs'])
 if mode=='gold':
  check(n,k,'blank')
  command(k,['bash','/oracle/solve.sh'])
  export(n,base,[p for g in outputs for p in base.glob(g)])
 else:submission(base,n)
 check(n,k,mode)
