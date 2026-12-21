from grab import *
from linux5 import Archive,boot
a=Archive();E=json.loads(P('extras.json').read_bytes());tasks={}
for d in ['tests','workspace','logs','solution','app']:a.add(d,('/work/'+d).encode(),0o120777)
for r in tab('1180题运行记录.csv'):
 k=r[4]
 if not k.startswith(('AV:openttgames','AV:minecraft'))or r[7]!='保留待适配':continue
 n='task'+str(len(tasks));tasks[n]=[k,'understanding/'in E[k][0]]
 for u in E[k]:
  if not path(u).exists():continue
  for kind in ['tests','solution']:
   if '/'+kind+'/'not in u:continue
   rel=u.split('/'+kind+'/',1)[1]
   if rel.endswith(('.json','.py','.sh','.yaml','.csv','.jsonl','.txt')):a.add('work/'+n+'/'+kind+'/'+rel,path(u).read_bytes())
a.add('work/keys',json.dumps(tasks).encode())
a.add('work/start.py',b"""import os,json,subprocess
from pathlib import Path as P
def cmd(*args):
 try:
  x=subprocess.run(args,capture_output=True,timeout=210)
  return [x.returncode,x.stderr.decode(errors='replace')[-120:]]
 except Exception as e:return [-1,str(e)[:80]]
def score():
 dest=P('/logs/verifier/reward.json')
 if dest.exists():dest.unlink()
 res=cmd('bash','/tests/test.sh')
 if dest.exists():
  try:res.append(json.loads(dest.read_bytes()).get('reward'))
  except Exception:pass
 return res
for n,(k,run)in json.loads(P('/work/keys').read_bytes()).items():
 for d in ('tests','solution','workspace','logs','app'):
  link=P('/work')/d
  if link.is_symlink():link.unlink()
  src=P('/work')/n/d;src.mkdir(exist_ok=True,parents=True);link.symlink_to(src)
 os.chdir('/workspace')
 for s in ['/logs/verifier','/logs/artifacts','/workspace/output']:P(s).mkdir(exist_ok=True)
 res=[k,cmd('bash','-n','/tests/test.sh'),cmd('bash','-n','/solution/solve.sh')]
 if run:
  os.environ['SOLUTION_PATH']='/workspace/output/solution.json'
  res.extend([score(),cmd('bash','/solution/solve.sh'),score()])
 elif k.startswith('FV:')and P('/tests/harbor_verify.py').exists():
  res.append(cmd('python3','-I','-S','/tests/harbor_verify.py'))
 print('MEDIA '+json.dumps(res),flush=True)
""")
boot(a,'retryMedia',1500,680)
