from media5 import *
import collections,io,contextlib,tempfile,math,ast,logging,types
from typing import List
from kra4 import urls
from sab5 import p as bundle,pw
import zipfile
sys.path[:0]=['pkg','deps4']
from PIL import Image,ImageStat
E=json.loads(P('extras.json').read_bytes());D=json.loads(P('rows.json').read_bytes())
z=zipfile.ZipFile(bundle);z.setpassword(pw)
man=manifests()
def guard(parts,expected,minimum):
 return sorted(x['pillar']for x in parts)==sorted(expected)and all(x['pillar_max']==expected[x['pillar']] and minimum[x['pillar']]<=x['pillar_total']<=x['pillar_max']for x in parts)
def grade(k,L):
 u=next(u for u in L if u.endswith('aggregate.py'))
 b=path(u).read_bytes();assert hashlib.sha256(b).hexdigest()=='f3b0c6843abdf1aa78f60816b753faa8b8160309f84b4b00de40d5117e93539f'
 items=json.loads(path(next(u for u in L if u.endswith('rubric.json'))).read_bytes())['items']
 weights=collections.Counter();minimum=collections.Counter()
 for x in items:weights[x['pillar']]+=max(x['weight'],0);minimum[x['pillar']]+=min(x['weight'],0)
 def run(parts):
  with tempfile.TemporaryDirectory(dir='.')as tmp:
   loc=P(tmp);out=loc/'reward.json'
   for j,part in enumerate(parts):(loc/f'probe_p{j}.json').write_text(json.dumps(part))
   ns={'__name__':'offline'};exec(compile(b,'aggregate','exec'),ns);ns['sys']=types.SimpleNamespace(argv=['aggregate',str(loc),'probe',str(out)])
   with contextlib.redirect_stdout(io.StringIO()):ns['main']()
   return json.loads(out.read_bytes())['reward']
 parts=[dict(pillar=n,pillar_total=v,pillar_max=v)for n,v in weights.items()]
 return [len(items),len(weights),run(parts),run([]),run(parts[:1]),guard(parts,weights,minimum),guard(parts[:1],weights,minimum),guard(parts+parts[:1],weights,minimum)]
def numeric(x):
 assert all(type(v)in (float,int)for v in x)
 b=path(root('KRA')+'benchmark/metrics.py').read_bytes();assert hashlib.sha256(b).hexdigest()=='b1a7fc7fdbc1538a3f550d781502977a3b746eaaa07ab3f3395f7a601ef7d523'
 t=ast.parse(b);t.body=[n for n in t.body if getattr(n,'name','')=='F1Approximate']
 ns=dict(globals(),Metric=object,GPTInterface=lambda **kw:None)
 exec(compile(t,'numeric','exec'),ns)
 return [ns['F1Approximate']()(v,x)[0]for v in [x,[a*1.005 for a in x],[a*1.02 for a in x],[]]]
def test(k):
 s,i=k.split(':',1);L=E.get(k,[])
 def data(name):return json.loads(path(next(u for u in L if '/tests/'in u and u.endswith('/'+name))).read_bytes())
 if s=='FV':
  if 'camera3d'in i:
   d=data('camera_gt.json');fs=d['frames']
   return ['camera',len(fs),sum(len(f['matrix_world'])==16 and all(math.isfinite(x) for x in f['matrix_world'])for f in fs),all(a['frame']<b['frame']for a,b in zip(fs,fs[1:]))]
  if i.startswith('reconstruct-motion-'):
   hashes=data('expected.json')['sha256']
   return ['motion',len(hashes),sum(any(u.endswith('/'+n)and path(u).exists()and hashlib.sha256(path(u).read_bytes()).hexdigest()==h for u in L)for n,h in hashes.items())]
  d=data('rubric.json');w=d['scoring']['weights'];fs=d['shots'];t=data('output-spec.json')
  return ['creation',len(fs),sum(w.values()),sum(0<=q['from']<q['until']<=t['frames']/t['fps']+.01 for q in fs)]
 if s=='AV':
  if 'agentic-vbench-'in k:
   source=next(l for l in path(man[k]).read_text().splitlines()if l.startswith('source ='))
   return ['auth',source.split('"')[1],int(re.search('row task_id=(\\d+)',source)[1])==int(k.split('task')[-1])]
  if any(u.endswith('aggregate.py')for u in L):return ['agg',*grade(k,L)]
 if s=='KRA':
  d=D[k];fs=urls(k);return [d['answer_type'],len(fs),sum(path(u).is_file()and path(u).stat().st_size>0 for u in fs),numeric(d['answer'])if d['answer_type']=='list_approximate'else []]
 if s=='SAB':
  d=D[k];b=z.read('benchmark/eval_programs/'+d['eval_script_name'])
  name=re.search(r'benchmark/eval_programs/gold_results/[^"\']+.png',b.decode())[0]
  def image_ok(raw):
   try:
    im=Image.open(io.BytesIO(raw));im.load()
    return im.format=='PNG'and max(ImageStat.Stat(im.convert('RGB')).var)>0
   except Exception:return False
  raw=z.read(name);blank=io.BytesIO();Image.new('RGB',(128,128),'white').save(blank,'PNG')
  return [image_ok(raw),image_ok(blank.getvalue()),image_ok(raw[:32])]
for r in tab('748题逐题复验.csv'):
 k=r[4]
 if r[7]!='保留待适配'or not k.startswith(('SAB:','KRA:','AV:','FV:'))or k.startswith('AV:exp-'):continue
 try:v=test(k)
 except Exception as e:v=['error',repr(e)[:130]]
 if v:print(json.dumps([k,*v]),flush=True)
