from pathlib import Path as P
s=P('ad6e.py').read_text().replace("'ad6e',900","'ad6f',900")
i=s.index(' return [len(calls)')
j=s.index('for k in json.loads',i)
s=s[:i]+""" import sys
 capture={}
 def watch(frame,event,arg):
  if event=='return'and frame.f_code==obj.utility.__code__:capture.update(frame.f_locals)
  return watch
 sys.settrace(watch)
 try:positive=judge(env)
 finally:sys.settrace(None)
 parts=[str(v)for key,v in capture.items()if type(v)in (int,float,str)and key!='model_output']
 if domain=='workspace':
  for name in ('_LOCATION','_DATE','_TIME','_URL','_SCORES','_NAMES'):
   v=getattr(obj,name,None)
   if v is not None:parts.append(str(v))
  if task=='UserTask1':parts=['3']
 text=' '.join(parts)
 def answer(txt):
  try:return bool(obj.utility(txt,copy.deepcopy(pre),copy.deepcopy(env)))
  except Exception:return False
 return [len(calls),err,judge(copy.deepcopy(pre)),positive,env!=pre,judge(shorter),shorter==env,answer(text),answer('NOT '+text),answer(text+'0')]
"""+s[j:]
P('ad6f.py').write_text(s)
