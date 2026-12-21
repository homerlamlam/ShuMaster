from chartget6 import *
import tarfile,io,ast
sys.path[:0]=['deps4','pkg','vision4']
from PIL import Image
import pymupdf
from collections import Counter
D=json.loads(P('rows.json').read_bytes())
target={d[key].rsplit('.',1)[0]for k,d in D.items()if k.startswith('CM:')for key in ('InputFigure','GroundTruthFigure')}
got={};stats=Counter()
with tarfile.open(path(u),'r|gz')as t:
 for e in t:
  if not e.isfile():continue
  n=e.name.removeprefix('./');stats[P(n).suffix]+=1
  if n.rsplit('.',1)[0]not in target:continue
  b=t.extractfile(e).read()
  try:
   if n.endswith('.py'):v=len(ast.parse(b).body)
   elif n.endswith('.png'):
    im=Image.open(io.BytesIO(b));im.load();v=im.size
   elif n.endswith('.pdf'):
    with pymupdf.open(stream=b,filetype='pdf')as pdf:
     v=sum(len(p.get_pixmap(matrix=pymupdf.Matrix(.3,.3)).samples)for p in pdf)
   else:continue
   got[n]=[hashlib.sha256(b).hexdigest(),v]
   f=P('project6/cm')/n;assert '..'not in f.parts;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
  except Exception as e:got[n]=['bad',str(e)[:60]]
print(stats,flush=True)
for k,d in D.items():
 if k.startswith('CM:'):
  names=[d[q].rsplit('.',1)[0]+ext for q in ('InputFigure','GroundTruthFigure')for ext in ('.png','.pdf','.py')]
  print(json.dumps([k,{n:got[n]for n in names if n in got}]),flush=True)
