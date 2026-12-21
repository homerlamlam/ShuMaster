from grab import *
E=json.loads(P('extras.json').read_bytes())
M={k:[json.loads(path(u).read_bytes())for u in v if u.endswith('materials.json')]for k,v in E.items()if k.startswith('AV:')and any(u.endswith('materials.json')for u in v)}
rev=next(iter(M.values()))[0]['revision'];assert all(d['revision']==rev for L in M.values()for d in L)
repo='philo-labs/agentic-vbench-pro';p=P('project6/pinned6.json')
if not p.exists():
 r=requests.get('https://huggingface.co/api/datasets/'+repo+'/revision/'+rev+'?blobs=true',timeout=60);r.raise_for_status();p.write_bytes(r.content)
d=json.loads(p.read_bytes());assert d['sha']==rev
meta={v['rfilename']:v for v in d['siblings']}
def check(x):
 n,entry=x
 m=meta.get(n,{})
 if m.get('size')!=entry['bytes']:return 'absent-or-size'
 if 'lfs'in m:return 'metadata' if m['lfs']['sha256']==entry['sha256']else 'different'
 if not n.endswith(('.json','.yaml','.txt'))or m['size']>1000000:return 'size'
 u='https://huggingface.co/datasets/'+repo+'/resolve/'+rev+'/'+n
 try:
  if not path(u).exists():
   r=requests.get(u,timeout=22);r.raise_for_status();path(u).write_bytes(r.content)
  return 'download'if hashlib.sha256(path(u).read_bytes()).hexdigest()==entry['sha256']else 'different'
 except Exception:return 'size'
from collections import Counter
with cf.ThreadPoolExecutor(5)as pool:
 for k,L in M.items():
  items=[(d['prefix']+name,info)for d in L for name,info in d['files'].items()]
  print(json.dumps([k,len(items),Counter(pool.map(check,items)),sum(x[1]['bytes']for x in items)]),flush=True)
