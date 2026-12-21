import sys,os,shutil,time,traceback,subprocess
from pathlib import Path as P
from concurrent.futures import ThreadPoolExecutor, wait,FIRST_COMPLETED
base=P.cwd().resolve()
sys.path.insert(0,str(base))
for t in "OPENBLAS_NUM_THREADS MKL_NUM_THREADS OMP_NUM_THREADS NUMEXPR_NUM_THREADS".split(): os.environ[t]="1"
import run30 as r
a=r.a
read,save=a.read,a.save
a.MODEL,a.EFFORT="gpt-6.3-astra","low"
r.o.BANK=base/'cards'
r.verify_files()
keys=list(dict.fromkeys(k for form in ['trial36','media8'] for k in read(base/'forms'/(form+'.json'))['chosen']))
assert len(keys)==37
r.local_trials.validate(keys)
seen=set()
def setup(n):
 root=base/'runs'/('stage5-1221-r'+str(n))
 form=root/'protocol.json'
 if not root.exists():
  save(form,dict(profile='stage5',chosen=keys,rule='two independent pairs, reverse submission order, abs mean delta >=5 pp, consistent direction, within-arm range <=10 pp, inspect actual skill use'))
 assert read(form)['chosen']==keys
 if not (root/'config.json').exists():
  cfg=dict(provider='codex',id=root.name,requested_model=a.MODEL,skill='',effort=a.EFFORT,desktop=False,workers=5,cli=subprocess.check_output(['codex','--version'],shell=True).decode().strip(),profile='stage5',form=r.sha(form),bundle=r.sha(base/'manifest.json'))
  try:r.probes(root,None,cfg,False)
  except subprocess.CalledProcessError as e:
   print(str(e.stdout)[-500:],str(e.stderr)[-350:])
   raise RuntimeError('probe failed') from None
  save(root/'config.json',cfg)
 cfg=read(root/'config.json')
 assert cfg['bundle']==r.sha(base/'manifest.json') and cfg['form']==r.sha(form)
 if n>1:
  ref=read(root.parent/'stage5-1221-r1/config.json')
  assert all(ref[f]==cfg[f] for f in ['inventory','model','skills','effort'])
 if not (root/'ready.json').exists():
  r.prepare(root,form)
  r.pilot30.setup(root)
  save(root/'ready.json',True)
 for k in keys:
  pre=[read(root/'preflight'/arm/(k+'.json')) for arm in ('on','off')]
  assert all(pre[0][i]==pre[1][i] for i in ['inputs','prompt_hash'])
 return root,cfg
def grade(root,arm,k):
 try:
  score=root/'verify'/arm/'checks'/k/'score.json'
  if not score.exists():r.grade30.grade(root,arm,k)
  print('GRADED',root.name,arm,k,score.exists())
 except Exception:traceback.print_exc()
def run(n,executor,grades):
 root,cfg=setup(n)
 jobs=iter([(arm,k) for i,k in enumerate(keys) for arm in (['on','off'] if (i+n)%2 else ['off','on'])])
 pending={}
 failures=0
 while True:
  while len(pending)<5 and failures<3:
   job=next(jobs,None)
   if not job:break
   pending[executor.submit(r.trial,root,None,cfg,*job)]=job
  if not pending:break
  for f in wait(pending,return_when=FIRST_COMPLETED).done:
   arm,k=pending.pop(f)
   try:
    thread=f.result()
    assert thread not in seen
    seen.add(thread)
    save(root/'accepted'/arm/(k+'.json'),dict(thread=thread))
    print('DONE',len(seen),arm,k,time.ctime())
    grades.submit(grade,root,arm,k)
   except Exception as e:
    failures+=1
    print('FAILED',arm,k,type(e).__name__,str(e)[:140])
    trace=root/'trace'/arm/(k+'.jsonl')
    tail=trace.read_bytes()[-1500:].decode('utf8','ignore').lower() if trace.exists() else ''
    if any(x in tail for x in ['usage limit','rate limit','quota exhausted','insufficient_quota']) or 'SHU_USER_STOP' in str(e):failures=100
 if failures>=3:raise RuntimeError('paused for diagnosis')
with ThreadPoolExecutor(5) as executor,ThreadPoolExecutor(2) as grades:
 for n in (1,2):run(n,executor,grades)
print('FINISHED',len(seen))
