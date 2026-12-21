from grab import *
sys.path[:0]=['pkg','vision4','deps4']
import numpy as np,h5py,pyarrow.parquet as pq,io
from PIL import Image
from h54 import p
D=json.loads(P('rows.json').read_bytes())
def agree(a,b):
 if a.shape!=b.shape or not a.size:return False
 if a.dtype.kind in 'fc':return np.allclose(a,b,equal_nan=True,rtol=1e-6,atol=1e-9)
 return np.array_equal(a,b)
def science():
 with h5py.File(p,'r')as H:
  for k,d in D.items():
   if not k.startswith('SCI:'):continue
   n=ok=neg=bad=0
   for step in d['sub_steps']:
    for j,case in enumerate(step['test_cases'],1):
     name=step['step_number']+'/test'+str(j);nodes=[]
     H[name].visititems(lambda n,a:nodes.append(a) if isinstance(a,h5py.Dataset)else None)
     for x in nodes:
      assert not x.is_virtual and not x.external
      a=np.asarray(x[()]);n+=1
      if a.dtype.hasobject or not a.size:continue
      b=io.BytesIO();np.save(b,a,allow_pickle=False);b.seek(0);c=np.load(b,allow_pickle=False)
      ok+=int(agree(a,c))
      if a.dtype.kind in 'fc':bad+=int(not np.all(np.isfinite(a)))
      if a.dtype.kind in 'fiucb':
       c.flat[0]=1 if a.flat[0]==0 else 0
       neg+=int(not agree(a,c))
   print(json.dumps([k,n,ok,neg,bad]),flush=True)
def charts():
 wanted={r[5]for r in R if r[5].startswith('CM:')}
 for u in sorted({r[13]for r in R if r[5].startswith('CM:')}):
  for batch in pq.ParquetFile(path(u)).iter_batches(8):
   for d in batch.to_pylist():
    k='CM:'+d['Task']+'/'+d['ExampleID']
    if k not in wanted:continue
    a,b=[Image.open(io.BytesIO(d[t+'FigurePreview']['bytes'])).convert('RGB')for t in ('Input','GroundTruth')]
    y=np.asarray(b);x=np.asarray(a.resize(b.size))
    changed=np.any(y!=x,axis=2);delta=np.any(y!=np.roll(y,5,axis=0),axis=2)
    print(json.dumps([k,*b.size,int(changed.sum()),int(delta.sum()),int(np.any(y!=255,axis=2).sum())]),flush=True)
if __name__=='__main__':science();charts()
