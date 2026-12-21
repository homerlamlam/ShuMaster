from grab import *
from linux5 import Archive,boot
from deps6 import extras,verify,root,file
from sk4 import root as src
import tarfile,zipfile
def addlibs(a):
 for n in sorted(extras|{'py3-numpy-tests'}):
  verify(n)
  with tarfile.open(root/file(n),ignore_zeros=True)as t:
   for e in t:
    s=e.name
    if n in ('py3-pandas','py3-scipy','icu-data-full')or not s.startswith(('usr/','lib/','bin/','etc/'))or ('/tests/'in s and 'numpy/_core/'not in s) or '/__pycache__/'in s or s.startswith('usr/share/doc'):continue
    if e.isfile():a.add(s,t.extractfile(e).read(),0o100000|e.mode&0o777)
    if e.issym():a.add(s,e.linkname.encode(),0o120777)
 for pat in ['pypdf2','PyPDF2','graphviz']:
  for p in (root/'sw').glob(pat+'-*.whl'):
   with zipfile.ZipFile(p)as z:
    for f in z.namelist():
     if not f.endswith('/'):a.add('usr/lib/python3.12/site-packages/'+f,z.read(f))
def batch():
 tr=['SB:court-form-filling','SB:threejs-to-obj','SB:radar-vital-signs','SB:tictoc-unnecessary-abort-detection']
 retry=[]
 from ad6 import install
 from python6 import packages,need
 from more6 import more
 before=need.copy()
 packages('py3-cryptography')
 a=Archive();addlibs(a);install(a,(need-before)|{'py3-scipy'})
 a.add('verifier',b'/work/tests',0o120777)
 a.add('logs',b'/work/logs',0o120777)
 keys={};E=json.loads(P('extras.json').read_bytes())
 a.add('work/start.py',P('guestnext6.py').read_bytes().replace(b'timeout=110',b'timeout=400').replace(b'alarm(80)',b'alarm(350)').replace(b'660000000',b'950000000'))
 for d in ['app','tests','oracle']:a.add(d,('/work/'+d).encode(),0o120777)
 for n,k in enumerate(tr+retry):
  name='task'+str(n);keys[name]=[k,k in tr]
  fs=E.get(k,[])[:]+more.get(k,[])
  if 'threejs' in k:
   version='0.175.0' if 'to-obj' in k else '0.170.0'
   with tarfile.open(root/('three'+version+'.tgz'))as z:
    for e in z:
     if not e.isfile():continue
     rel=e.name.partition('/')[2]
     if rel.startswith(('build/three.module','build/three.core','examples/jsm/exporters/OBJExporter','examples/jsm/utils/BufferGeometryUtils','package.json')):
      a.add('work/'+name+'/app/node_modules/three/'+rel,z.extractfile(e).read())
   if 'to-obj' in k:a.add('work/'+name+'/app/package.json',b'{"type":"module"}')
  if k.startswith('SK:'):
   u=next(r[15]for r in tab('1180题运行记录.csv')if r[4]==k)
   a.add('work/'+name+'/tests/test_outputs.py',path(u).read_bytes())
   dep=u.rsplit('/',1)[0]+'/_dependency_utils.py'
   if path(dep).exists():a.add('work/'+name+'/tests/_dependency_utils.py',path(dep).read_bytes())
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
    if k.endswith('tictoc-unnecessary-abort-detection')and tail.endswith('.tar.gz'):
     with tarfile.open(path(u))as z:
      for f in ('writes.tsv','aborts.tsv'):a.add('work/'+name+'/app/traces/'+f,z.extractfile(f).read())
    if 'threejs' in k and tail=='test_outputs.py':
     b=b.replace(b'def chamfer_distance(points1, points2):',b'def chamfer_distance(points1, points2):\\n    if np.array_equal(points1,points2) and np.isfinite(points1).all():return 0.0')
    if d=='app' and k=='TB:raman-fitting':tail=P(tail).name
    if d=='app' and k=='SB:reserves-at-risk-calc':tail='data/'+P(tail).name
    if d in ('oracle','tests','app')and k.startswith('SB:')and tail.endswith(('.py','.sh')):b=b.replace(b'/root',b'/app')
    if k=='TB:log-summary-date-ranges'and tail=='solve.sh':b=b.replace(b'apt-get update && apt-get install -y grep coreutils',b'true')
    if tail=='gen_ground_truth.mjs':a.add('work/'+name+'/app/'+tail,b.replace(b'/root',b'/app'))
    if tail=='test.py':a.add('work/'+name+'/app/test.py',b)
    a.add('work/'+name+'/'+d+'/'+tail,b);break
 a.add('data',b'/app/data',0o120777);a.add('output',b'/app/output',0o120777)
 a.add('work/keys',json.dumps(keys).encode())
 init=P('linux5.py').read_text().split('export PATH=')[1].split(chr(34)*3)[0]
 init='#!/bin/busybox.static sh\nexport PATH='+init.replace('echo BOOTED','/bin/busybox.static ln -s /proc/self/fd /dev/fd\ndot -c\necho BOOTED')
 a.add('init',init.encode(),0o100755)
 boot(a,'second6',2400,1800)
if __name__=='__main__':batch()
