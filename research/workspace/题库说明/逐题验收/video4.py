from grab import *
import shutil,tempfile
app=P('../../ShuMaster').resolve();old=app/'runs/web-20261220-083741-534802'
sys.path.insert(0,str(app/'scripts'));import official
def check(x):
 key,arm=x;i=key[3:];source=old/'source'/i/'verifier';w=old/'verify'/arm/'work'/i
 try:
  ref=official.load(old/'verify'/arm/'checks'/i/'score.json')
  f=source/'test_outputs.py'
  assert official.digest(f)==ref['verifier']==official.digest(app/'source'/i/'verifier/test_outputs.py')
  assert not any(p.is_symlink()or p.is_junction() for p in w.rglob('*'))
  assert i=='video-silence-remover' or not re.search(r'\b(?:subprocess|exec|requests|eval|importlib|pickle|socket|os.system|torch.load|runpy|Popen)\b',f.read_text(encoding='utf8'))
  with tempfile.TemporaryDirectory(dir='.')as tmp:
   root=P(tmp).resolve();shutil.copytree(w,root/'work'/i)
   result=official.verify(root,i,source=source,python=old/'env/Scripts/python.exe')
   return [key,arm,result['passed'],result['tests'],all(result[m]==ref[m]for m in ('passed','tests','verifier'))]
 except Exception as e:return [key,arm,None,type(e).__name__,str(e)[:120]]
if __name__=='__main__':
 with cf.ThreadPoolExecutor(3)as pool:
  for a in pool.map(check,[(r[5],arm)for r in R if r[5]=='SB:video-silence-remover'and (old/'source'/r[5][3:] /'verifier/test_outputs.py').exists()for arm in ('off','on')]):print(json.dumps(a),flush=True)
