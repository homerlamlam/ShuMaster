import os,sys,json,pytest,resource,signal,io,contextlib,traceback,ast
from pathlib import Path
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
class Collect:
 def pytest_collection_finish(self,session):self.n=len(session.items)
def timeout(*args):raise TimeoutError('timeout')
def test(name):
 os.chdir(name);sys.path.insert(0,os.getcwd())
 resource.setrlimit(resource.RLIMIT_AS,(300000000,300000000));resource.setrlimit(resource.RLIMIT_FSIZE,(2000000,2000000))
 signal.signal(signal.SIGALRM,timeout);signal.alarm(15)
 buf=io.StringIO();plugin=Collect();plugin.n=0
 try:
  with contextlib.redirect_stdout(buf),contextlib.redirect_stderr(buf):
   rc=pytest.main(['--collect-only','-q','--disable-warnings','--noconftest','-p','no:cacheprovider','test_'+name+'.py'],plugins=[plugin])
  msg=next((s[2:].strip()for s in buf.getvalue().splitlines()if s.startswith('E ')),str(rc)if rc else '')
  return [int(rc),plugin.n,msg[:140]]
 except BaseException as e:return [-1,0,type(e).__name__+' '+str(e)[:90]]
for name,key in json.loads(Path('tasks.json').read_bytes()).items():
 pid=os.fork()
 if pid==0:
  result=test(name);print('RESULT '+json.dumps([key,*result]),flush=True);os._exit(0)
 _,status=os.waitpid(pid,0)
 if status:print('RESULT '+json.dumps([key,-2,0,str(status)]),flush=True)
