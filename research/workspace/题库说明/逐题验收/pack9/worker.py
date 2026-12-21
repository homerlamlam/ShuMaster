from pathlib import Path as P
import sys,json,os,re,zipfile,hashlib,math
root=P(__file__).resolve().parent
sys.path.insert(0,str(root))
from virt import run
cfg=json.loads((root/'cfg.json').read_bytes())
def engineering(k,wd):
 im,t,patterns=cfg[k]
 files={'work/keys':json.dumps({t:[k,'submit',patterns]}).encode(),'work/start.py':(root/'eng.py').read_bytes()}
 for pattern in patterns:
  for p in wd.glob(pattern):
   if p.is_file():files['work/delivery/'+t+'/'+p.relative_to(wd).as_posix()]=p.read_bytes()
 if len(files)==2:return 0,0,1,'未交付'
 log=run(im,files)
 results=[json.loads(x[7:])for x in log.splitlines()if x.startswith('RESULT ')]
 if len(results)!=1 or any(json.loads(x[6:])[1]!=0 for x in log.splitlines()if x.startswith('SOLVE ')):raise RuntimeError(log[-440:])
 name,mode,rc,total,passed,msg=results[0]
 if name!=k or mode!='submit'or rc not in (0,1)or total<1:raise RuntimeError(str(results))
 return (round(passed/total,3)if k=='dialogue-parser'else int(rc==0)),passed,total,msg
def repo(k,wd):
 patch=wd/'solution.patch'
 if not patch.is_file():return 0,0,1,'未提交补丁'
 b=patch.read_bytes()
 paths=re.findall(rb'^(?:---|\+\+\+) [ab]/([^\t\r\n]+)',b,re.M)
 prefix=b'django/'if k.startswith('django')else b'sphinx/'
 if not paths or not all(p.startswith(prefix)and b'..'not in p and b'\\'not in p for p in paths)or any(t in b for t in [b'rename from',b'new file mode 120000',b'copy from',b'GIT binary patch']):return 0,0,1,'仅接受应用源码补丁'
 log=run('pairB',{'work/start.py':(root/'sw.py').read_bytes(),'work/keys':json.dumps(['SW:'+k]).encode(),'work/'+k+'/patch':b})
 if 'patch 0'not in log or 'test_patch 0'not in log:
  if 'test_patch 0'in log and ' patch 'in log:return 0,0,1,'无法应用补丁'
  raise RuntimeError(log[-350:])
 cases=[json.loads(x[5:])for x in log.splitlines()if x.startswith('CASE ')]
 if len(cases)!=1:raise RuntimeError(log[-350:])
 code,msg,ns=cases[0][2]
 if code==124:raise RuntimeError('回归测试超时')
 total=18 if k.startswith('django')else 3
 ok=code==0 and any(str(total)in x for x in ns)
 if code==0 and not ok:raise RuntimeError('unexpected regression count')
 return int(ok),int(ok),1,f'整组 {total} 项回归，退出 {code}'
def office(k,wd):
 if k=='enron-1328':
  file=wd/'answer.xlsx'
  if not file.is_file()or not zipfile.is_zipfile(file):return 0,0,1,'缺工作簿'
  with zipfile.ZipFile(file)as z:
   if not any(re.fullmatch(r'xl/pivotTables/pivotTable[0-9]+[.]xml',p)for p in z.namelist()):return 0,0,1,'未创建透视表'
  import ast
  sys.path[:0]=[str(root.parent/x)for x in ('pkg','formula4')]
  d=root/k
  t=ast.parse((d/'scorer.py').read_bytes());t.body=[s for s in t.body if not isinstance(s,ast.If)and getattr(s,'name','')!='main']
  scope={'__name__':'wt4'};exec(compile(t,'scorer_v2.py','exec'),scope)
  def offline(event,args):
   if event.startswith(('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system')):raise PermissionError(event)
  sys.addaudithook(offline)
  result=scope['compute_reward'](str(file),str(d/'gold.xlsx'),str(d/'input.xlsx'))
  v=float(result.total_reward)
  return v,int(v==1),1,'WTM '+str(result.effective_mode)
 p=wd/'actions.json'
 if not p.is_file():return 0,0,1,'缺动作清单'
 key=k.split('-')[-1]
 try:arr=json.loads(p.read_bytes())
 except (ValueError,UnicodeError):return 0,0,1,'动作格式错误'
 if not isinstance(arr,list)or not arr:return 0,0,1,'无有效动作'
 log=run('office7',{'work/start.py':(root/'ad.py').read_bytes(),'work/keys':json.dumps([key]).encode(),'work/'+key+'.json':json.dumps(arr).encode()})
 marks=[json.loads(x[5:])for x in log.splitlines()if x.startswith('MARK ')]
 if len(marks)!=1 or marks[0][0]!=key or type(marks[0][1])!=bool:raise RuntimeError(log[-400:])
 v=int(marks[0][1]);return v,v,1,'AgentDojo 模拟终态'
def grade(k,wd):
 if k in cfg:return engineering(k,wd)
 if k.startswith(('django__','sphinx-doc__')):return repo(k,wd)
 if k.startswith('exp-'):
  import av
  v,detail=av.score(k,wd)
  if any(x in detail for x in ('scoring failed','No module named','not found: ffmpeg')):raise RuntimeError(detail)
  return v,int(v==1),1,detail
 return office(k,wd)
if __name__=='__main__':
 k=sys.argv[1];wd=P(sys.argv[2]).resolve()
 score,passed,total,detail=grade(k,wd)
 assert 0<=score<=1 and 0<=passed<=total
 print('GRADE '+json.dumps([score,passed,total,detail]))

