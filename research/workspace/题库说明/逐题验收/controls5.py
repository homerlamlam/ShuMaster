from sk4 import *
import ast,logging,datetime,collections,copy
from typing import Generic,List,Tuple,TypeVar
D=json.loads(P('rows.json').read_bytes())
src=path(root('KRA')+'benchmark/metrics.py').read_bytes()
assert hashlib.sha256(src).hexdigest()=='b1a7fc7fdbc1538a3f550d781502977a3b746eaaa07ab3f3395f7a601ef7d523'
t=ast.parse(src);t.body=[n for n in t.body if getattr(n,'name','')in ['Metric','Success','try_convert_to_number','str_to_float','Recall','Precision','F1','MeanAbsoluteError','MeanSquaredError','RAEScore']]
scope=dict(globals(),P=TypeVar('P'),T=TypeVar('T'))
exec(compile(t,'metrics','exec'),scope)
mapping={x['name']:x['metrics']for x in json.loads(path(root('KRA')+'benchmark/fixtures/answer_type_fixtures.json').read_bytes())}
def kra(d):
 metrics=mapping[d['answer_type']];a=d['answer'];vals=[]
 for m in metrics:
  if m in ['f1_approximate','llm_paraphrase']:continue
  fn=next(x for x in scope.values()if isinstance(x,type) and getattr(x,'name',None)==m)()
  neg=['__wrong__']if isinstance(a,list)else float(a)+100
  vals.append([m,fn(a,a)[0],fn(neg,a)[0]])
 return metrics,vals
def trace(calls):
 return [(ast.unparse(next(x.value for x in n.keywords if x.arg=='function')),ast.unparse(next(x.value for x in n.keywords if x.arg=='args')))for n in calls]
def action(r):
 t=ast.parse(path(r[15]).read_bytes());cls=next(n for n in t.body if isinstance(n,ast.ClassDef)and n.name==r[4].split('/')[-1])
 f=next(n for n in cls.body if getattr(n,'name','')=='ground_truth')
 seq=trace(sorted([n for n in ast.walk(f)if isinstance(n,ast.Call)and ast.unparse(n.func)=='FunctionCall'],key=lambda n:n.lineno))
 def match(x):return bool(seq) and seq==x
 return [len(seq),match(seq),match(seq[1:]),match(seq+seq[:1]),sum(isinstance(n,ast.If)for n in ast.walk(f))]
def travel(r,d):
 u=root('TP')+'database/'+r[4][3:].split('/')[0]+'_ref_info.jsonl'
 info=json.loads(next(l for j,l in enumerate(path(u).open('rb'),1)if j==int(r[4].split('/')[-1])))
 a=ast.literal_eval(d['reference_information']);dates=[datetime.date.fromisoformat(v)for v in ast.literal_eval(d['date'])]
 def guard(days,cost):
  return len(days)==int(d['days'])and all((y-x).days==1 for x,y in zip(days,days[1:]))and days==dates and 0<=cost<=float(d['budget'])
 n=sum(x['Description']in info for x in a)
 return len(info),len(a),n,guard(dates,float(d['budget'])),guard(dates[:-1],0),guard(dates,float(d['budget'])+1)
for r in tab('1180题运行记录.csv'):
 k=r[4];s=k.split(':')[0]
 if s not in ['KRA','TP','AD']or r[7]!='保留待适配':continue
 try:v=kra(D[k])if s=='KRA'else action(r)if s=='AD'else travel(r,D[k])
 except Exception as e:v=['ERR',repr(e)[:140]]
 print(json.dumps([k,*v]),flush=True)
