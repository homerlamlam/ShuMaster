from more6 import *
from linux5 import Archive,boot
from ad6 import install
from python6 import packages
import ast
a=Archive();keys={};meta=[]
skip=set('db-wal-recovery hf-model-inference pytorch-model-recovery simpo-code-reproduction debug-trl-grpo torch-pipeline-parallelism torch-tensor-parallelism pytorch-model-cli mailman qemu-alpine-ssh qemu-startup openssl-selfsigned-cert configure-git-webserver headless-terminal pypi-server git-multibranch sanitize-git-repo azure-bgp-oscillation-route-leak'.split())
prior=set('sqlite-db-truncate sparql-university polyglot-c-py court-form-filling enterprise-information-search threejs-to-obj threejs-structure-parser civ6-adjacency-optimizer radar-vital-signs tictoc-unnecessary-abort-detection'.split())
for r in tab('748题逐题复验.csv'):
 k=r[4];s,i=k.split(':',1)
 if r[7]!='保留待适配'or s not in ('TB','SB'):continue
 n='task'+str(len(keys));keys[n]=[k,i not in skip|prior]
 docker=[];fs=[];imports=[];copies=[]
 for u in E[k]+more.get(k,[]):
  if not path(u).is_file():continue
  b=path(u).read_bytes()
  if u.endswith('/Dockerfile'):
   docker=[l.strip()for l in b.decode(errors='ignore').splitlines()if re.match('^(FROM|WORKDIR|COPY|RUN) ',l)]
   continue
  if u.endswith('test_outputs.py'):
   imports=sorted({q.module.split('.')[0]if isinstance(q,ast.ImportFrom)and q.module else q.names[0].name.split('.')[0]for q in ast.walk(ast.parse(b))if isinstance(q,(ast.ImportFrom,ast.Import))})
  for token,d in [('/environment/','app'),('/tests/','tests'),('/verifier/','tests')]:
   if token not in u:continue
   rel=u.split(token,1)[1];fs.append([d,rel,len(b),hashlib.sha256(b).hexdigest()])
   if i in skip|prior:break
   if i=='largest-eigenval'and rel.startswith('src/'):rel=P(rel).name
   if i=='multi-source-data-merger'and d=='app':rel='data/'+P(rel).name
   if s=='SB'and rel.endswith('.py'):b=b.replace(b'/root/',b'/app/')
   a.add('work/'+n+'/'+d+'/'+rel,b)
   break
 meta.append([k,docker,fs,imports])
 if not keys[n][1]:a.add('work/'+n+'/tests/test.sh',next((path(u).read_bytes()for u in E[k]if u.endswith('test.sh')),b''))
P('env6.json').write_text(json.dumps(meta),encoding='utf8')
for n,d in [('app','app'),('tests','tests'),('verifier','tests'),('data','app/data'),('workspace','app/workspace')]:a.add(n,('/work/'+d).encode(),0o120777)
a.add('work/keys',json.dumps(keys).encode())
g=P('realguest5.py').read_text().split(' if run:')[0]
g=g.replace("'--disable-warnings'","'--disable-warnings','-x'").replace('signal.alarm(80)','signal.alarm(50)')
g+="""
 res=subprocess.run(['bash','-n','/tests/test.sh'],capture_output=True)
 print('SHELL '+json.dumps([k,res.returncode]),flush=True)
 if run:check(n,k,'baseline')
"""
a.add('work/start.py',g.encode())
L=packages('py3-numpy-tests py3-gitpython py3-gitdb2 py3-smmap2 py3-pypdf')
install(a,L-{'py3-scipy','py3-pandas','openblas-dev'})
boot(a,'smoke6',3100,1750)
