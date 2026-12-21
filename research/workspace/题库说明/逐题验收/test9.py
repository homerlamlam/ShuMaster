from pathlib import Path as P
import sys,tempfile,shutil,json,os,traceback,concurrent.futures as cf,time
base=P('../../ShuMaster').resolve()
sys.path.insert(0,str(base))
import run30 as app
from run30 import local_trials as kit,papers,pilot30,grade30
old=base/'runs/web-20261220-083741-534802'
def check(k):
 try:
  with tempfile.TemporaryDirectory(dir='.')as t:
   d=P(t).resolve();app.stage_task(d,k)
   for arm in ('on','off'):
    (d/arm).mkdir()
    (d/'preflight'/arm).mkdir(parents=True)
    app.a.save(d/'evidence'/('probe'+arm+'.json'),{'count':0})
   pilot30.setup(d,[k],native='codex')
   pair=[app.a.read(d/'preflight'/arm/(k+'.json'))for arm in ('off','on')]
   assert pair[0]==pair[1]and pair[0]['prompt']
   for arm in ('off','on'):
    if k in kit.TASKS:
     if arm=='on':
      shutil.copytree(kit.PACK/k/'reference',d/arm/k,dirs_exist_ok=True)
    else:
     w=old/'verify'/arm/'work'/k
     assert not any(x.is_symlink()or x.is_junction()for x in w.rglob('*'))
     assert app.sha(old/'source'/k/'verifier/test_outputs.py')==app.sha(base/'source'/k/'verifier/test_outputs.py')
     shutil.copytree(w,d/arm/k,dirs_exist_ok=True)
     if not (d/'env').exists():
      (d/'env/Scripts').mkdir(parents=True)
      shutil.copyfile(old/'env/Scripts/python.exe',d/'env/Scripts/python.exe')
      shutil.copyfile(old/'env/pyvenv.cfg',d/'env/pyvenv.cfg')
    if k in kit.TASKS:grade30.grade(d,arm,k)
    else:
     out=d/'verify'/arm
     shutil.copytree(d/arm/k,out/'work'/k)
     app.o.verify(out,k,source=d/'source'/k/'verifier',python=old/'env/Scripts/python.exe')
    dest=d/'verify'/arm/'checks'/k
    s=app.a.read(dest/'score.json')
    if k in kit.TASKS:assert s['score']==int(arm=='on'),s
    else:
     oldscore=app.a.read(old/'verify'/arm/'checks'/k/'score.json')
     assert all(s[x]==oldscore[x]for x in ('score','tests','passed','verifier')),(s,oldscore)
    print('OK',json.dumps([k,arm,len(pair[0]['inputs']),s]),flush=True)
    saved=P('check9')/k/arm;saved.mkdir(exist_ok=True,parents=True)
    for f in ['tests.xml','score.json']:shutil.copyfile(dest/f,saved/f)
 except Exception:print('ERR',k,traceback.format_exc()[-780:],flush=True)
if __name__=='__main__':
 papers.validate()
 with cf.ThreadPoolExecutor(3)as pool:list(pool.map(check,sys.argv[1:]or kit.TASKS))
