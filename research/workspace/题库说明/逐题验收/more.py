from small import *
sys.path.insert(0,'pkg')
import pyarrow.parquet as pq
from collections import defaultdict
def extras():
 out=defaultdict(list)
 gd={}
 for r in R:
  key=r[5];k,i=key.split(':',1);u=r[13];base=u.rsplit('/',1)[0]
  if k=='GD':
   if not gd:gd={x['task_id']:x for x in pq.read_table(path(u)).to_pylist()}
   for field in ['reference_files','deliverable_files']:
    for s in gd[i][field] or []:out[key].append(u.split('/data/')[0]+'/'+s)
  if k=='WS':
   for d in json.loads(path(u).read_bytes())['data_manifest']:out[key].append(base+'/'+d['stored_relpath'])
  if k in ('SB','TB','FV','AV'):
   root=base.split('/',7)[7]+'/'
   for s in tree[k][1]:
    if s.startswith(root) and re.match(r'(oracle/|solution/|tests/|verifier/|environment/(?!skills/))',s[len(root):]) and not s.endswith(('.mp4','.zip','.mov','.wav','.mkv','.tar.gz','.mp3','.webm','.bin','.pt')):out[key].append(base+'/'+s[len(root):])
 return out
if __name__=='__main__':
 d=extras();P('extras.json').write_text(json.dumps(d),encoding='utf8')
 from collections import Counter
 print(Counter(k.split(':')[0]for k,v in d.items() for s in v),flush=True)
 for group in [('SB','TB'),('GD',),('WS',),('AV','FV')]:
  run([s for k,v in d.items() if k.split(':')[0] in group for s in v if len(v)<200])
