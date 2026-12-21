from sab5 import *
sys.path[:0]=['pkg','deps4','solver']
from PIL import Image
import io,subprocess,ast,numpy as np
from scipy.stats import spearmanr
z=zipfile.ZipFile(p);z.setpassword(pw)
D=json.loads(P('rows.json').read_bytes())
def check(k,d):
 prog=z.read('benchmark/gold_programs/'+d['gold_program_name']);ast.parse(prog)
 b=z.read('benchmark/eval_programs/'+d['eval_script_name']);ast.parse(b);sha=hashlib.sha256(b).hexdigest()
 prefix='benchmark/datasets/'+d['dataset_folder_tree'].splitlines()[0].split()[-1]
 n=sum(s.startswith(prefix)and not s.endswith('/')for s in z.namelist())
 data=[k,n,sha,hashlib.sha256(prog).hexdigest()]
 if k=='SAB:45':
  assert sha=='489aec82424459ef743a0a10d9d76379774e5af4c93de76a3bdf373b30842928'
  gold=z.read('benchmark/eval_programs/gold_results/biopsykit_questionnaire_gold.csv').decode()
  scope={'open':lambda name,*a:io.StringIO(gold if 'gold_results/'in name else pred)}
  exec(b,scope)
  for pred in [gold,'',gold.rstrip()+'\nunexpected,123\n']:
   score=scope['eval']()
   rows=list(csv.reader(io.StringIO(pred)));ref=list(csv.reader(io.StringIO(gold)))
   ids=lambda a:[r[0]for r in a[1:]if r]
   guard=bool(rows and rows[0]==ref[0]and len(rows)==len(ref)and sorted(ids(rows))==sorted(ids(ref))and len(set(ids(rows)))==len(rows)-1)
   data.append([score,guard])
 elif k=='SAB:72':
  assert sha=='712380969320bb695191abdfad6c37fa28972f64164840e373cc6819a1d9a919'
  t='benchmark/datasets/thingseeg2/train/sub03.npy'
  q=P('linux5/sab/train.npy');q.parent.mkdir(exist_ok=True)
  if not q.exists():
   with q.open('wb')as out:subprocess.run([r'C:\Program Files\NVIDIA Corporation\NVIDIA App\7z.exe','x','-so','-p'+pw.decode(),str(p),t],stdout=out,check=True)
  assert q.stat().st_size==z.getinfo(t).file_size
  train=np.load(q,allow_pickle=False,mmap_mode='r')
  y=np.load(io.BytesIO(z.read('benchmark/eval_programs/gold_results/sub03.npy')),allow_pickle=False)
  x=((y-train.mean())/train.std()).transpose(1,0,2).reshape(200,3400).astype('float32').flatten()
  data.extend([float(spearmanr(x,x)[0]),float(spearmanr(-x,x)[0])])
 else:
  name=re.search(r'benchmark/eval_programs/gold_results/[^"\']+.png',b.decode())[0]
  im=Image.open(io.BytesIO(z.read(name)));im.load();data.extend([name,im.size])
 return data
for k,d in D.items():
 if k.startswith('SAB:'):
  try:print(json.dumps(check(k,d)),flush=True)
  except Exception as e:print(json.dumps([k,'err',str(e)[:110]]),flush=True)
