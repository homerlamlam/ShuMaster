from idx import *
from collections import Counter
sys.path.insert(0,'geo')
from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
def shape(data):
 reader=STEPControl_Reader();assert reader.ReadStream('model.step',io.BytesIO(data))==IFSelect_RetDone
 assert reader.TransferRoots()>0
 v=reader.OneShape();assert not v.IsNull() and BRepCheck_Analyzer(v).IsValid()
 return v
def volume(s):
 g=GProp_GProps();BRepGProp.VolumeProperties_s(s,g);return abs(g.Mass())
def geometry(x):
 a,b=map(shape,[x['orig_step'],x['gt_step']]);va,vb=volume(a),volume(b);assert min(va,vb)>0
 ab=BRepAlgoAPI_Common(a,b);assert ab.IsDone()
 c=volume(ab.Shape());iou=c/(va+vb-c)
 return [va,vb,iou,x['iou']]
def dbcheck():
 z=zipfile.ZipFile(path(P('mirror.txt').read_text()));dev=json.loads(z.read('spider_data/dev.json'))
 for i,x in json.loads(P('rows.json').read_bytes()).items():
  if not i.startswith('SP:'):continue
  a=dev[int(i.split('/')[-1])-1];assert all(a[k]==x[k]for k in ('question','db_id','query')),i
  db=x['db_id'];con=sqlite3.connect(':memory:');con.deserialize(z.read('spider_data/database/'+db+'/'+db+'.sqlite'))
  con.execute('pragma trusted_schema=off');con.execute('pragma query_only=on')
  con.set_authorizer(lambda code,*_:sqlite3.SQLITE_OK if code in (sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_FUNCTION) else sqlite3.SQLITE_DENY)
  assert x['query'].lower().strip().startswith('select')
  ref=con.execute(x['query']).fetchall();again=con.execute(x['query']).fetchall()
  order='order by'in x['query'].lower()
  def same(v):return v==ref if order else Counter(v)==Counter(ref)
  assert same(again)and not same(ref+[('wrong',)])
  print(json.dumps([i,len(ref),same([]),order,hashlib.sha256(repr(ref).encode()).hexdigest()]),flush=True)
  con.close()
if __name__=='__main__':
 dbcheck()
 ids={r[5]for r in R};p=path(next(r[13]for r in R if r[5].startswith('CAD:')))
 for batch in pq.ParquetFile(p).iter_batches(12):
  for x in batch.to_pylist():
   i='CAD:Edit/'+x['record_id']
   if i in ids:
    try:print(json.dumps([i]+geometry(x)),flush=True)
    except Exception as ex:print(json.dumps([i,type(ex).__name__]),flush=True)
