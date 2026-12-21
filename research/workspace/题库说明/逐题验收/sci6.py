from sk4 import *
from h54 import p
sys.path[:0]=['pkg','sci6pkg','vision4','deps4','solver']
import numpy as np,scipy.sparse,h5py,ast,sympy,copy,warnings
from sympy import Symbol
H5PY_FILE=p
for f,sha in [('parse/parse','8d65df1115c0a94012f1655887bb66db5c019c4433f341b58d3493bbbdb0cd85'),('compare/cmp','8b3e790cc29dc87ef1f0f1b9bfd68c877728c78c40b541a69d10015221e9e235')]:
 s=path(root('SCI')+'src/scicode/'+f+'.py').read_text()
 assert hashlib.sha256(s.encode()).hexdigest()==sha
 t=ast.parse(s);t.body=[n for n in t.body if isinstance(n,ast.FunctionDef)and(f.startswith('compare')or n.name.startswith('process_hdf5'))]
 exec(compile(t,'upstream','exec'),globals())
def probe(case,x):
 if 'cmp_tuple_or_list('in case:fn=cmp_tuple_or_list
 elif 'np.allclose('in case:fn=np.allclose
 elif 'np.array_equal('in case:fn=np.array_equal
 elif 'np.isclose('in case:fn=np.isclose
 elif 'are_dicts_close('in case:fn=are_dicts_close
 else:return 'other'
 try:
  y=copy.deepcopy(x)
  if not np.all(fn(x,y)):return 'self'
  if isinstance(y,dict):
   if not y:return 'empty'
   y.pop(next(iter(y)))
  elif isinstance(y,(tuple,list)):y=y[:-1]
  elif isinstance(y,np.ndarray):
   if not y.size:return 'empty'
   y.flat[0]=0 if y.flat[0]else 1
  else:y=0 if y else 1
  try:return 'loose'if np.all(fn(x,y))else 'reject'
  except Exception:return 'error_negative'
 except Exception:return 'context'
from collections import Counter
warnings.filterwarnings('ignore')
for k,d in json.loads(P('rows.json').read_bytes()).items():
 if not k.startswith('SCI:'):continue
 cnt=Counter();total=0;errors=[]
 for st in d['sub_steps']:
  cases=st['test_cases'];total+=len(cases)
  try:
   L=process_hdf5_to_tuple(st['step_number'],len(cases))
   assert len(L)==len(cases)
   for case,x in zip(cases,L):cnt[probe(case,x)]+=1
  except Exception as e:errors.append([st['step_number'],type(e).__name__])
 print(json.dumps([k,total,cnt,errors]),flush=True)
