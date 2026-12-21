import os,sys,pytest,json,resource,contextlib,io,signal
from pathlib import Path as P
class Counts:
 def __init__(self):self.total=0;self.ok=0;self.skip=0;self.fail=[];self.error=[]
 def pytest_collection_finish(self,session):self.total=len(session.items)
 def pytest_runtest_logreport(self,report):
  if report.passed and report.when=='call':self.ok+=1
  if report.skipped:self.skip+=1
  if report.failed:
   (self.fail if report.when=='call' else self.error).append([report.nodeid.split('::')[-1],str(report.longrepr).splitlines()[-1][:140]])
def check(n,k):
 os.setsid();resource.setrlimit(resource.RLIMIT_AS,(500000000,500000000));resource.setrlimit(resource.RLIMIT_FSIZE,(16000000,16000000))
 os.chdir('/workspace');sys.path.insert(0,'/workspace/tests')
 st=Counts();out=io.StringIO()
 with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
  rc=pytest.main(['--rootdir=/workspace','--noconftest','-p','no:cacheprovider','-q','--tb=short','tests'],plugins=[st])
 print('BASE '+json.dumps([k,int(rc),st.total,st.ok,len(st.fail),st.skip,len(st.error),(st.error+st.fail)[:3],out.getvalue()[-120:]if not st.total else '']),flush=True)
for n,k in json.loads(P('/work/keys').read_bytes()).items():
 p=P('/work/current')
 if p.is_symlink():p.unlink()
 p.symlink_to('/work/'+n)
 print('BEGIN',k,flush=True)
 pid=os.fork()
 if pid==0:
  check(n,k);os._exit(0)
 def timeout(*args):raise TimeoutError
 signal.signal(signal.SIGALRM,timeout);signal.alarm(65)
 try:_,status=os.waitpid(pid,0)
 except TimeoutError:
  os.killpg(pid,9);_,status=os.waitpid(pid,0)
 finally:signal.alarm(0)
 if status:print('BASE '+json.dumps([k,-1,0,0,0,0,0,[],str(status)]),flush=True)
