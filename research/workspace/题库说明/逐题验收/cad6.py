from engine import *
from OCP.gp import gp_Trsf,gp_Vec
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
def score(a,b):
 ab=BRepAlgoAPI_Common(a,b);assert ab.IsDone()
 c=volume(ab.Shape());return c/(volume(a)+volume(b)-c)
ids={r[4]for r in tab('1342题最新状态.csv') if r[4].startswith('CAD:')and r[7]=='保留待适配'}
p=path(next(r[13]for r in R if r[5].startswith('CAD:')))
for batch in pq.ParquetFile(p).iter_batches(12):
 for x in batch.to_pylist():
  i='CAD:Edit/'+x['record_id']
  if i in ids:
   a,b=map(shape,[x['orig_step'],x['gt_step']])
   t=gp_Trsf();t.SetTranslation(gp_Vec(1000000.,0.,0.))
   out=BRepBuilderAPI_Transform(b,t,True).Shape()
   print(json.dumps([i,score(b,b),score(b,out),score(b,a),x['iou']]),flush=True)
