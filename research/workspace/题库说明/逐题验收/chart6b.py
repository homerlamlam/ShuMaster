from ad6 import *
a=Archive()
install(a,packages('py3-matplotlib py3-seaborn py3-numpy-tests'))
for p in (root/'sw').glob('squarify*.whl'):
 with zipfile.ZipFile(p)as z:
  for f in z.namelist():
   if not f.endswith('/'):a.add('usr/lib/python3.12/site-packages/'+f,z.read(f))
D=json.loads(P('rows.json').read_bytes());keys={}
for k,d in D.items():
 if k not in ['CM:direct_600/tree_4','CM:customized_1800/tree_49']:continue
 name='chart'+str(len(keys));keys[name]=k
 a.add('work/'+name+'/reference.py',(P('project6/cm')/d['GroundTruthFigureCode']).read_bytes())
a.add('work/keys',json.dumps(keys).encode())
a.add('work/start.py',b"""import os,sys,json,contextlib,io,signal,resource
from pathlib import Path as P
os.environ.update(MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MPLCONFIGDIR='/tmp/mpl')
import matplotlib.pyplot as plt,numpy as np
import matplotlib.backends.backend_pdf
from matplotlib.font_manager import findfont
print(findfont('DejaVu Sans'),flush=True)
def test(n,k):
 os.chdir(n)
 signal.alarm(105);resource.setrlimit(resource.RLIMIT_AS,(880000000,880000000))
 try:
  with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
   exec(compile(P('reference.py').read_bytes(),'reference.py','exec'),{'__name__':'__main__'})
  pdfs=list(P('.').glob('*.pdf'))
  return [k,len(pdfs),sum(p.stat().st_size for p in pdfs),all(p.read_bytes().startswith(b'%PDF')and b'%%EOF'in p.read_bytes()[-80:]for p in pdfs)]
 except BaseException as e:return [k,0,type(e).__name__,str(e)[:110]]
for n,k in json.loads(P('keys').read_bytes()).items():
 print('BEGIN',k,flush=True)
 pid=os.fork()
 if not pid:
  print('FIG '+json.dumps(test(n,k)),flush=True);os._exit(0)
 _,st=os.waitpid(pid,0)
 if st:print('FIG '+json.dumps([k,0,'exit',st]),flush=True)
""")
boot(a,'chart6b',4000,1450)
