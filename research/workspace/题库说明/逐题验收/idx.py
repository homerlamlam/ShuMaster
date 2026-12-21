from grab import *
sys.path.insert(0,'pkg')
import pyarrow.parquet as pq,zipfile,io,ast,sqlite3,warnings
from PIL import Image
from collections import defaultdict,Counter
csv.field_size_limit(30000000)
def index():
 D={};G=defaultdict(set)
 for r in R:
  k,i=r[5].split(':',1);G[k,r[13]].add(i)
 for (k,u),ids in G.items():
  p=path(u)
  def add(i,d):
   if str(i)in ids:
    key=k+':'+str(i)
    assert key not in D,key
    D[key]=d
  if k in ['CM','CAD','SW','WT','GD','SP','EV'] and u.endswith('.parquet'):
   n=0
   for b in pq.ParquetFile(p).iter_batches(16):
    for d in b.to_pylist():
     n+=1
     if k=='CM':
      i=d['Task']+'/'+d['ExampleID']
      if i in ids:
       for f in ('InputFigurePreview','GroundTruthFigurePreview'):
        a=d[f]['bytes'];im=Image.open(io.BytesIO(a));im.load();d[f]=[im.size,hashlib.sha256(a).hexdigest()]
       add(i,d)
     if k=='CAD':
      i='Edit/'+d['record_id']
      if i in ids:
       for f in ['orig_step','gt_step']:
        a=d[f];d[f]=[len(a),b'ISO-10303-21'in a,hashlib.sha256(a).hexdigest()]
       add(i,d)
     if k=='SW':add(d['instance_id'],d)
     if k=='WT':add(d['extra_info']['task'],d['extra_info'])
     if k=='GD':add(d['task_id'],d)
     if k=='SP':add(d['db_id']+'/'+str(n),d)
     if k=='EV':add('MBPP/'+str(d['task_id']),d)
  if k in ['MS','SCI','NL','EV']and u.endswith('jsonl'):
   nums={i.split('#')[-1].encode()for i in ids}
   for l in p.open('rb'):
    if not l.strip():continue
    if k=='MS':
     m=re.search(rb'"number":\s*(\d+)',l[:400])
     if m and m[1]not in nums:continue
    d=json.loads(l)
    if k=='MS':add(d['org']+'/'+d['repo']+'#'+str(d['number']),{f:d[f] for f in ('base','test_patch','fix_patch','f2p_tests','p2p_tests')})
    if k=='SCI':add(d['problem_id'],d)
    if k=='EV':add(d['task_id'],d)
    if k=='NL':
     for i,a in d.items():add(next(iter(ids)).split('/')[0]+'/'+i,a)
  if k in ('WB','TP','SAB'):
   for n,d in enumerate(csv.DictReader(p.open(encoding='utf-8-sig',newline='')),1):
    add(d['instance_id']if k=='SAB'else next(iter(ids)).split('/')[0]+'/'+str(n),d)
  if k=='KRA':
   for d in json.loads(p.read_bytes()):add(d['id'],d)
  if k=='TAT':
   for d in json.loads(p.read_bytes()):
    for q in d['questions']:add(q['uid'],dict(q,table=d['table'],paragraphs=d['paragraphs']))
 for r in R:
  if r[5].split(':')[0] in 'MS SCI EV NL WB TP SAB KRA TAT CM CAD SW WT GD SP'.split()and r[5]not in D:print('missing',r[5])
 print(Counter(k.split(':')[0]for k in D))
 P('rows.json').write_text(json.dumps(D,default=str),encoding='utf8')
if __name__=='__main__':index()
