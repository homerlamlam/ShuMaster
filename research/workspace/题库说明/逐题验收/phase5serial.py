import sys
sys.path.insert(0,'.')
import run30 as r,os,shutil
from pathlib import Path as P
for key in 'OPENBLAS_NUM_THREADS MKL_NUM_THREADS OMP_NUM_THREADS NUMEXPR_NUM_THREADS'.split():os.environ[key]='1'
k='parallel-tfidf-search'
for n in (1,2):
 root=P('runs/stage5-1221-r'+str(n)).resolve()
 for arm in ('off','on'):
  out=root/'diagnostic'/'serial'/arm
  work=out/'work'/k
  if not work.exists():shutil.copytree(root/arm/k,work,ignore=shutil.ignore_patterns('.git','.agents','.gemini'))
  old=r.a.read(root/'verify'/arm/'checks'/k/'score.json')
  g=r.o.verify(out,k,source=root/'source'/k/'verifier',python=root/'env/Scripts/python.exe')
  assert g['verifier']==old['verifier']
  print(n,arm,old['passed'],g['passed'],flush=True)
