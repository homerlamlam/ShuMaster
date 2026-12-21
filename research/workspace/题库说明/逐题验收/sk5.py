from sk4 import *
sys.path.insert(0,'deps4')
import yaml,subprocess
d=yaml.safe_load(path(skfiles()[0]).read_text(encoding='utf8'))
tasks={r[4][3:].split('/')[-1]:r[4] for r in tab('1180题运行记录.csv')if r[4].startswith('SK:')}
def check(s):
 k=tasks[s['id']];url,commit=s['repo']['url'],s['repo']['commit']
 if not url:return [k,None,None,0,0,'仅提供镜像']
 assert re.fullmatch(r'https://github.com/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+',url)and re.fullmatch('[a-f0-9]{40}',commit)
 loc=P('linux5/trees')/commit
 def git(*args):
  return subprocess.run(['git','--no-lazy-fetch','-c','credential.helper=','-C',str(loc),*args],capture_output=True,env={**os.environ,'GIT_TERMINAL_PROMPT':'0'},timeout=100)
 try:
  loc.mkdir(parents=True,exist_ok=True)
  if not (loc/'HEAD').exists():git('init','--bare','-q')
  if git('cat-file','-e',commit).returncode:
   res=git('fetch','-q','--no-tags','--depth=1','--filter=blob:none',url,commit)
   if res.returncode:return [k,url,commit,0,0,res.stderr.decode('utf8','replace')[-96:]]
  names=git('ls-tree','-r','--name-only',commit).stdout.decode('utf8','replace').splitlines()
  assert names
  return [k,url,commit,len(names),sum(n.split('/')[-1]in ['go.mod','Cargo.toml','requirements.txt','pyproject.toml','pom.xml','package.json','Makefile','build.gradle','Gemfile']for n in names),'提交目录核对']
 except Exception as e:return [k,url,commit,0,0,type(e).__name__]
if __name__=='__main__':
 with cf.ThreadPoolExecutor(5)as pool:
  for line in pool.map(check,[x for x in d['skills']if x['id']in tasks]):print(json.dumps(line),flush=True)
