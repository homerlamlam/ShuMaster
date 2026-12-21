from grab import *
import ast,tempfile,zipfile
sys.path[:0]=['pkg','formula4']
from openpyxl import Workbook
d=json.loads(P('rows.json').read_bytes())
b=path(next(r[14]for r in R if r[5].startswith('WT:'))).read_bytes()
assert hashlib.sha256(b).hexdigest()=='4f767a9f00899bbea581eb161d5a535e6ec3282f3183df2afbe18c4d366aee84'
t=ast.parse(b);t.body=[s for s in t.body if not isinstance(s,ast.If)and getattr(s,'name','')!='main']
scope={'__name__':'wt4'};exec(compile(t,'scorer_v2.py','exec'),scope)
def no_network(event,args):
 if event.startswith(('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system')):raise PermissionError(event)
sys.addaudithook(no_network)
with open('wt6.jsonl','w')as f,tempfile.TemporaryDirectory(dir='.')as temp:
 for r in R:
  k=r[5]
  if not k.startswith('WT:'):continue
  init,gold,blank=[P(temp)/(k[3:]+name+'.xlsx')for name in ('-i','-g','-b')]
  for file,field in [(init,'file_path'),(gold,'gt_filepath')]:
   src=path(r[13].split('/data/')[0]+'/'+d[k][field]);file.write_bytes(src.read_bytes())
  Workbook().save(blank)
  ans=[]
  for p in (gold,init,blank,P('office5/round')/gold.name):
   try:
    result=scope['compute_reward'](str(p),str(gold),str(init));ans.append([result.total_reward,str(getattr(result,'effective_mode','')),result.component_weights])
   except Exception as e:ans.append([None,type(e).__name__,str(e)[:80]])
  print(json.dumps([k,ans]),file=f,flush=True)
