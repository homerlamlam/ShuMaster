from grab import *
sys.path.insert(0,'deps4')
import wasmtime as w,tempfile,ast
cfg=w.Config();cfg.consume_fuel=True
engine=w.Engine(cfg);module=w.Module.from_file(engine,'python.wasm')
def runpy(code):
 with tempfile.TemporaryDirectory(dir='.')as tmp:
  cfg=w.WasiConfig();cfg.argv=['python','-B','-c',code];cfg.stderr_file=tmp+'/error';cfg.stdout_file=tmp+'/out'
  store=w.Store(engine);store.set_limits(memory_size=192*1024**2);store.set_fuel(200000000000);store.set_wasi(cfg)
  linker=w.Linker(engine);linker.define_wasi()
  err=''
  try:
   instance=linker.instantiate(store,module);instance.exports(store)['_start'](store)
  except w.ExitTrap as e:
   if e.code:err=str(e.code)
  except Exception as e:err=str(e)[-130:]
  return (P(tmp)/'out').read_text(encoding='utf8',errors='replace')[-180:],(P(tmp)/'error').read_text(encoding='utf8',errors='replace')[-210:],err
shim="""class np:
 class ndarray:pass
 @staticmethod
 def allclose(a,b,rtol=1e-7,atol=0):
  if isinstance(a,(tuple,list)) and isinstance(b,(tuple,list)):
   return len(a)==len(b) and all(np.allclose(x,y,rtol,atol) for x,y in zip(a,b))
  return a==b or abs(a-b)<=atol+rtol*abs(b)
 class testing:
  @staticmethod
  def assert_allclose(a,b,atol):
   assert np.allclose(a,b,atol=atol)
"""
if __name__=='__main__':
 print(runpy("print(6*7)"),flush=True)
 for k,d in json.loads(P('rows.json').read_bytes()).items():
  if k!='EV:MBPP/630':continue
  sol=d.get('code')or d['prompt']+d['canonical_solution'];test=d['test'].replace('import numpy as np',shim)
  name='get_coordinates' or d.get('entry_point')or next(n.name for n in ast.parse(sol).body if isinstance(n,ast.FunctionDef))
  prefix='\n'.join(d.get('test_imports',[]))+'\n';tail=('\ncheck('+name+')'if 'entry_point'in d else '')+'\nprint("PASS")'
  ans=[]
  for s in [sol,'def '+name+'(*a,**kw):return None']:
   ans.append(runpy(prefix+s+'\n'+test+tail))
  print(json.dumps([k,ans]),flush=True)
