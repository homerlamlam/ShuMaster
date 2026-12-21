from grab import *
from linux5 import Archive,boot
from plus5 import extras,verify,root,file
from sk4 import root as src
import tarfile,zipfile
def addlibs(a):
 for n in sorted(extras):
  verify(n)
  with tarfile.open(root/file(n),ignore_zeros=True)as t:
   for e in t:
    s=e.name
    if not s.startswith(('usr/','lib/','bin/','etc/'))or '/tests/'in s or '/__pycache__/'in s or s.startswith('usr/share/doc'):continue
    if e.isfile():a.add(s,t.extractfile(e).read(),0o100000|e.mode&0o777)
    if e.issym():a.add(s,e.linkname.encode(),0o120777)
 for pat in ['pypdf2','PyPDF2','graphviz']:
  for p in (root/'sw').glob(pat+'-*.whl'):
   with zipfile.ZipFile(p)as z:
    for f in z.namelist():
     if not f.endswith('/'):a.add('usr/lib/python3.12/site-packages/'+f,z.read(f))
def batch():
 tr=['TB:regex-log','TB:cancel-async-tasks','SB:dialogue-parser','TB:llm-inference-batching-scheduler','TB:log-summary-date-ranges']
 L=[json.loads(l[7:])for l in (root/'collection.log').read_text().splitlines()if l.startswith('RESULT ')]
 retry=[k for k,rc,_,e in L if rc and k.startswith(('TB:','SB:'))and k not in tr and not any(x in e for x in ('torch','playwright','fitz'))]
 a=Archive();addlibs(a);keys={};E=json.loads(P('extras.json').read_bytes())
 a.add('work/start.py',P('realguest5.py').read_bytes())
 for d in ['app','tests','oracle']:a.add(d,('/work/'+d).encode(),0o120777)
 for n,k in enumerate(tr+retry):
  name='task'+str(n);keys[name]=[k,k in tr]
  fs=E[k][:]
  if k=='SB:dialogue-parser':
   u=src('SB')+'tasks/dialogue-parser/environment/skills/dialogue-graph/scripts/dialogue_graph.py';run([u]);fs.append(u)
  for u in fs:
   if not path(u).exists():continue
   s=u.split('/',7)[-1]
   for sep,d in [('/tests/','tests'),('/verifier/','tests'),('/solution/','oracle'),('/oracle/','oracle'),('/environment/','app')]:
    if sep not in s:continue
    tail=s.split(sep,1)[1]
    if k not in tr and (d!='tests'or not tail.endswith(('.py','.csv','.json'))):break
    b=path(u).read_bytes()
    if k=='TB:log-summary-date-ranges'and tail=='solve.sh':b=b.replace(b'apt-get update && apt-get install -y grep coreutils',b'true')
    a.add('work/'+name+'/'+d+'/'+tail,b);break
 a.add('work/keys',json.dumps(keys).encode())
 boot(a,'realB',1800,1400)
if __name__=='__main__':batch()
