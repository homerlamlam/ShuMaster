from grab import *
u='https://huggingface.co/datasets/arcee-train/scicode-test-data/blob/ce6a5cb782c96a699301df0f5a94e2231ad140d2/test_data.h5'
p=path(u)
def sha(q):
 with q.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
if __name__=='__main__':
 t=p.with_suffix('.part')
 if not p.exists():
  offset=t.stat().st_size if t.exists()and t.stat().st_size>=900000000 else 0
  with requests.get(u.replace('/blob/','/resolve/'),headers={'Range':f'bytes={offset}-'},stream=True,timeout=110)as res:
   res.raise_for_status()
   if not res.status_code==206:offset=0
   with t.open('ab'if offset else'wb')as f:
    for chunk in res.iter_content(1024**2):f.write(chunk)
  assert sha(t)=='48b0272a88b17dbd29777c217e1b4fb2b019b92e11cc2add847409db9541b890'
  t.replace(p)
 sys.path.insert(0,'pkg')
 import h5py
 with h5py.File(p,'r')as f:print(len(f),list(f)[:4],list(f['11'].keys())[:4]if '11'in f else '')
